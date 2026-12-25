"""Compiles a project's scenes to C tables and says what its assets take of the Saturn's memory."""
import io
import json
from pathlib import Path

from PIL import Image

from . import nodes
from .project import CALLBACKS, IDENTIFIER, ProjectError

VDP1_FRAMES = 442336 - 3552      # game2d.h: VDP1 VRAM for frames, less the font
VDP2_TILES = 128 * 1024          # game2d.h: one map's tiles take up to a bank
NODES_MAX = 256
MAPS_MAX = 4
MAPS_RAM_WARN = 500 * 1024
PALETTES_256_MAX = 4


def c_string(text):
    return json.dumps(text, ensure_ascii=True)


def c_color(rgb):
    if len(rgb) != 3 or not all(isinstance(v, int) and 0 <= v <= 31 for v in rgb):
        raise ProjectError(f"{rgb}: a colour is [red, green, blue], 0 to 31 each")
    return "COLOR_RGB({}, {}, {})".format(*rgb)


def fixed(value):
    return int(round(float(value) * 65536))


def symbol(path):
    """scenes/coin.scene -> coin"""
    name = Path(path).with_suffix("").as_posix().split("/", 1)[-1]
    name = "".join(c if c.isalnum() and c.isascii() else "_" for c in name).lower()
    return "_" + name if name[0].isdigit() else name


def write_if_changed(path, data):
    data = data.encode() if isinstance(data, str) else data
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


class Compiler:
    def __init__(self, project, out):
        self.project = project
        self.out = Path(out)
        self.textures = {}       # (path, w, h) -> index
        self.texture_info = []
        self.maps = {}
        self.map_info = []
        self.sounds = {}
        self.scene_report = []
        self.map_cells = {}
        self.warnings = []
        self.methods = set()
        self.signals = {name: i for i, name in enumerate(nodes.SIGNALS)}
        custom = sorted({s for info in project.scripts.values() for s in info.signals})
        for i, name in enumerate(custom):
            if name in self.signals:
                raise ProjectError(f"SIGNAL({name}): the engine has a signal of that name")
            self.signals[name] = nodes.SIGNAL_USER + i
        self.custom_signals = custom
        taken = {}
        for path, info in project.scripts.items():
            if taken.setdefault(info.name, path) != path:
                raise ProjectError(f"{path}: SCRIPT({info.name}) is {taken[info.name]}'s name too")

    # Assets

    def _image(self, path, where):
        if not path:
            raise ProjectError(f"{where}: no image chosen")
        try:
            return Image.open(self.project.folder / path).convert("RGBA")
        except OSError as e:
            raise ProjectError(f"{where}: {path}: {e}") from None

    @staticmethod
    def _colors(image):
        """The colours the Saturn sees: 5 bits a channel, the transparent dots aside."""
        return {(r >> 3, g >> 3, b >> 3) for _, (r, g, b, a) in image.getcolors(1 << 24) if a >= 128}

    def texture(self, path, w, h, where):
        key = (path, w, h)
        if key in self.textures:
            return self.textures[key]
        image = self._image(path, where)
        if w % 8:
            raise ProjectError(f"{where}: frame_w is {w}, and the VDP1 needs a multiple of 8")
        if image.width % w or image.height % h:
            raise ProjectError(f"{where}: {path} is {image.width}x{image.height}, not whole frames of {w}x{h}")
        colors = len(self._colors(image))
        bits = 4 if colors <= 15 else 8 if colors <= 255 else 16
        index = len(self.textures)
        self.textures[key] = index
        frames = (image.width // w) * (image.height // h)
        self.texture_info.append(dict(path=path, w=w, h=h, bits=bits, frames=frames,
                                      bytes=frames * w * h * bits // 8, name=f"tex{index}_{symbol(path)}"))
        return index

    def tile_map(self, node, where):
        size = nodes.value(node, "tile_size")
        cells = nodes.value(node, "cells")
        tileset = nodes.value(node, "tileset")
        if size not in (8, 16):
            raise ProjectError(f"{where}: tile_size is 8 or 16")
        if not cells or not cells[0]:
            raise ProjectError(f"{where}: the tile map is empty")
        width = len(cells[0])
        if any(len(row) != width for row in cells):
            raise ProjectError(f"{where}: its rows differ in length")
        solid = set(nodes.value(node, "solid_tiles"))
        key = json.dumps([tileset, size, cells, sorted(solid)])
        if key in self.maps:
            return self.maps[key]
        image = self._image(tileset, where)
        columns, rows = image.width // size, image.height // size
        picture = Image.new("RGBA", (width * size, len(cells) * size))
        used = {}
        for y, row in enumerate(cells):
            for x, tile in enumerate(row):
                if tile < 0:
                    continue
                if tile >= columns * rows:
                    raise ProjectError(f"{where}: tile {tile} at {x},{y}: {tileset} has {columns * rows}")
                if tile not in used:
                    left, top = tile % columns * size, tile // columns * size
                    used[tile] = image.crop((left, top, left + size, top + size))
                picture.paste(used[tile], (x * size, y * size))
        few = all(len(self._colors(t)) <= 15 for t in used.values())
        if len(used) * size * size * (4 if few else 8) // 8 > VDP2_TILES:
            raise ProjectError(f"{where}: its tiles don't fit in a VDP2 bank (128 KB)")
        index = len(self.maps)
        self.maps[key] = index
        name = f"map{index}"
        png = io.BytesIO()
        picture.save(png, "PNG")
        write_if_changed(self.out / f"{name}.png", png.getvalue())
        self.map_info.append(dict(
            name=name, size=size, width=width, height=len(cells), bits=4 if few else 8, tiles=len(used),
            solid=[int(t in solid) for row in cells for t in row] if solid else None))
        return index

    def sound(self, path, where):
        if not path:
            raise ProjectError(f"{where}: no sound chosen")
        if not (self.project.folder / path).is_file():
            raise ProjectError(f"{where}: {path}: not found")
        return self.sounds.setdefault(path, len(self.sounds))

    # Scenes

    def scene(self, path):
        root, connections = self.project.expand(path)
        name = symbol(path)
        flat, index, scripts, lines, tables = [], {}, {}, [], []
        textures, map_nodes = set(), []

        def walk(node, parent, where):
            shown = f"{path}: {where}"
            if node.get("type") not in nodes.TYPES:
                raise ProjectError(f"{shown}: {node.get('type')!r} is not a node type")
            if where in index:
                raise ProjectError(f"{shown}: two nodes of that name under one parent")
            if not node["name"] or "/" in node["name"] or node["name"] in (".", ".."):
                raise ProjectError(f"{shown}: a node's name can't be empty, a path, or . and ..")
            known = nodes.properties(node["type"])
            for prop in node.get("props", {}):
                if prop not in known:
                    raise ProjectError(f"{shown}: a {node['type']} has no {prop!r}")
            for prop, schema in known.items():
                value = nodes.value(node, prop)
                if "min" in schema and not (isinstance(value, int) and schema["min"] <= value <= schema["max"]):
                    raise ProjectError(f"{shown}: {prop} is {value!r}, not {schema['min']} to {schema['max']}")
            number = index[where] = len(flat)
            scripts[where] = node.get("script")
            flat.append(self._node(node, parent, f"{name}_{number}", shown, tables, textures, map_nodes))
            for child in node.get("children", []):
                walk(child, number, child["name"] if where == "." else f"{where}/{child['name']}")

        walk(root, -1, ".")
        if len(flat) > NODES_MAX:
            raise ProjectError(f"{path}: {len(flat)} nodes, and the engine holds {NODES_MAX}")
        if len(map_nodes) > MAPS_MAX:
            raise ProjectError(f"{path}: {len(map_nodes)} TileMaps, and the VDP2 has {MAPS_MAX} planes")
        if len(set(map_nodes)) != len(map_nodes):
            raise ProjectError(f"{path}: two identical TileMaps: a plane is drawn once a frame")

        lines += tables
        lines.append(f"static const NodeDef {name}_nodes[] = {{")
        lines += [f"\t{node}," for node in flat]
        lines.append("};")
        wired = []
        for c in connections:
            for end in ("from", "to"):
                if c[end] not in index:
                    raise ProjectError(f"{path}: a connection's {end} is {c[end]!r}, which isn't a node")
            if c["signal"] not in self.signals:
                raise ProjectError(f"{path}: no signal {c['signal']!r}; a script declares its own with SIGNAL(name)")
            if not IDENTIFIER.match(c["method"]):
                raise ProjectError(f"{path}: {c['method']!r} is not a function's name")
            script = scripts[c["to"]]
            if script is None or c["method"] not in self.project.scripts[script].functions:
                raise ProjectError(f"{path}: {c['signal']} calls {c['method']} on {c['to']!r}, and "
                                   + (f"{script} has no void {c['method']}(Node *self, Node *other)" if script
                                      else "that node has no script"))
            self.methods.add(c["method"])
            wired.append(f"\t{{ {index[c['from']]}, {index[c['to']]}, SIGNAL_{c['signal'].upper()}, {c['method']} }},")
        if wired:
            lines += [f"static const ConnectionDef {name}_connections[] = {{", *wired, "};"]
        lines.append(f"const PackedScene scene_{name} = {{ {name}_nodes, {name + '_connections' if wired else 'NULL'}, "
                     f"{len(flat)}, {len(wired)} }};\n")
        self.map_cells[path] = sum(self.map_info[m]["width"] * self.map_info[m]["height"] for m in map_nodes)
        self.scene_report.append((path, len(flat), sum(self.texture_info[t]["bytes"] for t in textures),
                                  len(map_nodes)))
        return lines

    def _node(self, node, parent, ident, where, tables, textures, map_nodes):
        kind = node["type"]
        get = lambda name: nodes.value(node, name)
        flag = lambda name: "true" if get(name) else "false"
        data = None

        if kind in ("Sprite2D", "AnimatedSprite2D"):
            texture = self.texture(get("texture"), get("frame_w"), get("frame_h"), where)
            frames = self.texture_info[texture]["frames"]
            textures.add(texture)
            if get("frame") >= frames:
                raise ProjectError(f"{where}: frame {get('frame')}, and the texture has {frames}")
            animations = get("animations") if kind == "AnimatedSprite2D" else {}
            autoplay = get("autoplay") if kind == "AnimatedSprite2D" else ""
            if autoplay and autoplay not in animations:
                raise ProjectError(f"{where}: autoplay {autoplay!r} is not one of its animations")
            for name, a in animations.items():
                if a["count"] < 1 or a["ticks"] < 1 or a["first"] < 0 or a["first"] + a["count"] > frames:
                    raise ProjectError(f"{where}: animation {name!r} goes past the texture's {frames} frames")
            if animations:
                rows = ", ".join("{{ {}, {}, {}, {}, {} }}".format(
                    c_string(n), a["first"], a["count"], a["ticks"], "true" if a.get("loop", True) else "false")
                    for n, a in animations.items())
                tables.append(f"static const AnimationDef {ident}_animations[] = {{ {rows} }};")
            data = ("SpriteDef", f"{texture}, {get('frame')}, {flag('flip_h')}, {flag('centered')}, {len(animations)}, "
                    f"{list(animations).index(autoplay) if autoplay else -1}, "
                    f"{ident + '_animations' if animations else 'NULL'}")
        elif kind == "TileMap":
            index = self.tile_map(node, where)
            map_nodes.append(index)
            data = ("TileMapDef", f"{index}, {get('parallax_x') * 256 // 100}, {get('parallax_y') * 256 // 100}, "
                    f"{flag('front')}")
        elif kind == "Camera2D":
            data = ("CameraDef", ", ".join(str(get(k)) for k in
                    ("limit_left", "limit_top", "limit_right", "limit_bottom", "smoothing")))
        elif kind == "Label":
            if len(get("text")) > 39:
                self.warnings.append(f"{where}: its text is cut at 39 characters")
            data = ("LabelDef", f"{c_string(get('text'))}, {c_color(get('color'))}")
        elif kind == "ColorRect":
            data = ("RectDef", f"{get('width')}, {get('height')}, {c_color(get('color'))}")
        elif kind in ("CharacterBody2D", "StaticBody2D", "Area2D"):
            data = ("ShapeDef", ", ".join(str(get(k)) for k in
                    ("shape_x", "shape_y", "shape_w", "shape_h", "layer", "mask")))
        elif kind == "Timer":
            data = ("TimerDef", f"{get('frames')}, {flag('one_shot')}, {flag('autostart')}")
        elif kind == "AudioPlayer":
            data = ("AudioDef", f"{self.sound(get('sound'), where)}, {get('volume')}, {flag('loop')}, {flag('autoplay')}")
        if data:
            tables.append(f"static const {data[0]} {ident}_data = {{ {data[1]} }};")

        script, exports = "NULL", []
        if node.get("script"):
            info = self.project.scripts.get(node["script"])
            if info is None:
                raise ProjectError(f"{where}: {node['script']}: no such script")
            script = f"&script_{info.name}"
            names = [e["name"] for e in info.exports]
            for name, value in node.get("exports", {}).items():
                if name not in names:
                    raise ProjectError(f"{where}: {node['script']} doesn't export {name!r}")
                i = names.index(name)
                exports.append(f"{{ {i}, {fixed(value) if info.exports[i]['kind'] == 'fixed' else int(value)} }}")
        if exports:
            tables.append(f"static const ExportValue {ident}_exports[] = {{ {', '.join(exports)} }};")
        return (f"{{ {c_string(node['name'])}, {parent}, {nodes.C_TYPES[kind]}, {flag('visible')}, {get('z_index')}, "
                f"{fixed(get('x'))}, {fixed(get('y'))}, {f'&{ident}_data' if data else 'NULL'}, {script}, "
                f"{ident + '_exports' if exports else 'NULL'}, {len(exports)} }}")

    # The files

    def compile(self):
        self.out.mkdir(parents=True, exist_ok=True)
        settings = self.project.settings
        paths = self.project.scene_paths()
        if settings["main_scene"] not in paths:
            raise ProjectError(f"main_scene is {settings['main_scene']!r}, which isn't one of the scenes")
        symbols = [symbol(p) for p in paths]
        if len(set(symbols)) != len(symbols):
            raise ProjectError("two scenes whose names give the same C name")
        body = [line for path in paths for line in self.scene(path)]
        actions = settings.get("input", {})
        for action, buttons in actions.items():
            if not IDENTIFIER.match(action) or any(b not in nodes.BUTTONS for b in buttons) or not buttons:
                raise ProjectError(f"input {action!r}: a C name, and buttons of {' '.join(nodes.BUTTONS)}")
        if len(actions) > 32:
            raise ProjectError("more than 32 input actions")

        header = ["/* Written by Saturnado from the project: don't edit. */", "#ifndef PROJECT_H", "#define PROJECT_H",
                  "#include <saturnado.h>", ""]
        if actions:
            header.append("enum { " + ", ".join(f"ACTION_{a.upper()}" for a in actions) + " };")
        if self.custom_signals:
            header.append("enum { " + ", ".join(
                f"SIGNAL_{s.upper()} = {self.signals[s]}" for s in self.custom_signals) + " };")
        header += [f"extern const PackedScene scene_{s};" for s in symbols] + ["", "#endif", ""]
        write_if_changed(self.out / "project.h", "\n".join(header))

        code = ["/* Written by Saturnado from the project: don't edit. */", '#include "project.h"', ""]
        code += [f'#include "{t["name"]}.h"' for t in self.texture_info]
        code += [f'#include "{m["name"]}.h"' for m in self.map_info]
        sound_names = [f"snd{i}_{symbol(p)}" for p, i in self.sounds.items()]
        code += [f'#include "{s}.h"' for s in sound_names]
        code += [f"extern const Script script_{info.name};" for info in self.project.scripts.values()]
        code += [f"extern void {m}(Node *self, Node *other);" for m in sorted(self.methods)] + [""]
        for t in self.texture_info:
            macro = "SPRITE_ASSET_RGB" if t["bits"] == 16 else "SPRITE_ASSET"
            code.append(f"static const SpriteAsset {t['name']}_asset = {macro}({t['name']}, {t['name'].upper()});")
        for m in self.map_info:
            code.append(f"static const TileMapAsset {m['name']}_asset = TILE_MAP_ASSET({m['name']}, {m['name'].upper()});")
            if m["solid"]:
                code.append(f"static const uint8_t {m['name']}_solid[] = {{ {','.join(map(str, m['solid']))} }};")
        for s in sound_names:
            code.append(f"static const SoundAsset {s}_asset = SOUND_ASSET({s}, {s.upper()});")
        code.append("")
        code += body

        def table(ctype, name, rows):
            if rows:
                code.append(f"static {ctype} {name}[] = {{ {', '.join(rows)} }};")
            return name if rows else "NULL"

        textures = table("const SpriteAsset *const", "textures", [f"&{t['name']}_asset" for t in self.texture_info])
        maps = table("const TileMapResource", "tile_maps", [
            f"{{ &{m['name']}_asset, {m['name'] + '_solid' if m['solid'] else 'NULL'}, "
            f"{m['width']}, {m['height']}, {m['size']} }}" for m in self.map_info])
        sounds = table("const SoundAsset *const", "sounds", [f"&{s}_asset" for s in sound_names])
        buttons = table("const uint32_t", "actions",
                        [" | ".join(f"BUTTON_{b}" for b in bs) for bs in actions.values()])
        code += [
            "static const Project project = {",
            f"\t&scene_{symbol(settings['main_scene'])}, {textures}, {maps}, {sounds}, {buttons},",
            f"\t{len(self.texture_info)}, {len(self.map_info)}, {len(sound_names)}, {len(actions)},",
            f"\t{c_color(settings.get('background', [0, 0, 0]))}", "};", "",
            "int", "main(void)", "{", "\tsaturnado_run(&project);", "}", ""]
        write_if_changed(self.out / "project.c", "\n".join(code))

        self.sources = [self.out / "project.c", *(self.script(p, i) for p, i in self.project.scripts.items())]

        write_if_changed(self.out / "assets.json", json.dumps({
            "textures": [{k: t[k] for k in ("path", "w", "h")} for t in self.texture_info],
            "maps": [f"{m['name']}.png" for m in self.map_info]}))

        for path, _, used, _ in self.scene_report:
            if used > VDP1_FRAMES:
                raise ProjectError(f"{path}: its textures take {used} bytes, and VDP1 VRAM has {VDP1_FRAMES}")
        # Every map is in the program (4 bytes a tile, and 1 for the solid ones); libgame2d copies the scene's own.
        ram = 5 * sum(m["width"] * m["height"] for m in self.map_info) + 4 * max(self.map_cells.values(), default=0)
        if ram > MAPS_RAM_WARN:
            self.warnings.append(f"the tile maps take about {ram // 1024} KB of the 1 MB of main RAM: smaller or "
                                 "fewer maps leave room for the rest")
        wide = [t["path"] for t in self.texture_info if t["bits"] == 8]
        if len(wide) > PALETTES_256_MAX:
            self.warnings.append(f"{len(wide)} textures of 256 colours, and {PALETTES_256_MAX} can be loaded at once: "
                                 + ", ".join(wide))
        self.assets = [(self.project.folder / t["path"], f"FORMAT sprite{t['bits']} FRAME {t['w']}x{t['h']}", t["name"])
                       for t in self.texture_info]
        self.assets += [(self.out / f"{m['name']}.png", f"FORMAT tile{m['bits']} CELL {m['size']}", m["name"])
                        for m in self.map_info]
        self.assets += [(self.project.folder / p, "FORMAT pcm", s) for p, s in zip(self.sounds, sound_names)]

    def script(self, path, info):
        """The file that is compiled for a script: it, between what its macros need and its table."""
        name = info.name
        lines = [f"/* Written by Saturnado for {path}: don't edit. */", '#include "project.h"',
                 '#pragma GCC diagnostic ignored "-Wunused-parameter"', "", "/* The other scripts' functions. */"]
        lines += [prototype for other in self.project.scripts.values() if other is not info
                  for function, prototype in other.prototypes.items() if function not in info.defined]
        lines += ["", f"#define me ((struct {name} *)self->state)"]
        lines += [f"#define {c} {name}{c}" for c in info.callbacks]
        lines += [f'#include "{(self.project.folder / path).as_posix()}"', ""]
        if info.exports:
            lines.append(f"static const Export {name}_exports[] = {{")
            for e in info.exports:
                value = f"FX({e['text']})" if e["kind"] == "fixed" else f"({e['text']})"
                lines.append(f"\t{{ \"{e['name']}\", offsetof(struct {name}, {e['name']}), {value} }},")
            lines += ["\t{ NULL, 0, 0 }", "};"]
        ready, process, leave = (c if c in info.callbacks else "NULL" for c in CALLBACKS)
        lines += [f"const Script script_{name} = {{", f"\t.name = \"{name}\", .state_size = sizeof(struct {name}),",
                  f"\t.ready = {ready}, .process = {process}, .exit = {leave},",
                  f"\t.exports = {name + '_exports' if info.exports else 'NULL'}", "};", ""]
        made = self.out / f"script_{name}.c"
        write_if_changed(made, "\n".join(lines))
        return made

    def report(self):
        lines = [f"{path}: {count} nodes, {used / 1024:.1f} of {VDP1_FRAMES / 1024:.0f} KB of sprites, "
                 f"{maps} of {MAPS_MAX} tile maps" for path, count, used, maps in self.scene_report]
        return lines + [f"warning: {w}" for w in self.warnings]
