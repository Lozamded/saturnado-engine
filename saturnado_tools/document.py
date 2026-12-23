"""An open scene: its nodes, its selection and its undo. The editor's model, with no window in it."""
import copy
import json

from . import nodes
from .project import ProjectError


class Document:
    def __init__(self, project, path):
        self.project = project
        self.path = path
        self.scene = project.load_scene(path)
        self.scene.setdefault("connections", [])
        self.saved = json.dumps(self.scene)
        self.undos, self.redos = [], []
        self.selected = ()          # the children's numbers from the root; () is the root
        self._last_key = None

    @property
    def dirty(self):
        return json.dumps(self.scene) != self.saved

    def save(self):
        self.project.save_scene(self.path, self.scene)
        self.saved = json.dumps(self.scene)
        self._last_key = None

    # Undo keeps whole scenes: they are small.

    def checkpoint(self, key=None):
        """Before a change. Changes in a row with one key (a drag, a word typed) undo as one."""
        if key is None or key != self._last_key:
            self.undos.append((json.dumps(self.scene), self.selected))
            del self.undos[:-200]
        self.redos.clear()
        self._last_key = key

    def end_group(self):
        self._last_key = None

    def _swap(self, source, target):
        if source:
            target.append((json.dumps(self.scene), self.selected))
            text, self.selected = source.pop()
            self.scene = json.loads(text)
            self._last_key = None

    def undo(self):
        self._swap(self.undos, self.redos)

    def redo(self):
        self._swap(self.redos, self.undos)

    # Nodes

    def node(self, where=None):
        node = self.scene["root"]
        for i in self.selected if where is None else where:
            node = node["children"][i]
        return node

    def base(self, node):
        """What an instance is made of (its scene's root), or None."""
        if "instance" not in node:
            return None
        return self.project.expand(node["instance"])[0]

    def resolved(self, node):
        """The node with its instance's type, script, properties and children under its own."""
        base = self.base(node)
        if base is None:
            return node
        return {**base, "name": node["name"], "props": {**base.get("props", {}), **node.get("props", {})},
                "exports": {**base.get("exports", {}), **node.get("exports", {})},
                "children": base.get("children", []) + node.get("children", [])}

    def name_path(self, where):
        names, node = [], self.scene["root"]
        for i in where:
            node = node["children"][i]
            names.append(node["name"])
        return "/".join(names) or "."

    def _unique(self, parent, name, skip=None):
        taken = {c["name"] for c in self.resolved(parent).get("children", []) if c is not skip}
        if name not in taken:
            return name
        stem = name.rstrip("0123456789") or name
        number = 2
        while f"{stem}{number}" in taken:
            number += 1
        return f"{stem}{number}"

    def add(self, node):
        self.checkpoint()
        parent = self.node()
        node["name"] = self._unique(parent, node["name"])
        parent.setdefault("children", []).append(node)
        self.selected += (len(parent["children"]) - 1,)

    def add_type(self, type_name):
        self.add({"name": type_name, "type": type_name})

    def add_instance(self, path):
        # Refused here and not at the build: the viewport would go round for ever.
        def uses(scene_path, seen=()):
            if scene_path == self.path or scene_path in seen:
                return True
            stack = [self.project.load_scene(scene_path)["root"]]
            while stack:
                node = stack.pop()
                if "instance" in node and uses(node["instance"], seen + (scene_path,)):
                    return True
                stack += node.get("children", [])
            return False
        if uses(path):
            raise ProjectError(f"{path} holds this scene: it can't go inside itself")
        name = path.rsplit("/", 1)[-1].removesuffix(".scene")
        self.add({"name": name[:1].upper() + name[1:], "instance": path})

    def delete(self):
        if not self.selected:
            return
        self.checkpoint()
        gone = self.name_path(self.selected)
        parent, last = self.selected[:-1], self.selected[-1]
        del self.node(parent)["children"][last]
        self.scene["connections"] = [
            c for c in self.scene["connections"]
            if not any(c[end] == gone or c[end].startswith(gone + "/") for end in ("from", "to"))]
        self.selected = parent

    def duplicate(self):
        if self.selected:
            node = copy.deepcopy(self.node())
            self.selected = self.selected[:-1]
            self.add(node)

    def move(self, step):
        """Up or down among its siblings: what is lower in the tree is drawn over."""
        if not self.selected:
            return
        siblings, i = self.node(self.selected[:-1])["children"], self.selected[-1]
        if 0 <= i + step < len(siblings):
            self.checkpoint()
            siblings[i], siblings[i + step] = siblings[i + step], siblings[i]
            self.selected = self.selected[:-1] + (i + step,)

    def rename(self, name):
        node = self.node()
        name = name.strip().replace("/", "_")
        if not name or name in (".", "..") or name == node["name"]:
            return
        self.checkpoint()
        old = self.name_path(self.selected)
        if self.selected:
            name = self._unique(self.node(self.selected[:-1]), name, node)
        node["name"] = name
        new = self.name_path(self.selected)
        if self.selected:
            for c in self.scene["connections"]:
                for end in ("from", "to"):
                    if c[end] == old or c[end].startswith(old + "/"):
                        c[end] = new + c[end][len(old):]

    def set_prop(self, name, value, key=None):
        self.checkpoint(key)
        node = self.node()
        base = self.base(node)
        plain = nodes.value(base, name) if base else nodes.properties(node["type"])[name]["default"]
        props = node.setdefault("props", {})
        if value == plain:
            props.pop(name, None)       # only what differs is written
        else:
            props[name] = value

    def set_export(self, name, value, key=None):
        self.checkpoint(key)
        self.node().setdefault("exports", {})[name] = value

    def set_script(self, path):
        self.checkpoint()
        node = self.node()
        node.pop("exports", None)
        if path:
            node["script"] = path
        else:
            node.pop("script", None)

    def paint(self, column, row, tile, key):
        """Puts a tile (-1 none), growing the map to the right and down. True if it changed."""
        cells = nodes.value(self.resolved(self.node()), "cells")
        if column < 0 or row < 0 or column >= 256 or row >= 256:
            return False
        height, width = len(cells), len(cells[0]) if cells else 0
        inside = row < height and column < width
        if (inside and cells[row][column] == tile) or (not inside and tile < 0):
            return False
        width, height = max(width, column + 1), max(height, row + 1)
        cells = [list(r) + [-1] * (width - len(r)) for r in cells]
        cells += [[-1] * width for _ in range(height - len(cells))]
        cells[row][column] = tile
        self.set_prop("cells", cells, key)
        return True
