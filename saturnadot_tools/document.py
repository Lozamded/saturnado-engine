"""An open scene: its nodes, its selection and its undo. The editor's model, with no window in it."""
import copy
import json

from . import nodes
from .project import ProjectError, file_name, join, scene_renamed, symbol

MAP_SIDE_MAX = 256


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

    def file_renamed(self, old, new):
        """After Project.rename_file: the open scene, unsaved changes and undo included, knows the new path."""
        def follow(text):
            scene = json.loads(text)
            return json.dumps(scene) if scene_renamed(scene, old, new) else text
        self.path = new if self.path == old else self.path
        scene_renamed(self.scene, old, new)
        self.saved = follow(self.saved)
        for steps in (self.undos, self.redos):
            steps[:] = [(follow(text), selected) for text, selected in steps]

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

    def place_for(self, path):
        """Where a scene dropped on the view goes: in the plain node chosen, else beside the others of its kind."""
        node = self.node()
        if self.selected and node.get("type") in ("Node", "Node2D", "Parallax2D"):
            return self.selected
        found = ()

        def walk(node, where):
            nonlocal found
            for i, child in enumerate(node.get("children", [])):
                if child.get("instance") == path:
                    found = where
                walk(child, where + (i,))
        walk(self.scene["root"], ())
        return found

    def position(self, where):
        """Where a node is on the scene, its parents' places added."""
        x = y = 0.0
        for depth in range(len(where) + 1):
            above = self.resolved(self.node(where[:depth]))
            x += float(nodes.value(above, "x"))
            y += float(nodes.value(above, "y"))
        return x, y

    def _instance_check(self, path):
        """Refused here and not at the build: the viewport would go round for ever."""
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

    def add_instance(self, path, props=None):
        self._instance_check(path)
        name = path.rsplit("/", 1)[-1].removesuffix(".scene")
        self.add({"name": name[:1].upper() + name[1:], "instance": path, **({"props": props} if props else {})})

    def branch_problem(self):
        """Why the node chosen can't be made a scene, or None."""
        if not self.selected:
            return "The first node is this scene already: choose one under it"
        if "instance" in self.node():
            return f"{self.node()['name']} is a scene already: {self.node()['instance']}"
        return None

    def save_branch(self, name):
        """The node chosen and all under it go to a scene file of their own, and an instance of it takes their place.

        The game is the same: the instance keeps the position, and what crosses from one scene to the other stays here.
        Returns the new scene's path.
        """
        if self.branch_problem():
            raise ProjectError(self.branch_problem())
        path = f"scenes/{file_name(name).lower().replace('-', '_')}.scene"
        if (self.project.folder / path).exists():
            raise ProjectError(f"{path} exists already")
        for other in self.project.scene_paths():
            if symbol(other) == symbol(path):
                raise ProjectError(f"{other} has the same name in C, scene_{symbol(path)}")

        here = self.name_path(self.selected)
        root = copy.deepcopy(self.node())
        instance = {"name": root["name"], "instance": path}

        def inside(target):
            return target == here or target.startswith(here + "/")

        def cut(target):
            return target[len(here) + 1:] or "."

        place = {k: root["props"].pop(k) for k in ("x", "y") if k in root.get("props", {})}
        if place:
            instance["props"] = place
        stack = [(root, here)]
        while stack:
            node, where = stack.pop()
            for export, value in list(node.get("exports", {}).items()):
                if not isinstance(value, str) or not value or value.endswith(".scene"):    # not a node
                    continue
                if inside(value):
                    node["exports"][export] = cut(value)
                elif node is root:              # the instance can be given a node of this scene
                    instance.setdefault("exports", {})[export] = node["exports"].pop(export)
                else:
                    raise ProjectError(f"{where}'s {export} is {value}, which would be left out of the new scene: "
                                       f"take it off, or save as a scene a node that holds both")
            stack += [(child, f"{where}/{child['name']}") for child in node.get("children", [])]
        for key in ("props", "exports"):
            if key in root and not root[key]:
                del root[key]

        own, kept = [], []
        for c in self.scene["connections"]:
            if inside(c["from"]) and inside(c["to"]):
                own.append({**c, "from": cut(c["from"]), "to": cut(c["to"])})
            else:
                kept.append(c)
        self.project.save_scene(path, {"root": root, "connections": own})
        self.checkpoint()
        self.scene["connections"] = kept
        self.node(self.selected[:-1])["children"][self.selected[-1]] = instance
        return path

    def delete(self):
        if not self.selected:
            return
        self.checkpoint()
        gone = self.name_path(self.selected)
        parent, last = self.selected[:-1], self.selected[-1]
        del self.node(parent)["children"][last]
        for exports, name in self._given(gone):
            del exports[name]
        self.scene["connections"] = [
            c for c in self.scene["connections"]
            if not any(c[end] == gone or c[end].startswith(gone + "/") for end in ("from", "to"))]
        self.selected = parent

    def duplicate(self):
        if self.selected:
            node = copy.deepcopy(self.node())
            self.selected = self.selected[:-1]
            self.add(node)

    def copied(self):
        """The node chosen and all under it, for paste(), here or in another scene of the project."""
        at = self.name_path(self.selected)
        inside = lambda path: at == "." or path == at or path.startswith(at + "/")
        ends = [(c, inside(c["from"]), inside(c["to"])) for c in self.scene["connections"]]
        return copy.deepcopy({
            "scene": self.path, "at": at, "place": self.position(self.selected), "root": self.node(),
            "connections": [c for c, a, b in ends if a and b], "left": [c for c, a, b in ends if a != b]})

    def paste(self, copied, inside=False):
        """Puts what was copied beside the node chosen (under it if inside, or if it is the root), at the same place
        on the scene. What is said between its own nodes comes with it. Returns what doesn't, a line for each.
        """
        root, at = copy.deepcopy(copied["root"]), copied["at"]
        stack, below = [root], []
        while stack:
            below.append(stack.pop())
            stack += below[-1].get("children", [])
        for path in {node["instance"] for node in below if "instance" in node}:
            self._instance_check(path)
        here, stack = set(), [(self.scene["root"], ".")]
        while stack:
            node, where = stack.pop()
            here.add(where)
            stack += [(child, join(where, child["name"])) for child in self.resolved(node).get("children", [])]

        parent = self.selected if inside else self.selected[:-1]
        self.checkpoint()
        above = self.node(parent)
        root["name"] = self._unique(above, root["name"])
        siblings = above.setdefault("children", [])
        siblings.append(root)
        self.selected = parent + (len(siblings) - 1,)
        self._keep_at(*copied["place"])

        new, notes = self.name_path(self.selected), []

        def follow(path):
            """Where one of the nodes copied is now; None for any other."""
            if at == ".":
                return join(new, path)
            return new + path[len(at):] if path == at or path.startswith(at + "/") else None
        for node in below:
            for name, value in list(node.get("exports", {}).items()):
                if not isinstance(value, str) or not value or value.endswith(".scene"):    # not a node
                    continue
                now = follow(value)
                if now is None and value not in here:
                    notes.append(f"{node['name']}'s {name} was {value}, which isn't in {self.path}: choose it again")
                    del node["exports"][name]
                elif now is not None:
                    node["exports"][name] = now
            if node.get("exports") == {}:
                del node["exports"]
        self.scene["connections"] += [{**c, "from": follow(c["from"]), "to": follow(c["to"])}
                                      for c in copied["connections"]]
        notes += [f"the signal {c['signal']} from {c['from']} to {c['to']} ({c['method']}) wasn't copied: one of the two "
                  "is outside what was copied" for c in copied["left"]]
        return notes

    def move(self, step):
        """Up or down among its siblings: what is lower in the tree is drawn over."""
        if not self.selected:
            return
        siblings, i = self.node(self.selected[:-1])["children"], self.selected[-1]
        if 0 <= i + step < len(siblings):
            self.checkpoint()
            siblings[i], siblings[i + step] = siblings[i + step], siblings[i]
            self.selected = self.selected[:-1] + (i + step,)

    def put(self, source, parent, number):
        """Takes a node to a place among another's children (or its own parent's), as they are before it goes.

        It stays where it is on the scene, and its signals follow it. True if anything changed.
        """
        if not source or parent[:len(source)] == source:
            raise ProjectError("A node can't go inside itself")
        depth, last = len(source) - 1, source[-1]
        same = parent == source[:-1]
        if same and number in (last, last + 1):
            return False
        self.checkpoint()
        old, (x, y) = self.name_path(source), self.position(source)
        node = self.node(source[:-1])["children"].pop(last)
        # What came after it is a place earlier now.
        if same and number > last:
            number -= 1
        elif parent[:depth] == source[:-1] and len(parent) > depth and parent[depth] > last:
            parent = parent[:depth] + (parent[depth] - 1,) + parent[depth + 1:]
        above = self.node(parent)
        node["name"] = self._unique(above, node["name"])
        above.setdefault("children", []).insert(number, node)
        self.selected = parent + (number,)
        if not same:
            self._keep_at(x, y)
            self._connections_follow(old, self.name_path(self.selected))
        return True

    def _keep_at(self, x, y):
        """The node chosen goes to a place on the scene, wherever its parents are."""
        now = self.position(self.selected)
        for name, moved in (("x", x - now[0]), ("y", y - now[1])):
            if moved:
                value = round(float(nodes.value(self.resolved(self.node()), name)) + moved, 3)
                self._set_prop(name, int(value) if value == int(value) else value)

    def node_paths(self):
        """Every node of the scene, not those inside its instances."""
        def walk(node, where):
            yield self.name_path(where)
            for i, child in enumerate(node.get("children", [])):
                yield from walk(child, where + (i,))
        return list(walk(self.scene["root"], ()))

    def _given(self, path):
        """[(exports, name)] of the scripts that were given this node, or one inside it."""
        found, stack = [], [self.scene["root"]]
        while stack:
            node = stack.pop()
            exports = node.get("exports", {})
            found += [(exports, name) for name, value in exports.items()
                      if isinstance(value, str) and (value == path or value.startswith(path + "/"))]
            stack += node.get("children", [])
        return found

    def _connections_follow(self, old, new):
        for exports, name in self._given(old):
            exports[name] = new + exports[name][len(old):]
        for c in self.scene["connections"]:
            for end in ("from", "to"):
                if c[end] == old or c[end].startswith(old + "/"):
                    c[end] = new + c[end][len(old):]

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
        if self.selected:
            self._connections_follow(old, self.name_path(self.selected))

    def set_prop(self, name, value, key=None):
        self.set_props({name: value}, key)

    def set_props(self, values, key=None):
        """Several at once, undone as one."""
        self.checkpoint(key)
        for name, value in values.items():
            self._set_prop(name, value)

    def _set_prop(self, name, value):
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
        node = self.node()
        exports = node.setdefault("exports", {})
        exports[name] = value
        if value == "" and not (self.base(node) or {}).get("exports", {}).get(name):
            del exports[name]           # no node, as the script has it
        if not exports:
            del node["exports"]

    def set_script(self, path):
        self.checkpoint()
        node = self.node()
        node.pop("exports", None)
        if path:
            node["script"] = path
        else:
            node.pop("script", None)

    # A TileMap's cells

    def cells(self):
        return nodes.value(self.resolved(self.node()), "cells")

    def paint(self, tiles, key=None):
        """tiles: {(column, row): tile}, -1 for none. The map grows to the right and down. True if it changed."""
        old = self.cells()
        height, width = len(old), len(old[0]) if old else 0
        tiles = {(c, r): tile for (c, r), tile in tiles.items() if 0 <= c < MAP_SIDE_MAX and 0 <= r < MAP_SIDE_MAX
                 and (tile >= 0 or (r < height and c < width))}
        if not any(r >= height or c >= width or old[r][c] != tile for (c, r), tile in tiles.items()):
            return False
        width, height = max(width, *(c + 1 for c, _ in tiles)), max(height, *(r + 1 for _, r in tiles))
        cells = [list(row) + [-1] * (width - len(row)) for row in old]
        cells += [[-1] * width for _ in range(height - len(cells))]
        for (c, r), tile in tiles.items():
            cells[r][c] = tile
        self.set_prop("cells", cells, key)
        return True

    def touching(self, column, row):
        """The cell there and those like it that touch it by a side; none outside the map."""
        cells = self.cells()
        if not (0 <= row < len(cells) and 0 <= column < len(cells[0])):
            return set()
        old, seen, left = cells[row][column], {(column, row)}, [(column, row)]
        while left:
            c, r = left.pop()
            for spot in ((c + 1, r), (c - 1, r), (c, r + 1), (c, r - 1)):
                if (spot not in seen and 0 <= spot[1] < len(cells) and 0 <= spot[0] < len(cells[0])
                        and cells[spot[1]][spot[0]] == old):
                    seen.add(spot)
                    left.append(spot)
        return seen

    def resized(self, columns, rows, right=False, bottom=False):
        """The cells at another size, and how many tiles that cuts off. right, bottom: what is there keeps to that side."""
        old = self.cells()
        left = columns - (len(old[0]) if old else 0) if right else 0
        top = rows - len(old) if bottom else 0
        new = [[-1] * columns for _ in range(rows)]
        cut = 0
        for r, line in enumerate(old):
            for c, tile in enumerate(line):
                if 0 <= r + top < rows and 0 <= c + left < columns:
                    new[r + top][c + left] = tile
                else:
                    cut += tile >= 0
        return new, cut
