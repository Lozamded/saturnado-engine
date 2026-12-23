"""A project on disk: project.saturnado, its scenes, and what its scripts declare."""
import copy
import json
import re
from pathlib import Path

from . import nodes

PROJECT_FILE = "project.saturnado"
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


class ProjectError(Exception):
    pass


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ProjectError(f"{path}: not found") from None
    except json.JSONDecodeError as e:
        raise ProjectError(f"{path}:{e.lineno}: {e.msg}") from None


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


class ScriptInfo:
    """What the build and the inspector need of a script, read from its SCRIPT, EXPORT_* and SIGNAL lines."""

    def __init__(self, path):
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        names = re.findall(r"\bSCRIPT\(\s*(\w+)", text)
        if len(names) != 1:
            raise ProjectError(f"{path}: needs one SCRIPT(Name, ...), and has {len(names)}")
        self.name = names[0]
        self.exports = [
            dict(name=field, kind="int" if kind == "INT" else "fixed", text=default.strip())
            for kind, field, default in re.findall(
                r"\bEXPORT_(INT|FIXED)\(\s*\w+\s*,\s*(\w+)\s*,\s*([^()]+?)\s*\)", text)
        ]
        self.signals = re.findall(r"\bSIGNAL\(\s*(\w+)\s*\)", text)
        self.functions = re.findall(r"^\s*(?:void\s+)?(\w+)\s*\(\s*Node\s*\*\s*\w+\s*,\s*Node\s*\*\s*\w+\s*\)\s*\{",
                                    text, flags=re.M)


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
