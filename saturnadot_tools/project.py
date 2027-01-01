"""A project on disk: project.saturnadot, its scenes, and what its scripts declare."""
import copy
import json
import re
import unicodedata
from pathlib import Path

from . import nodes

PROJECT_FILE = "project.saturnadot"
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")

RESERVED = {"all", "clean", "help", "install", "test", "package", "edit_cache", "rebuild_cache", "game2d"}


class ProjectError(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProjectError(f"{path}: not found") from None
    except json.JSONDecodeError as e:
        raise ProjectError(f"{path}:{e.lineno}: {e.msg}") from None


def plain_text(text):
    """In ASCII, an accented letter without its accent."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def plain_name(title):
    """A title as a name for files and for the build: "Niño's Game 2" is nino_s_game_2."""
    name = re.sub(r"[^a-z0-9]+", "_", plain_text(title).lower()).strip("_") or "game"
    if name[0].isdigit():
        name = "game_" + name
    return name + "_game" if name in RESERVED else name    # the build has targets of its own with those names


def symbol(path):
    """scenes/coin.scene -> coin"""
    name = Path(path).with_suffix("").as_posix().split("/", 1)[-1]
    name = "".join(c if c.isalnum() and c.isascii() else "_" for c in name).lower()
    return "_" + name if name[0].isdigit() else name


def new_project(folder, title=None):
    folder = Path(folder)
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise ProjectError(f"{folder}: exists already, and is not empty")
    title = title or folder.resolve().name
    name = plain_name(title)
    for sub in ("scenes", "scripts", "assets"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    (folder / ".gitignore").write_text("build/\n", encoding="utf-8")
    (folder / "scenes/main.scene").write_text(scene_text({"root": {
        "name": "Main", "type": "Node2D", "children": [
            {"name": "Hello", "type": "Label", "props": {"x": 100, "y": 104, "text": "HELLO, SATURN"}}]}}),
        encoding="utf-8")
    (folder / PROJECT_FILE).write_text(json.dumps({
        "name": name, "title": title, "main_scene": "scenes/main.scene", "background": [2, 3, 12],
        "input": {"left": ["LEFT"], "right": ["RIGHT"], "up": ["UP"], "down": ["DOWN"], "jump": ["A", "B", "C"]},
    }, indent=2) + "\n", encoding="utf-8")


def scene_text(scene):
    """A scene's JSON, a tile map's rows one to a line so that they diff."""
    rows = []

    def hide(value, key=None):
        if key == "cells":
            rows.append(value)
            return f"@cells{len(rows) - 1}@"
        if isinstance(value, dict):
            return {k: hide(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [hide(v) for v in value]
        return value

    text = json.dumps(hide(scene), indent=2)
    for i, cells in enumerate(rows):
        lines = ",\n".join("  " + json.dumps(row, separators=(",", ":")) for row in cells)
        text = text.replace(f'"@cells{i}@"', "[\n" + lines + "\n]" if cells else "[]")
    return text + "\n"


# A definition at the start of a line, its body's brace included: what comes before the name, the name, the parameters.
FUNCTION = re.compile(r"^(\w[\w \t\n*]*?[\s*])(\w+)\s*\(([^(){};]*)\)\s*\{", re.M)
CALLBACKS = ("_ready", "_process", "_exit_tree")
# The types a function's declaration can use in the other scripts, which don't know this one's own.
SHARED_TYPES = set("void bool char int long short unsigned signed const fx float String Node PackedScene Color size_t "
                   "int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t".split())


def parameters(text):
    """[(type's words and stars, name)], or None if it is written in a way this doesn't read."""
    if text.strip() in ("", "void"):
        return []
    made = [re.fullmatch(r"\s*(\w[\w\s*]*?[\s*])(\w+)\s*", p) for p in text.split(",")]
    return [(re.findall(r"\w+|\*", m[1]), m[2]) for m in made] if all(made) else None


ARRAY_MAX, EXPORTS_MAX = 64, 255        # the scenes' tables have a byte for which one it is
EXPORT_KINDS = {"int": "int", "float": "float", "fx": "fixed", "bool": "bool", "String": "string", "Node*": "node",
                "ScenePath": "scene"}
ELEMENT_LEFT = {"bool": "false", "String": '""', "Node*": "NULL"}       # those an array gives no value to; 0 the others


def array_values(text):
    """What is between { and }, one by one, or None if it isn't that. The commas in strings and parentheses aren't its own."""
    if not re.fullmatch(r"\{.*\}", text, re.S):
        return None
    values = [v.strip() for v in re.findall(r'''((?:"(?:[^"\\\n]|\\.)*"|\([^()]*\)|[^,()"])*)(?:,|$)''', text[1:-1])]
    while values and not values[-1]:    # after the last comma
        values.pop()
    return values if all(values) else None


class ScriptInfo:
    """What the build and the inspector need of a script, read from its text."""

    def __init__(self, path):
        text = path.read_text(encoding="utf-8")
        # Without its comments; what looks like one inside a string isn't.
        text = re.sub(r'''"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|/\*.*?\*/|//[^\n]*''',
                      lambda m: m[0] if m[0][0] in "\"'" else "\n" * m[0].count("\n") or " ", text, flags=re.S)
        if re.search(r"\bSCRIPT\(\s*\w+\s*,", text):
            raise ProjectError(f"{path}: SCRIPT(Name, ...) at the end is the old way: put the data in SCRIPT(Name) "
                               "{ ... }; at the start, and name the functions _ready and _process (see README.md)")
        names = re.findall(r"\bSCRIPT\(\s*(\w+)\s*\)", text)
        if len(names) != 1:
            raise ProjectError(f"{path}: needs one SCRIPT(Name) {{ ... }};, and has {len(names)}")
        self.path = path
        self.name = names[0]
        self.exports = []
        found = re.findall(
            r'\bEXPORT\(\s*(Node\s*\*|\w+)\s*,\s*(\w+)\s*(\[[^\]]*\])?\s*,\s*((?:"(?:[^"\\\n]|\\.)*"|[^()"]|\([^()]*\))+?)\s*\)\s*;', text)
        for kind, field, size, default in found:
            kind = "".join(kind.split())
            if kind not in EXPORT_KINDS:
                raise ProjectError(f"{path}: EXPORT({kind}, {field}, ...): an int, a float, an fx, a bool, a String, a Node * "
                                   "or a ScenePath")
            if not size:
                self._export(kind, field, default)
                continue
            # Each of an array's is an export as the others, called name[0], name[1]...
            size = size[1:-1].strip()
            named = re.search(rf"^[ \t]*#[ \t]*define[ \t]+{re.escape(size)}[ \t]+\(?(\d+)\)?[ \t]*$", text, re.M) if size else None
            count, values = named[1] if named else size, array_values(default)
            if not count.isdecimal() or not 1 <= int(count) <= ARRAY_MAX:
                raise ProjectError(f"{path}: EXPORT({kind}, {field}[{size}], ...): its size is a number from 1 to {ARRAY_MAX}, or a "
                                   "#define of this script with one")
            if values is None or len(values) > int(count):
                raise ProjectError(f"{path}: EXPORT({kind}, {field}[{size}], {default}): up to {count} values, as {{1, 2, 3}}")
            if kind == "ScenePath" and len(values) < int(count):
                raise ProjectError(f"{path}: EXPORT(ScenePath, {field}[{size}], ...): it needs its {count} scenes")
            values += [ELEMENT_LEFT.get(kind, "0")] * (int(count) - len(values))
            for i, value in enumerate(values):
                self._export(kind, f"{field}[{i}]", value)
        if len(self.exports) > EXPORTS_MAX:
            raise ProjectError(f"{path}: {len(self.exports)} exports, each of an array's counted, and there is room for {EXPORTS_MAX}")
        if len(found) != len(re.findall(r"\bEXPORT\(", text)):
            raise ProjectError(f"{path}: an EXPORT that isn't EXPORT(int, float, fx, bool, String, Node * or ScenePath, "
                               "name, value);")
        # The scenes it names as strings: the build looks whether they are there.
        self.scenes = {e["text"] for e in self.exports if e["kind"] == "scene"}
        self.scenes |= set(re.findall(r'\bchange_scene_to_file\(\s*"([^"]*)"\s*\)', text))
        self.signals = re.findall(r"\bSIGNAL\(\s*(\w+)\s*\)", text)
        self.groups = sorted({g.lower() for g in re.findall(r"\bGROUP_(\w+)", text)})
        self.callbacks, self.functions, self.prototypes, self.defined = [], [], {}, set()
        node = ["Node", "*"]
        for before, name, inside in FUNCTION.findall(text):
            self.defined.add(name)
            words, taken = re.findall(r"\w+|\*", before), parameters(inside)
            if name in CALLBACKS:
                if taken != [(node, "self")]:
                    raise ProjectError(f"{path}: {name} is void {name}(Node *self)")
                self.callbacks.append(name)
            elif name.startswith("_") and "static" not in words:
                raise ProjectError(f"{path}: {name}: the engine calls {', '.join(CALLBACKS)}")
            elif "static" not in words and taken is not None:
                if words == ["void"] and [kind for kind, _ in taken] == [node, node]:
                    self.functions.append(name)     # one that a signal can call
                if all(w == "*" or w in SHARED_TYPES for w in [*words, *(w for kind, _ in taken for w in kind)]):
                    self.prototypes[name] = f"{' '.join(before.split())} {name}({' '.join(inside.split()) or 'void'});"

    def _export(self, kind, field, default):
        path = self.path
        if kind == "bool" and default not in ("true", "false"):
            raise ProjectError(f"{path}: EXPORT(bool, {field}, {default}): true or false")
        if kind == "Node*" and default != "NULL":
            raise ProjectError(f"{path}: EXPORT(Node *, {field}, NULL): the node is chosen in the inspector")
        if kind == "String":
            try:
                default = json.loads(default)
            except ValueError:
                default = None
            if not isinstance(default, str):
                raise ProjectError(f'{path}: EXPORT(String, {field}, ...): a text in quotes, as "HELLO"')
        if kind == "ScenePath":
            if not re.fullmatch(r'"[^"]*"', default):
                raise ProjectError(f'{path}: EXPORT(ScenePath, {field}, {default}): a scene\'s path, as "scenes/main.scene"')
            default = default[1:-1]
        self.exports.append(dict(name=field, kind=EXPORT_KINDS[kind], text=default))


FILE_PROPS = {name for props in nodes.TYPES.values() for name, p in props.items() if p["kind"] in ("image", "wav")}


ASSET_KINDS = (".png", ".wav", ".ogg")       # an OGG is music, kept small


def file_name(name):
    """A name typed, as one for a file: letters, numbers, _ and -."""
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", plain_text(name.strip()))
    if not name.strip("_-"):
        raise ProjectError("The name needs a letter or a number, of the English alphabet")
    return name


def scene_files(scene):
    """(file, name of the node that uses it) for each picture and sound in a scene."""
    stack = [scene["root"]]
    while stack:
        node = stack.pop()
        yield from ((value, node["name"]) for key, value in node.get("props", {}).items() if key in FILE_PROPS and value)
        stack += reversed(node.get("children", []))


def scene_renamed(scene, old, new):
    """Changes a file's path wherever the scene's nodes have it. True if any did."""
    found, stack = False, [scene["root"]]
    while stack:
        node = stack.pop()
        props = node.get("props", {})
        for holder, keys in ((node, ("instance", "script")), (props, FILE_PROPS & props.keys())):
            for key in keys:
                if holder.get(key) == old:
                    holder[key] = new
                    found = True
        for name, value in node.get("exports", {}).items():     # a script's EXPORT(ScenePath, ...)
            if value == old and old.endswith(".scene"):
                node["exports"][name] = new
                found = True
        stack += node.get("children", [])
    return found


class Project:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.settings = read_json(self.folder / PROJECT_FILE)
        self.reload_scripts()

    @property
    def name(self):
        return self.settings["name"]

    def reload_scripts(self):
        self.scripts = {
            p.relative_to(self.folder).as_posix(): ScriptInfo(p)
            for p in sorted((self.folder / "scripts").rglob("*.c"))
        }

    def scene_paths(self):
        return [p.relative_to(self.folder).as_posix() for p in sorted((self.folder / "scenes").rglob("*.scene"))]

    def asset_paths(self):
        return [p.relative_to(self.folder).as_posix() for p in sorted((self.folder / "assets").rglob("*"))
                if p.suffix.lower() in ASSET_KINDS]

    def asset_folders(self):
        """assets, and the folders in it, each after the one that holds it."""
        return ["assets", *(p.relative_to(self.folder).as_posix() for p in sorted((self.folder / "assets").rglob("*"))
                            if p.is_dir())]

    def asset_move(self, old, new):
        """A picture, a sound or a folder of them goes to another place in assets, and the scenes follow.
        Returns [(old, new)] of each file, and the scenes changed."""
        source, target = self.folder / old, self.folder / new
        if not source.exists():
            raise ProjectError(f"{old}: not found")
        if target.exists() and not target.samefile(source):
            raise ProjectError(f"{new} exists already")
        if f"{new}/".startswith(f"{old}/") and new != old:
            raise ProjectError(f"{old} can't go inside itself")
        moves = [(path, new + path[len(old):]) for path in self.asset_paths() if path == old or path.startswith(f"{old}/")]
        writes = self._scenes_followed(moves)
        source.rename(target)
        self._scenes_write(writes)
        return moves, list(writes)

    def assets_moved(self, moves):
        """The scenes follow files that were moved outside the editor. Returns the scenes changed."""
        writes = self._scenes_followed(moves)
        self._scenes_write(writes)
        return list(writes)

    def _scenes_followed(self, moves):
        writes = {}     # all is read before anything changes: a scene that can't be read stops it here
        for path in self.scene_paths():
            scene = self.load_scene(path)
            if any([scene_renamed(scene, a, b) for a, b in moves]):
                writes[path] = scene_text(scene)
        return writes

    def _scenes_write(self, writes):
        for path, text in writes.items():
            (self.folder / path).write_bytes(text.encode("utf-8"))

    def rename_file(self, old, name):
        """A scene, script, picture or sound gets another name in its folder, and what uses it follows.
        Returns its new path and the other files changed."""
        source = self.folder / old
        name = file_name(name)
        if source.suffix in (".scene", ".c"):
            name = name.lower().replace("-", "_")
        target = source.with_name(name + source.suffix)
        new = target.relative_to(self.folder).as_posix()
        if new == old:
            return old, []
        if not source.is_file():
            raise ProjectError(f"{old}: not found")
        if target.exists() and not target.samefile(source):     # the same one where a and A are one letter
            raise ProjectError(f"{new} exists already")
        writes = {}     # all is read before anything changes: a scene that can't be read stops it here
        for path in self.scene_paths():
            scene = self.load_scene(path)
            if scene_renamed(scene, old, new):
                writes[new if path == old else path] = scene_text(scene)
        if source.suffix == ".scene":
            for path in self.scene_paths():
                if path != old and symbol(path) == symbol(new):
                    raise ProjectError(f"{path} has the same name in C, scene_{symbol(new)}")
            for file in sorted((self.folder / "scripts").rglob("*.[ch]")):
                text = file.read_bytes().decode("utf-8")
                changed = re.sub(rf"\bscene_{symbol(old)}\b", f"scene_{symbol(new)}", text).replace(f'"{old}"', f'"{new}"')
                if changed != text:
                    writes[file.relative_to(self.folder).as_posix()] = changed
        source.rename(target)
        for path, text in writes.items():
            (self.folder / path).write_bytes(text.encode("utf-8"))
        changed = list(writes)
        if self.settings.get("main_scene") == old:
            self.settings["main_scene"] = new
            self.save_settings()
            changed.append(PROJECT_FILE)
        self.reload_scripts()
        return new, changed

    def load_scene(self, path):
        return read_json(self.folder / path)

    def save_scene(self, path, scene):
        (self.folder / path).write_text(scene_text(scene), encoding="utf-8")

    def save_settings(self):
        (self.folder / PROJECT_FILE).write_text(json.dumps(self.settings, indent=2) + "\n", encoding="utf-8")

    def settings_change(self, values):
        """Some settings, on disk too; if they can't be written, none changes."""
        before = self.settings
        self.settings = {**before, **values}
        try:
            self.save_settings()
        except OSError:
            self.settings = before
            raise

    def expand(self, path, _inside=()):
        """A scene with its instances replaced by what they hold: (root, connections with paths from the root)."""
        if path in _inside:
            raise ProjectError(f"{path}: contains itself, through {' > '.join(_inside)}")
        scene = copy.deepcopy(self.load_scene(path))
        connections = list(scene.get("connections", []))

        def walk(node, where):
            if "instance" in node:
                inner, inner_connections = self.expand(node["instance"], _inside + (path,))
                exports_moved(inner, where)
                inner["name"] = node["name"]
                inner["props"] = {**inner.get("props", {}), **node.get("props", {})}
                inner["exports"] = {**inner.get("exports", {}), **node.get("exports", {})}
                inner["children"] = inner.get("children", []) + node.get("children", [])
                for c in inner_connections:
                    connections.append({**c, "from": join(where, c["from"]), "to": join(where, c["to"])})
                own = {id(child) for child in node.get("children", [])}
                inner["children"] = [
                    walk(child, join(where, child["name"])) if id(child) in own else child
                    for child in inner["children"]
                ]
                return inner
            node["children"] = [walk(child, join(where, child["name"])) for child in node.get("children", [])]
            return node

        return walk(scene["root"], "."), connections


def exports_moved(node, where):
    """The nodes given to scripts are paths from their scene's root: now that it is at where, from the one above."""
    for name, value in node.get("exports", {}).items():
        if isinstance(value, str) and value and not value.endswith(".scene"):       # a ScenePath is no node
            node["exports"][name] = join(where, value)
    for child in node.get("children", []):
        exports_moved(child, where)


def join(a, b):
    if a == ".":
        return b
    return a if b == "." else f"{a}/{b}"
