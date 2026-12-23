"""The editor, driven with no screen."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from saturnado_tools import nodes  # noqa: E402
from saturnado_tools.compiler import Compiler  # noqa: E402
from saturnado_tools.editor import Window  # noqa: E402
from saturnado_tools.project import Project, ProjectError  # noqa: E402


def mouse(view, kind, point, button=Qt.LeftButton):
    """An event as the mouse would send it: PySide6's QtTest isn't in every distribution."""
    point = QPointF(point)
    held = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
    changed = Qt.NoButton if kind == QEvent.MouseMove else button
    QApplication.sendEvent(view, QMouseEvent(kind, point, view.mapToGlobal(point), changed, held, Qt.NoModifier))


def click(view, point, button=Qt.LeftButton):
    mouse(view, QEvent.MouseButtonPress, point, button)
    mouse(view, QEvent.MouseButtonRelease, point, button)


class Editor(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.temporary = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temporary)
        self.folder = self.temporary / "game"
        shutil.copytree(ROOT / "demo", self.folder, ignore=shutil.ignore_patterns("build"))
        self.window = Window(self.folder)
        self.window.show()
        self.window.open("scenes/level.scene")
        self.app.processEvents()
        self.addCleanup(self.close)

    def close(self):
        self.window.document.saved = json.dumps(self.window.document.scene)
        self.window.close()

    def at(self, x, y):
        view = self.window.viewport
        return (QPointF(x, y) * view.zoom + view.pan).toPoint()

    def find(self, name):
        def walk(node, where):
            if node["name"] == name:
                return where
            for i, child in enumerate(node.get("children", [])):
                found = walk(child, where + (i,))
                if found is not None:
                    return found
        return walk(self.window.document.scene["root"], ())

    def test_open_disc_folder_says_when_there_is_no_disc(self):
        with self.assertRaisesRegex(ProjectError, "no disc yet"):
            self.window.disc_open()

    def test_every_node_of_every_scene_can_be_inspected(self):
        for path in self.window.project.scene_paths():
            self.window.open(path)
            document = self.window.document

            def walk(node, where):
                self.window.select(where)
                self.window.viewport.repaint()
                for i, child in enumerate(node.get("children", [])):
                    walk(child, where + (i,))
            walk(document.scene["root"], ())
            self.assertFalse(document.dirty, f"looking at {path} changed it")

    def test_every_type_can_be_added(self):
        document = self.window.document
        for name in nodes.TYPES:
            document.selected = ()
            self.window.edit(lambda: document.add_type(name))
            self.window.viewport.repaint()
            self.assertEqual(document.node()["type"], name)

    def test_click_and_drag_moves_and_undoes_as_one(self):
        view, document = self.window.viewport, self.window.document
        mouse(view, QEvent.MouseButtonPress, self.at(152, 136))
        self.assertEqual(document.node()["name"], "Coin1")
        mouse(view, QEvent.MouseMove, self.at(160, 130))
        mouse(view, QEvent.MouseMove, self.at(172, 126))
        mouse(view, QEvent.MouseButtonRelease, self.at(172, 126))
        self.assertEqual(document.node()["props"], {"x": 172, "y": 126})
        self.assertEqual(self.window.fields["x"].value(), 172)
        document.undo()
        self.assertEqual(document.node()["props"], {"x": 152, "y": 136})
        self.assertFalse(document.dirty)

    def test_paint_and_erase_tiles(self):
        view, document = self.window.viewport, self.window.document
        self.window.select(self.find("Ground"))
        self.window.tile = 2
        self.window.paint_action.setChecked(True)
        click(view, self.at(40, 40), Qt.LeftButton)
        self.assertEqual(document.node()["props"]["cells"][2][2], 2)
        click(view, self.at(40, 40), Qt.RightButton)
        self.assertEqual(document.node()["props"]["cells"][2][2], -1)

    def test_rename_keeps_the_connections(self):
        document = self.window.document
        document.selected = self.find("Goal")
        document.rename("Flag")
        self.assertIn("Flag", [c["from"] for c in document.scene["connections"]])
        document.delete()
        self.assertNotIn("Flag", [c["from"] for c in document.scene["connections"]])

    def test_a_scene_cannot_go_inside_itself(self):
        self.window.open("scenes/coin.scene")
        with self.assertRaises(ProjectError):
            self.window.document.add_instance("scenes/level.scene")

    def test_what_it_saves_compiles(self):
        document = self.window.document
        document.selected = self.find("Coins")
        self.window.edit(lambda: document.add_instance("scenes/coin.scene"))
        self.window.set_prop("x", 300.5)
        self.window.set_export("value", 5)
        self.window.save()
        Compiler(Project(self.folder), self.temporary / "out").compile()
        self.assertIn(str(int(300.5 * 65536)), (self.temporary / "out/project.c").read_text())


if __name__ == "__main__":
    unittest.main()
