"""Compiles a project's scenes to C tables and says what its assets take of the Saturn's memory."""
import io
import json
import wave
from pathlib import Path

from PIL import Image

from . import nodes
from .audio import TRACK_LEAST, is_music, is_ogg, is_track
from .project import CALLBACKS, IDENTIFIER, ProjectError, symbol

VDP1_FRAMES = 442336 - 3552      # game2d.h: VDP1 VRAM for frames, less the font
VDP2_TILES = 128 * 1024          # game2d.h: one map's tiles take up to a bank
NODES_MAX = 256
MAPS_MAX = 4
LINE_MAPS = 2       # the first ones have line scroll
MAPS_RAM_WARN = 500 * 1024
PALETTES_256_MAX = 4
TRACKS_MAX = 98     # a disc's, less the program's


def c_string(text):
    return json.dumps(text, ensure_ascii=True)


def c_color(rgb):
    if len(rgb) != 3 or not all(isinstance(v, int) and 0 <= v <= 31 for v in rgb):
        raise ProjectError(f"{rgb}: a colour is [red, green, blue], 0 to 31 each")
    return "COLOR_RGB({}, {}, {})".format(*rgb)


def fixed(value):
    return int(round(float(value) * 65536))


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
        self.music = {}             # path: its track of the disc, from 2, as 1 is the program
        self.scene_report = []
        self.map_cells = {}
        self.warnings = []
        self.apart = []             # the scene's warnings of bands that can't share a map
        self.methods = set()
        self.signals = {name: i for i, name in enumerate(nodes.SIGNALS)}
        custom = sorted({s for info in project.scripts.values() for s in info.signals})
        for i, name in enumerate(custom):
            if name in self.signals:
                raise ProjectError(f"SIGNAL({name}): the engine has a signal of that name")
            self.signals[name] = nodes.SIGNAL_USER + i
        self.custom_signals = custom
        self.groups = {}                # name: its bit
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
        return {(r >> 3, g >> 3, b >> 3) for _, (r, g, b, a) in image.getcolors(image.width * image.height) if a >= 128}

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
        used_width, used_height = nodes.used_cells(cells)
        columns, rows = nodes.map_size(cells, size, nodes.value(node, "repeat_x"), nodes.value(node, "repeat_y"))
        cells = [[*row, *[-1] * (columns - width)] for row in cells] + [[-1] * columns] * (rows - len(cells))
        width = columns
        solid = set(nodes.value(node, "solid_tiles"))
        band = node.get("band")             # only this strip of it: [way, start, end]
        key = json.dumps([tileset, size, cells, sorted(solid), band])
        if key in self.maps:
            return self.maps[key]
        image = self._image(tileset, where)
        if node.get("whole"):               # a Parallax2D's picture: its last tiles may be part empty
            filled = Image.new("RGBA", (-(-image.width // size) * size, -(-image.height // size) * size))
            filled.paste(image)
            image = filled
        columns, rows = image.width // size, image.height // size
        picture = Image.new("RGBA", (width * size, len(cells) * size))
        used = {}
        for y, row in enumerate(cells):
            for x, tile in enumerate(row):
                if tile < 0:
                    continue
                if band:
                    at = (y if band[0] == "horizontal" else x) * size
                    if at >= band[2] or at + size <= band[1]:
                        continue
                if tile >= columns * rows:
                    raise ProjectError(f"{where}: tile {tile} at {x},{y}: {tileset} has {columns * rows}")
                if tile not in used:
                    left, top = tile % columns * size, tile // columns * size
                    used[tile] = image.crop((left, top, left + size, top + size))
                picture.paste(used[tile], (x * size, y * size))
        if band:
            _, start, end = band
            box = (0, start, picture.width, end) if band[0] == "horizontal" else (start, 0, end, picture.height)
            strip = Image.new("RGBA", picture.size)
            strip.paste(picture.crop(box), box[:2])
            picture = strip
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
            name=name, size=size, width=width, height=len(cells),
            used_width=used_width, used_height=used_height, bits=4 if few else 8, tiles=len(used),
            solid=[int(t in solid) for row in cells for t in row] if solid else None))
        return index

    def sound(self, path, where):
        if not path:
            raise ProjectError(f"{where}: no sound chosen")
        if not (self.project.folder / path).is_file():
            raise ProjectError(f"{where}: {path}: not found")
        try:
            if is_ogg(path):
                stereo, right = True, is_music(self.project.folder / path)
            else:
                with wave.open(str(self.project.folder / path)) as sound:
                    stereo, right = sound.getnchannels() != 1, is_track(sound)
        except (OSError, EOFError, wave.Error):
            stereo = False          # satasset says what is wrong with it
        if not stereo:
            return self.sounds.setdefault(path, len(self.sounds)), 0
        if not right:
            raise ProjectError(f"{where}: {path}: a sound has to be mono, and music an OGG, or stereo, 44100 Hz, 16 bits, of {TRACK_LEAST} "
                               "seconds or more: right click it in the Assets tab and choose Convert...")
        if path not in self.music and len(self.music) == TRACKS_MAX:
            raise ProjectError(f"{where}: a disc has room for {TRACKS_MAX} tracks of music")
        return 0, self.music.setdefault(path, len(self.music) + 2)

    # Scenes

    def scene(self, path):
        root, connections = self.project.expand(path)
        name = symbol(path)
        flat, index, scripts, lines, tables = [], {}, {}, [], []
        textures, map_nodes = set(), []
        self.apart = []
        self.given = []

        def walk(node, parent, where, far=False, canvas=False):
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
                    self.warnings.append(f"{shown}: a {node['type']} has no {prop!r}: it is left out")
            for prop, schema in known.items():
                value = nodes.value(node, prop)
                number_kinds = (int, float) if schema["kind"] == "fixed" else int
                if "min" in schema and not (isinstance(value, number_kinds) and schema["min"] <= value <= schema["max"]):
                    raise ProjectError(f"{shown}: {prop} is {value!r}, not {schema['min']} to {schema['max']}")
            far = far or node["type"] == "Parallax2D"
            canvas = canvas or node["type"] == "CanvasLayer"
            if canvas and node["type"] == "Parallax2D":
                self.warnings.append(f"{shown}: a CanvasLayer keeps still what is in it, so this only moves by its autoscroll: "
                                     "take it out of there to follow the camera")
            if far and node["type"] == "TileMap" and nodes.value(node, "solid_tiles"):
                self.warnings.append(f"{shown}: its solid tiles stay where they are in the level, not where the Parallax2D "
                                     "above shows them")
            under = []
            if node["type"] == "Parallax2D" and nodes.value(node, "texture"):
                under = self._picture_maps(node, shown, len(map_nodes))
            elif node["type"] == "Parallax2D" and nodes.value(node, "bands"):
                self.warnings.append(f"{shown}: it has bands and no texture to cut: they do nothing")
            number = index[where] = len(flat)
            scripts[where] = node.get("script")
            flat.append(self._node(node, parent, f"{name}_{number}", shown, tables, textures, map_nodes))
            for child in under + node.get("children", []):
                walk(child, number, child["name"] if where == "." else f"{where}/{child['name']}", far, canvas)

        walk(root, -1, ".")
        for at, mark, where, export, target in self.given:
            if target not in index:
                raise ProjectError(f"{where}: {export} is {target!r}, which isn't a node of the scene: choose it again")
            tables[at] = tables[at].replace(mark, str(index[target]))
        if len(flat) > NODES_MAX:
            raise ProjectError(f"{path}: {len(flat)} nodes, and the engine holds {NODES_MAX}")
        if len(map_nodes) > MAPS_MAX:
            raise ProjectError("\n".join([
                f"{path}: it needs {len(map_nodes)} tile maps, and the Saturn has {MAPS_MAX}: each TileMap takes one, and so "
                "does each Parallax2D with a texture", *self.apart]))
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

    def _picture_maps(self, node, where, maps_before):
        image = self._image(nodes.value(node, "texture"), where)
        for way, side in (("x", image.width), ("y", image.height)):
            if nodes.value(node, f"repeat_{way}") and side % 8:
                raise ProjectError(f"{where}: its texture is {image.width}x{image.height}: with repeat_{way}, its "
                                   f"{'width' if way == 'x' else 'height'} has to be a multiple of 8")
        if nodes.value(node, "bands"):
            self._bands_check(node, where, image.height, image.width)
            apart = nodes.bands_apart(node, image.width, image.height)
            if not apart and maps_before >= LINE_MAPS:
                apart = f"to share one, it has to be among the scene's first {LINE_MAPS} maps: move it up"
            if apart and nodes.value(node, "bands")["direction"] == "horizontal":
                self.warnings.append(f"{where}: each of its bands takes a tile map: {apart}")
                self.apart.append(self.warnings[-1])
        return nodes.picture_maps(node, image.width, image.height, maps_before < LINE_MAPS)

    @staticmethod
    def _bands_check(node, where, height, width):
        value = nodes.value(node, "bands")
        way, rows = value.get("direction"), value.get("list")
        if way not in nodes.BAND_WAYS or not rows or any(
                len(b) not in (2, 3) or type(b[0]) is not int or not all(isinstance(v, (int, float)) for v in b)
                for b in rows):
            raise ProjectError(f"{where}: bands is {{direction: horizontal or vertical, list: [[start, speed, autoscroll], ...]}}")
        limit = nodes.AUTOSCROLL["max"]
        if any(abs(own) > limit for _, _, own in nodes.bands(node)):
            raise ProjectError(f"{where}: a band's autoscroll goes from -{limit} to {limit} dots a frame")
        if any(type(speed) is not int or not 0 <= speed <= 200 for _, speed, _ in nodes.bands(node)):
            raise ProjectError(f"{where}: a band's speed is a % from 0 to 200")
        starts = [band[0] for band in rows]
        if starts[0] != 0 or any(a >= b for a, b in zip(starts, starts[1:])):
            raise ProjectError(f"{where}: its bands start at {starts}: the first is at 0, and each after the one before")
        extent = height if way == "horizontal" else width
        if starts[-1] >= extent:
            raise ProjectError(f"{where}: a band starts at {starts[-1]}, past the texture's {extent} dots")

    def _node(self, node, parent, ident, where, tables, textures, map_nodes):
        kind = node["type"]
        groups = 0
        for group in nodes.groups(node):
            if not IDENTIFIER.match(group):
                raise ProjectError(f"{where}: the group {group!r}: letters, numbers and _, and commas between groups")
            groups |= 1 << self.groups.setdefault(group, len(self.groups))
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
            for name in [n for n, a in animations.items() if not nodes.animation_frames(a)]:
                if name == autoplay:
                    raise ProjectError(f"{where}: animation {name!r} has no frames, and it is the autoplay")
                self.warnings.append(f"{where}: animation {name!r} has no frames yet: it is left out")
                animations = {n: a for n, a in animations.items() if n != name}
            if autoplay and autoplay not in animations:
                raise ProjectError(f"{where}: autoplay {autoplay!r} is not one of its animations")
            if len(animations) > 127:
                raise ProjectError(f"{where}: {len(animations)} animations, and a sprite has up to 127")
            rows = []
            for name, a in animations.items():
                played = nodes.animation_frames(a)
                if a["ticks"] < 1:
                    raise ProjectError(f"{where}: animation {name!r} needs 1 tick a frame or more")
                if min(played) < 0 or max(played) >= frames:
                    raise ProjectError(f"{where}: animation {name!r} goes past the texture's {frames} frames")
                table = "NULL"
                if "frames" in a:
                    table = f"{ident}_frames{len(rows)}"
                    tables.append(f"static const uint16_t {table}[] = {{ {', '.join(map(str, played))} }};")
                rows.append("{{ {}, {}, {}, {}, {}, {} }}".format(
                    c_string(name), table, played[0], len(played), a["ticks"],
                    "true" if a.get("loop", True) else "false"))
            if rows:
                tables.append(f"static const AnimationDef {ident}_animations[] = {{ {', '.join(rows)} }};")
            data = ("SpriteDef", f"{texture}, {get('frame')}, {flag('flip_h')}, {flag('centered')}, {len(animations)}, "
                    f"{list(animations).index(autoplay) if autoplay else -1}, "
                    f"{ident + '_animations' if animations else 'NULL'}, {fixed(get('rotation'))}, {fixed(get('scale'))}")
            short, long = sorted((get("frame_w"), get("frame_h")))
            most = nodes.SPRITE_LONGEST / (long + short // 2)
            if get("scale") > max(1, most):
                self.warnings.append(f"{where}: a scale of {get('scale')} is too large for the VDP1 with frames of "
                                     f"{get('frame_w')}x{get('frame_h')}: it is drawn at {max(1, most):.2f}")
        elif kind == "TileMap":
            index = self.tile_map(node, where)
            map_nodes.append(index)
            strips = node.get("bands", [])
            if strips:
                tables.append(f"static const BandDef {ident}_bands[] = {{ " + ", ".join(
                    f"{{ {start}, {speed * 256 // 100}, {fixed(gone)} }}" for start, speed, gone in strips) + " };")
            data = ("TileMapDef", f"{index}, {get('parallax_x') * 256 // 100}, {get('parallax_y') * 256 // 100}, "
                    f"{flag('front')}, " + ", ".join(str(fixed(v)) for v in node.get("autoscroll", (0, 0)))
                    + f", {flag('repeat_x')}, {flag('repeat_y')}, " + ", ".join("true" if own else "false" for own in node.get("own", (False, False)))
                    + f", {len(strips)}, {ident + '_bands' if strips else 'NULL'}")
        elif kind == "Parallax2D":
            data = ("ParallaxDef", f"{get('scroll_x') * 256 // 100}, {get('scroll_y') * 256 // 100}, "
                    f"{fixed(get('autoscroll_x'))}, {fixed(get('autoscroll_y'))}")
        elif kind == "Camera2D":
            data = ("CameraDef", ", ".join(str(get(k)) for k in
                    ("limit_left", "limit_top", "limit_right", "limit_bottom", "smoothing")) + f", {flag('limit_to_map')}")
        elif kind == "Label":
            if len(get("text")) > 39:
                self.warnings.append(f"{where}: its text is cut at 39 characters")
            data = ("LabelDef", f"{c_string(get('text'))}, {c_color(get('color'))}")
        elif kind == "ColorRect":
            data = ("RectDef", f"{get('width')}, {get('height')}, {c_color(get('color'))}")
        elif kind == "CanvasLayer":
            data = ("CanvasDef", str(get("layer")))
        elif kind == "ProgressBar":
            if get("min_value") >= get("max_value"):
                raise ProjectError(f"{where}: its min_value is {get('min_value')}, and has to be less than its max_value, "
                                   f"{get('max_value')}")
            data = ("BarDef", ", ".join(str(get(k)) for k in ("min_value", "max_value", "value", "width", "height"))
                    + f", FILL_{get('fill_mode').upper()}, {get('border')}, "
                    + ", ".join(c_color(get(k)) for k in ("color", "background", "border_color")))
        elif kind == "CPUParticles2D":
            if get("speed_min") > get("speed_max"):
                raise ProjectError(f"{where}: its speed_min, {get('speed_min')}, is more than its speed_max, {get('speed_max')}")
            data = ("ParticlesDef", ", ".join([
                str(get("amount")), str(get("lifetime")), *(flag(k) for k in ("emitting", "one_shot", "explosive", "preprocess")),
                "true" if get("shape") == "line" else "false", str(get("emission_w")), str(get("emission_h")),
                *(str(fixed(get(k))) for k in ("direction", "spread", "speed_min", "speed_max", "gravity_x", "gravity_y")),
                str(get("size")), c_color(get("color"))]))
        elif kind in ("CharacterBody2D", "StaticBody2D", "Area2D"):
            data = ("ShapeDef", ", ".join(str(get(k)) for k in
                    ("shape_x", "shape_y", "shape_w", "shape_h", "layer", "mask")))
        elif kind == "Timer":
            data = ("TimerDef", f"{get('frames')}, {flag('one_shot')}, {flag('autostart')}")
        elif kind == "AudioPlayer":
            sound, track = self.sound(get("sound"), where)
            data = ("AudioDef", f"{sound}, {get('volume')}, {flag('loop')}, {flag('autoplay')}, {track}")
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
                if name not in names and name.endswith("]") and f"{name.split('[')[0]}[0]" in names:
                    self.warnings.append(f"{where}: {node['script']} has a shorter array now: {name} is left out")
                    continue
                if name not in names:
                    raise ProjectError(f"{where}: {node['script']} doesn't export {name!r}")
                i = names.index(name)
                of = info.exports[i]["kind"]
                if (of in ("node", "scene")) != isinstance(value, str) or (of == "string") != isinstance(value, dict) or (
                        value and of != "bool" and isinstance(value, str) and (of == "scene") != value.endswith(".scene")):
                    raise ProjectError(f"{where}: {name} is {value!r}, and {node['script']} has another type for it now: "
                                       "choose it again")
                if value == "":
                    continue                    # no node
                if of == "scene":
                    exports.append(f"{{ {i}, {{ {self.scene_number(value, f'{where}: {name}')} }} }}")
                    continue
                if isinstance(value, str):      # its number, once they all have one
                    mark = f"@{len(self.given)}@"
                    self.given.append((len(tables), mark, where, name, value))
                    exports.append(f"{{ {i}, {{ {mark} }} }}")
                    continue
                value = (f".text = {c_string(value['text'])}" if of == "string" else f".real = {float(value)!r}f" if of == "float"
                         else fixed(value) if of == "fixed" else int(value))
                exports.append(f"{{ {i}, {{ {value} }} }}")
        if exports:
            tables.append(f"static const ExportValue {ident}_exports[] = {{ {', '.join(exports)} }};")
        return (f"{{ {c_string(node['name'])}, {parent}, {nodes.C_TYPES[kind]}, {flag('visible')}, {get('z_index')}, "
                f"{fixed(get('x'))}, {fixed(get('y'))}, {f'&{ident}_data' if data else 'NULL'}, {script}, "
                f"{ident + '_exports' if exports else 'NULL'}, {len(exports)}, {groups:#x} }}")

    # The files

    def scene_number(self, path, where):
        paths = self.project.scene_paths()
        if path not in paths:
            raise ProjectError(f"{where} is the scene {path!r}, and the project has {', '.join(paths)}")
        return paths.index(path)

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

        for file, info in self.project.scripts.items():
            for path in sorted(info.scenes):
                self.scene_number(path, f"{file}: one of its scenes")
            for group in info.groups:
                if group not in self.groups:
                    self.warnings.append(f"{file}: no node is in the group {group!r}: is it written the same in the inspector?")
                    self.groups[group] = len(self.groups)
        if len(self.groups) > 32:
            raise ProjectError(f"more than 32 groups: {', '.join(self.groups)}")

        header = ["/* Written by Saturnadot from the project: don't edit. */", "#ifndef PROJECT_H", "#define PROJECT_H",
                  "#include <saturnadot.h>", ""]
        if actions:
            header.append("enum { " + ", ".join(f"ACTION_{a.upper()}" for a in actions) + " };")
        if self.custom_signals:
            header.append("enum { " + ", ".join(
                f"SIGNAL_{s.upper()} = {self.signals[s]}" for s in self.custom_signals) + " };")
        if self.groups:
            header.append("enum { " + ", ".join(f"GROUP_{g.upper()}" for g in self.groups) + " };")
        header += [f"extern const PackedScene scene_{s};" for s in symbols] + ["", "#endif", ""]
        write_if_changed(self.out / "project.h", "\n".join(header))

        code = ["/* Written by Saturnadot from the project: don't edit. */", '#include "project.h"', ""]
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
            f"{m['width']}, {m['height']}, {m['size']}, "
            f"{m['used_width']}, {m['used_height']} }}" for m in self.map_info])
        sounds = table("const SoundAsset *const", "sounds", [f"&{s}_asset" for s in sound_names])
        buttons = table("const uint32_t", "actions",
                        [" | ".join(f"BUTTON_{b}" for b in bs) for bs in actions.values()])
        scenes = table("const SceneFile", "scenes", [f"{{ {c_string(p)}, &scene_{s} }}" for p, s in zip(paths, symbols)])
        code += [
            "static const Project project = {",
            f"\t&scene_{symbol(settings['main_scene'])}, {textures}, {maps}, {sounds}, {buttons}, {scenes},",
            f"\t{len(self.texture_info)}, {len(self.map_info)}, {len(sound_names)}, {len(actions)}, {len(paths)},",
            f"\t{c_color(settings.get('background', [0, 0, 0]))}", "};", "",
            "int", "main(void)", "{", "\tsaturnadot_run(&project);", "}", ""]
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
        lines = [f"/* Written by Saturnadot for {path}: don't edit. */", '#include "project.h"',
                 '#pragma GCC diagnostic ignored "-Wunused-parameter"',
                 '#pragma GCC diagnostic warning "-Wfloat-conversion"',     # a float given to an fx would be another number
                 "", "/* The other scripts' functions. */"]
        lines += [prototype for other in self.project.scripts.values() if other is not info
                  for function, prototype in other.prototypes.items() if function not in info.defined]
        lines += ["", f"#define me ((struct {name} *)self->state)"]
        lines += [f"#define {c} {name}{c}" for c in info.callbacks]
        lines += [f'#include "{(self.project.folder / path).as_posix()}"', ""]
        if info.exports:
            lines.append(f"static const Export {name}_exports[] = {{")
            for e in info.exports:
                value = {"fixed": f"FX({e['text']})", "node": "0", "float": f".real = ({e['text']})",
                         "string": f".text = {c_string(e['text'])}"}.get(e["kind"], f"({e['text']})")
                if e["kind"] == "scene":
                    value = self.scene_number(e["text"], f"{path}: {e['name']}")
                kind = {"bool": "EXPORT_BOOL", "node": "EXPORT_NODE", "scene": "EXPORT_SCENE", "float": "EXPORT_FLOAT",
                        "string": "EXPORT_STRING"}.get(e["kind"], "EXPORT_NUMBER")
                lines.append(f"\t{{ \"{e['name']}\", offsetof(struct {name}, {e['name']}), {kind}, {{ {value} }} }},")
            lines += ["\t{ NULL, 0, 0, { 0 } }", "};"]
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
