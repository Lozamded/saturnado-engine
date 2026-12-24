"""A project on disk: project.saturnado, its scenes, and what its scripts declare."""
import copy
import json
import re
import unicodedata
from pathlib import Path

from . import nodes

PROJECT_FILE = "project.saturnado"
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
SHARED_TYPES = set("void bool char int long short unsigned signed const fx Node PackedScene Color size_t "
                   "int8_t int16_t int32_t int64_t uint8_t uint16_t uint32_t uint64_t".split())


def parameters(text):
    """[(type's words and stars, name)], or None if it is written in a way this doesn't read."""
    if text.strip() in ("", "void"):
        return []
    made = [re.fullmatch(r"\s*(\w[\w\s*]*?[\s*])(\w+)\s*", p) for p in text.split(",")]
    return [(re.findall(r"\w+|\*", m[1]), m[2]) for m in made] if all(made) else None


class ScriptInfo:
    """What the build and the inspector need of a script, read from its text."""

    def __init__(self, path):
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: "\n" * m[0].count("\n") or " ", text, flags=re.S)
        if re.search(r"\bSCRIPT\(\s*\w+\s*,", text):
            raise ProjectError(f"{path}: SCRIPT(Name, ...) at the end is the old way: put the data in SCRIPT(Name) "
                               "{ ... }; at the start, and name the functions _ready and _process (see README.md)")
        names = re.findall(r"\bSCRIPT\(\s*(\w+)\s*\)", text)
        if len(names) != 1:
            raise ProjectError(f"{path}: needs one SCRIPT(Name) {{ ... }};, and has {len(names)}")
        self.path = path
        self.name = names[0]
        self.exports = []
        for kind, field, default in re.findall(
                r"\bEXPORT\(\s*(\w+)\s*,\s*(\w+)\s*,\s*((?:[^()]|\([^()]*\))+?)\s*\)\s*;", text):
            if kind not in ("int", "fx"):
                raise ProjectError(f"{path}: EXPORT({kind}, {field}, ...): an int or an fx")
            self.exports.append(dict(name=field, kind="int" if kind == "int" else "fixed", text=default))
        if len(self.exports) != len(re.findall(r"\bEXPORT\(", text)):
            raise ProjectError(f"{path}: an EXPORT that isn't EXPORT(int or fx, name, value);")
        self.signals = re.findall(r"\bSIGNAL\(\s*(\w+)\s*\)", text)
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

    def load_scene(self, path):
        return read_json(self.folder / path)

    def save_scene(self, path, scene):
        (self.folder / path).write_text(scene_text(scene), encoding="utf-8")

    def save_settings(self):
        (self.folder / PROJECT_FILE).write_text(json.dumps(self.settings, indent=2) + "\n", encoding="utf-8")

    def expand(self, path, _inside=()):
        """A scene with its instances replaced by what they hold: (root, connections with paths from the root)."""
        if path in _inside:
            raise ProjectError(f"{path}: contains itself, through {' > '.join(_inside)}")
        scene = copy.deepcopy(self.load_scene(path))
        connections = list(scene.get("connections", []))

        def walk(node, where):
            if "instance" in node:
                inner, inner_connections = self.expand(node["instance"], _inside + (path,))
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


def join(a, b):
    if a == ".":
        return b
    return a if b == "." else f"{a}/{b}"
