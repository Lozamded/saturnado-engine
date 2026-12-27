"""The editor, driven with no screen."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QDropEvent, QKeyEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402
from saturnado_tools import nodes  # noqa: E402
from saturnado_tools.build import build  # noqa: E402
from saturnado_tools.compiler import Compiler  # noqa: E402
from saturnado_tools.editor import ResizeMap, Window  # noqa: E402
from saturnado_tools.manager import Manager, NewProject, ProjectList, Session  # noqa: E402
from saturnado_tools.project import Project, ProjectError, new_project  # noqa: E402


def mouse(view, kind, point, button=Qt.LeftButton, keys=Qt.NoModifier):
    """An event as the mouse would send it: PySide6's QtTest isn't in every distribution."""
    point = QPointF(point)
    held = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
    changed = Qt.NoButton if kind == QEvent.MouseMove else button
    QApplication.sendEvent(view, QMouseEvent(kind, point, view.mapToGlobal(point), changed, held, keys))


def click(view, point, button=Qt.LeftButton, keys=Qt.NoModifier):
    mouse(view, QEvent.MouseButtonPress, point, button, keys)
    mouse(view, QEvent.MouseButtonRelease, point, button, keys)


class Editor(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.temporary = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.temporary)
        self.folder = self.temporary / "game"
        shutil.copytree(ROOT / "demos/moonrun", self.folder, ignore=shutil.ignore_patterns("build"))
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

    def test_connecting_to_a_new_function_adds_it_to_the_script(self):
        self.window.open("scenes/coin.scene")
        self.window.connect_(".", "body_exited", ".", "coin_on_body_exited")
        self.window.save()
        self.assertIn("coin_on_body_exited(Node *self, Node *other)", (self.folder / "scripts/coin.c").read_text())
        Compiler(Project(self.folder), self.temporary / "out").compile()
        with self.assertRaisesRegex(ProjectError, "crab.c has another"):
            self.window.connect_(".", "body_exited", ".", "crab_on_body_entered")
        with self.assertRaisesRegex(ProjectError, "no script"):
            self.window.connect_(".", "body_exited", "Sprite", "anything")

    def test_a_new_script_compiles(self):
        with mock.patch("saturnado_tools.editor.QInputDialog.getText", return_value=("space cat", True)):
            self.window.open("scenes/title.scene")
            self.window.select(self.find("Runner"))
            self.window.script_new()
        self.window.save()
        project = Project(self.folder)
        self.assertEqual(project.scripts["scripts/space_cat.c"].callbacks, ["_ready", "_process"])
        build(project, "host", lambda _: None)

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
        self.window.tools["paint"].setChecked(True)
        click(view, self.at(40, 40), Qt.LeftButton)
        self.assertEqual(document.node()["props"]["cells"][2][2], 2)
        click(view, self.at(40, 40), Qt.RightButton)
        self.assertEqual(document.node()["props"]["cells"][2][2], -1)

    def ground(self, tool, tile=2):
        """The Ground map (64 x 14, of 16 dots) with a tool on; returns a function that gives its cells."""
        self.window.select(self.find("Ground"))
        self.window.tile = tile
        self.window.tools[tool].setChecked(True)
        return self.window.document.cells

    def drag(self, start, end, button=Qt.LeftButton):
        view = self.window.viewport
        mouse(view, QEvent.MouseButtonPress, self.at(*start), button)
        mouse(view, QEvent.MouseMove, self.at(*end), button)
        view.repaint()
        mouse(view, QEvent.MouseButtonRelease, self.at(*end), button)

    def test_a_fast_stroke_leaves_no_gaps(self):
        cells = self.ground("paint")
        self.drag((8, 8), (8 + 16 * 9, 8))
        self.assertEqual(cells()[0][:11], [2] * 10 + [-1])
        self.window.document.undo()
        self.assertEqual(cells()[0][:11], [-1] * 11)

    def test_rectangle(self):
        cells = self.ground("rect")
        self.drag((8 + 16 * 4, 8 + 16 * 3), (8 + 16 * 2, 8 + 16))         # from the far corner
        self.assertEqual([row[1:6] for row in cells()[:5]], [[-1] * 5, *[[-1, 2, 2, 2, -1]] * 3, [-1] * 5])
        self.drag((8 + 16 * 3, 8 + 16 * 2), (8 + 16 * 3, 8 + 16 * 2), Qt.RightButton)
        self.assertEqual(cells()[2][1:6], [-1, 2, -1, 2, -1])
        self.window.document.undo()
        self.window.document.undo()
        self.assertFalse(self.window.document.dirty)

    def test_escape_drops_the_rectangle_then_the_tool(self):
        cells, view = self.ground("rect"), self.window.viewport
        before = json.dumps(cells())
        escape = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
        mouse(view, QEvent.MouseButtonPress, self.at(8, 8))
        mouse(view, QEvent.MouseMove, self.at(40, 40))
        view.keyPressEvent(escape)
        mouse(view, QEvent.MouseButtonRelease, self.at(40, 40))
        self.assertEqual(json.dumps(cells()), before)
        self.assertEqual(self.window.tool(), "rect")
        view.keyPressEvent(escape)
        self.assertIsNone(self.window.tool())

    def test_a_rectangle_past_the_edges_grows_the_map_only_to_the_right_and_down(self):
        cells = self.ground("rect")
        self.drag((-40, 8 + 16 * 13), (8, 8 + 16 * 15))
        self.assertEqual((len(cells()), len(cells()[0])), (16, 64))
        self.assertEqual([row[:2] for row in cells()[13:]], [[2, 1], [2, -1], [2, -1]])
        self.assertIn("64 x 16", self.window.fields["map_size"].text())

    def test_fill_keeps_to_what_touches(self):
        cells = self.ground("fill")
        click(self.window.viewport, self.at(8, 8 + 16 * 12))     # the grass up to the first pit
        self.assertEqual(cells()[12][13:19], [2, 2, -1, -1, 0, 0])
        self.assertEqual(cells()[13][0], 1)
        click(self.window.viewport, self.at(-20, 8))             # outside: nothing
        self.window.document.undo()
        self.assertFalse(self.window.document.dirty)

    def test_pick(self):
        self.ground("pick")
        click(self.window.viewport, self.at(8, 8))               # no tile there
        self.assertEqual((self.window.tile, self.window.tool()), (2, "pick"))
        click(self.window.viewport, self.at(8, 8 + 16 * 13))
        self.assertEqual((self.window.tile, self.window.tool()), (1, "paint"))
        self.window.tools["fill"].setChecked(True)
        click(self.window.viewport, self.at(8, 8 + 16 * 12), keys=Qt.ControlModifier)
        self.assertEqual((self.window.tile, self.window.tool()), (0, "fill"))
        self.assertFalse(self.window.document.dirty)

    def test_resize(self):
        cells = self.ground("paint")
        old = json.loads(json.dumps(cells()))
        dialog = ResizeMap(self.window.document)
        dialog.columns.setValue(66)
        dialog.rows.setValue(13)
        dialog.right.setCurrentIndex(1)
        new, cut = dialog.result_cells()
        self.assertEqual(cut, sum(t >= 0 for t in old[13]))
        self.assertIn("cuts off", dialog.note.text())
        self.assertEqual(new, [[-1, -1, *row] for row in old[:13]])

        def answer():       # the real dialog: PySide6 crashes if a method of its class is replaced
            shown = self.app.activeModalWidget()
            shown.columns.setValue(66)
            shown.rows.setValue(13)
            shown.right.setCurrentIndex(1)
            shown.accept()
        QTimer.singleShot(0, answer)
        self.window.fields["map_size"].click()
        self.assertEqual(cells(), new)
        self.window.edit(self.window.document.undo)
        self.assertEqual(cells(), old)

    def test_a_tool_finds_the_only_map(self):
        self.window.tools["paint"].setChecked(True)
        self.assertIn("Choose which TileMap", self.window.statusBar().currentMessage())
        self.window.document.selected = self.find("Sky")
        self.window.edit(self.window.document.delete)
        self.window.tool_off()
        self.window.tools["paint"].setChecked(True)
        self.assertEqual(self.window.document.node()["name"], "Ground")

    def test_a_dropped_scene_joins_the_others_of_its_kind(self):
        window, document = self.window, self.window.document
        window.select(self.find("Ground"))
        window.scene_drop("scenes/coin.scene", QPointF(101, 59), 8)
        self.assertEqual(document.name_path(document.selected), "Coins/Coin")
        self.assertEqual(document.node()["props"], {"x": 104, "y": 56})
        document.selected = self.find("Walls")
        window.scene_drop("scenes/crab.scene", QPointF(30.4, 20), 1)
        self.assertEqual(document.name_path(document.selected), "Walls/Crab")
        window.edit(document.undo)
        window.edit(document.undo)
        self.assertFalse(document.dirty)

    def test_a_drop_on_the_view(self):
        self.window.scenes.setCurrentRow(self.window.project.scene_paths().index("scenes/coin.scene"))
        data = self.window.scenes.mimeData(self.window.scenes.selectedItems())
        drop = QDropEvent(QPointF(self.at(50, 60)), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        self.window.viewport.dropEvent(drop)
        self.app.processEvents()
        self.assertEqual(self.window.document.node()["props"], {"x": 50, "y": 60})

    def test_rename_keeps_the_connections(self):
        document = self.window.document
        document.selected = self.find("Goal")
        document.rename("Flag")
        self.assertIn("Flag", [c["from"] for c in document.scene["connections"]])
        document.delete()
        self.assertNotIn("Flag", [c["from"] for c in document.scene["connections"]])

    def test_the_inspector_renames(self):
        window, document = self.window, self.window.document
        window.select(self.find("Goal"))
        self.assertEqual(window.fields["name"].text(), "Goal")

        def type_name(text):
            window.fields["name"].setText(text)
            window.fields["name"].setModified(True)
        type_name("Flag")
        window.fields["name"].editingFinished.emit()
        self.app.processEvents()
        self.assertEqual(document.node()["name"], "Flag")
        self.assertEqual(window.tree.currentItem().text(0), "Flag")
        self.assertIn("Flag", [c["from"] for c in document.scene["connections"]])
        where = document.selected
        type_name("Finish")                 # and another node is chosen before Enter
        window.select(())
        self.app.processEvents()
        self.assertEqual(document.node(where)["name"], "Finish")
        self.assertEqual(document.selected, ())
        window.select(where)
        type_name("End")
        window.save()                       # or it is saved
        self.assertIn('"End"', (self.folder / "scenes/level.scene").read_text())

    def test_a_rename_tells_of_the_scripts_that_use_the_name(self):
        self.window.open("scenes/player.scene")
        self.window.select(self.find("Sprite"))
        self.window.rename("Picture")
        self.assertIn('scripts/player.c has "Sprite"', self.window.log.toPlainText())

    def file_rename(self, path, name):
        with mock.patch("saturnado_tools.editor.QInputDialog.getText", return_value=(name, True)):
            self.window.file_rename(path)

    def test_renamed_files_are_followed_everywhere(self):
        window, document = self.window, self.window.document
        document.selected = self.find("Goal")
        window.edit(lambda: document.set_prop("x", 77))         # not saved
        for path, name in (("scenes/level.scene", "Moon Base"), ("scenes/spark.scene", "flash"),
                           ("scenes/title.scene", "start"), ("scenes/coin.scene", "gem"),
                           ("scripts/player.c", "hero"), ("assets/tiles.png", "Ground-1"),
                           ("assets/player.png", "hero"), ("assets/jump.wav", "hop")):
            self.file_rename(path, name)
        self.assertEqual(document.path, "scenes/moon_base.scene")
        self.assertTrue(document.dirty)
        saved = (self.folder / "scenes/moon_base.scene").read_text()
        self.assertNotIn('"x": 77', saved)                      # what wasn't saved still isn't
        self.assertIn("scenes/gem.scene", saved)
        window.edit(document.undo)                              # and undo doesn't bring the old paths back
        self.assertFalse(document.dirty)
        self.assertNotIn("scenes/coin.scene", json.dumps(document.scene))
        self.assertIn("assets/Ground-1.png", [window.assets.item(i).text() for i in range(window.assets.count())])
        project = Project(self.folder)
        self.assertEqual(project.settings["main_scene"], "scenes/start.scene")
        self.assertIn("&scene_flash", (self.folder / "scripts/coin.c").read_text())
        old = ("coin.scene", "level.scene", "player.c", "tiles.png", "player.png", "jump.wav")
        for path in project.scene_paths():
            text = (self.folder / path).read_text()
            self.assertFalse([name for name in old if f"/{name}" in text], path)
        build(project, "host", lambda _: None)

    def test_a_rename_never_overwrites(self):
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        for path, name, why in (("scenes/coin.scene", "crab", "exists already"), ("assets/coin.png", "flag", "exists"),
                                ("scripts/coin.c", " ", "needs a letter"), ("assets/coin.png", "../..", "needs a letter")):
            with self.assertRaisesRegex(ProjectError, why):
                self.file_rename(path, name)
        self.file_rename("scenes/coin.scene", "Coin")           # the same name
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})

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



class Projects(unittest.TestCase):
    """The project manager, with a list of its own: never the user's."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.folder)
        self.config = self.folder / "config/projects.json"
        self.session = Session(ProjectList(self.config))
        self.session.projects.folders = []
        self.addCleanup(self.close)

    def close(self):
        if self.session.window:
            self.session.window.leaving = True
            self.session.window.close()

    def make(self, title):
        self.session.create(self.folder / title.lower(), title)
        return self.folder / title.lower()

    def test_a_new_project_opens_and_is_remembered(self):
        self.session.manage()
        one = self.make("One")
        self.assertIsInstance(self.session.window, Window)
        self.assertIn("One", self.session.window.windowTitle())
        again = ProjectList(self.config)
        self.assertEqual((again.folders, again.location), ([one], self.folder))

    def test_changing_projects_puts_the_last_first(self):
        one, two = self.make("One"), self.make("Two")
        self.session.window.project_menu_fill()
        self.assertIn("One", [a.text() for a in self.session.window.project_menu.actions()])
        self.session.open(one)
        self.assertEqual(self.session.window.project.folder, one)
        self.assertEqual(self.session.projects.folders, [one, two])

    def test_unsaved_work_can_stop_the_change(self):
        one, two = self.make("One"), self.make("Two")
        window = self.session.window
        window.edit(lambda: window.document.add({"name": "Extra", "type": "Node2D"}))
        for answer, leaves in ((QMessageBox.Cancel, False), (QMessageBox.Save, True)):
            with mock.patch.object(QMessageBox, "question", return_value=answer) as asked:
                self.session.open(one)
            self.assertEqual(asked.call_count, 1)
            self.assertEqual(self.session.window is not window, leaves)
        self.assertIn("Extra", (two / "scenes/main.scene").read_text())

    def test_a_running_build_stops_the_change(self):
        one, _ = self.make("One"), self.make("Two")
        window = self.session.window
        window.process = object()
        with self.assertRaisesRegex(ProjectError, "still running"):
            self.session.open(one)
        window.process = None
        self.assertIs(self.session.window, window)

    def test_a_broken_project_leaves_the_open_one(self):
        self.make("One")
        window = self.session.window
        new_project(self.folder / "bad", "Bad")
        (self.folder / "bad/project.saturnado").write_text("{")
        with self.assertRaises(ProjectError):
            self.session.open(self.folder / "bad")
        self.assertIs(self.session.window, window)

    def test_the_list_shows_what_is_gone_and_removing_deletes_nothing(self):
        one, two = self.make("One"), self.make("Two")
        self.session.manage()
        manager = self.session.window
        self.assertIsInstance(manager, Manager)
        manager.remove()
        self.assertTrue((two / "project.saturnado").is_file())
        self.assertEqual(self.session.projects.folders, [one])
        shutil.rmtree(one)
        manager.fill()
        self.assertIn("not found", manager.list.item(0).text())
        self.assertFalse(manager.open_button.isEnabled())

    def test_the_dialog_refuses_a_folder_in_use(self):
        dialog = NewProject(self.folder)
        self.assertFalse(dialog.create.isEnabled())
        dialog.title.setText("Niño's Game")
        self.assertTrue(dialog.create.isEnabled())
        self.assertEqual(dialog.folder, self.folder / "nino_s_game")
        new_project(dialog.folder, "Niño's Game")
        dialog.check()
        self.assertFalse(dialog.create.isEnabled())

    def test_a_damaged_list_starts_again(self):
        self.config.parent.mkdir()
        self.config.write_text("[1")
        self.assertEqual(ProjectList(self.config).folders, [ROOT / "demos/moonrun"])


if __name__ == "__main__":
    unittest.main()
