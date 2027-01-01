"""The editor, driven with no screen."""
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor, QImage, QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QKeyEvent, QMouseEvent, QWheelEvent)
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QAbstractItemView, QApplication, QDialog, QDialogButtonBox, QMenu, QMessageBox, QPushButton  # noqa: E402
from saturnadot_tools import audio, editor_settings, fit, icons, nodes, sounds  # noqa: E402
from saturnadot_tools.build import build  # noqa: E402
from saturnadot_tools.compiler import Compiler  # noqa: E402
from saturnadot_tools.editor import ResizeMap, Window  # noqa: E402
from saturnadot_tools.editor_settings import EditorSettings  # noqa: E402
from saturnadot_tools.manager import Manager, NewProject, ProjectList, Session  # noqa: E402
from saturnadot_tools.project import Project, ProjectError, new_project  # noqa: E402
from saturnadot_tools.project_settings import ProjectSettings  # noqa: E402
from saturnadot_tools.tiles import PaletteView  # noqa: E402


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

    @unittest.skipIf(os.name == "nt", "the player here is a shell script")
    def test_the_inspector_plays_a_sound(self):
        window, said = self.window, self.temporary / "said"
        program = self.temporary / "ffplay"
        program.write_text(f'#!/bin/sh\necho "$@" > "{said}.new"\nmv "{said}.new" "{said}"\nexec sleep 30\n')
        program.chmod(0o755)
        window.open("scenes/player.scene")
        window.edit(lambda: window.document.add_type("AudioPlayer"))
        self.assertFalse(window.fields["play"].isEnabled())     # no sound yet
        window.document.set_prop("sound", "assets/jump.wav")
        window.document.set_prop("volume", 51)
        window.document.set_prop("loop", True)
        window.inspector_fill()
        self.assertEqual(window.fields["play"].text(), "Play")
        with mock.patch("saturnadot_tools.sounds.shutil.which", return_value=str(program)):
            window.fields["play"].click()
            self.assertEqual(window.fields["play"].text(), "Stop")
            for _ in range(200):
                if said.exists():
                    break
                QTest.qWait(10)
            self.assertIn("-volume 20 -loop 0 ", said.read_text())
            self.assertTrue(said.read_text().strip().endswith("assets/jump.wav"))
            window.inspector_fill()         # the same node: it goes on
            self.assertEqual((window.player.playing(), window.fields["play"].text()), (True, "Stop"))
            window.fields["play"].click()
            self.assertEqual((window.player.playing(), window.fields["play"].text()), (False, "Play"))
            window.fields["play"].click()
            window.select(())               # another node: it stops
            self.assertFalse(window.player.playing())
            self.assertNotIn("play", window.fields)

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
        with mock.patch("saturnadot_tools.editor.QInputDialog.getText", return_value=("space cat", True)):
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

    def test_a_script_is_given_a_node_in_the_inspector(self):
        window, document = self.window, self.window.document
        (self.folder / "scripts/follow.c").write_text(
            '#include "project.h"\nSCRIPT(Follow) { EXPORT(Node *, target, NULL); EXPORT(bool, follow_x, true); };\n')
        document.selected = ()
        document.add_type("Camera2D")
        document.set_script("scripts/follow.c")
        window.refresh()
        camera = document.node()
        target = window.fields["export.target"]
        self.assertEqual(target.currentText(), "(none)")
        self.assertTrue(window.fields["export.follow_x"].isChecked())
        target.setCurrentIndex(target.findData("Player"))
        window.fields["export.follow_x"].setChecked(False)
        self.assertEqual(camera["exports"], {"target": "Player", "follow_x": False})
        window.inspector_fill()
        self.assertEqual(window.fields["export.target"].currentText(), "Player")
        window.select(self.find("Player"))
        window.edit(lambda: document.rename("Hero"))            # it follows the name
        self.assertEqual(camera["exports"]["target"], "Hero")
        window.edit(document.delete)
        self.assertEqual(camera["exports"], {"follow_x": False})
        window.select(self.find(camera["name"]))
        target = window.fields["export.target"]
        target.setCurrentIndex(1)
        self.assertEqual(document.node()["exports"]["target"], ".")
        target.setCurrentIndex(0)
        self.assertNotIn("target", document.node()["exports"])

    def test_a_camera_greys_the_limits_it_does_not_use(self):
        self.window.document.selected = ()
        self.window.document.add_type("Camera2D")
        self.window.refresh()
        fields = self.window.fields
        on = lambda: [fields[f"limit_{side}"].isEnabled() for side in ("left", "top", "right", "bottom")]
        self.assertEqual(on(), [True] * 4)
        fields["limit_to_map"].setChecked(True)
        self.assertEqual(on(), [False] * 4)
        self.assertEqual([fields[f"limit_{side}"].value() for side in ("left", "top", "right", "bottom")],
                         self.window.viewport.camera_limits(self.window.document.node()))
        self.assertNotIn("limit_right", self.window.document.node()["props"])       # shown, not written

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

    def test_a_block_of_the_tileset_is_chosen_and_stamped(self):
        cells = self.ground("paint")
        palette = self.window.fields["cells"]
        side = palette.size * palette.scale
        at = lambda column, row=0: QPointF((column + 0.5) * side, (row + 0.5) * side)
        mouse(palette, QEvent.MouseButtonPress, at(3))
        mouse(palette, QEvent.MouseMove, at(1, 5))                          # past the bottom: its last row
        mouse(palette, QEvent.MouseButtonRelease, at(1, 5))
        self.assertEqual(self.window.brush, [[1, 2, 3]])
        self.drag((8, 8), (8 + 16 * 4, 8))                                  # side by side, not over itself
        self.assertEqual(cells()[0][:7], [1, 2, 3, 1, 2, 3, -1])
        self.drag((8, 8), (8, 8), Qt.RightButton)
        self.assertEqual(cells()[0][:7], [-1, -1, -1, 1, 2, 3, -1])
        self.window.document.undo()
        self.window.document.undo()
        self.assertFalse(self.window.document.dirty)

    def test_tiles_are_added_to_the_brush_one_by_one(self):
        cells = self.ground("paint", 0)
        palette = self.window.fields["cells"]
        side = palette.size * palette.scale
        at = lambda column: QPointF((column + 0.5) * side, side / 2)
        click(palette, at(0))
        click(palette, at(2), keys=Qt.ControlModifier)
        self.assertEqual(self.window.brush, [[0, -1, 2]])
        self.window.document.paint({(1, 0): 5})
        click(self.window.viewport, self.at(8, 8))                          # the gap leaves the map as it is
        self.assertEqual(cells()[0][:4], [0, 5, 2, -1])
        click(palette, at(2), keys=Qt.ControlModifier)
        click(palette, at(0), keys=Qt.ControlModifier)                      # never none
        self.assertEqual(self.window.brush, [[0]])
        click(palette, at(3), keys=Qt.ShiftModifier)
        self.assertEqual(self.window.brush, [[0, 1, 2, 3]])

    def test_solid_is_set_for_all_those_chosen(self):
        self.ground("paint")
        self.window.brush = [[4, 5]]
        self.window.document.set_prop("solid_tiles", [0])
        self.window.inspector_fill()
        palette = self.window.fields["cells"]
        spot = QPointF(5.5 * palette.size * palette.scale, 4)
        click(palette, spot, Qt.RightButton)
        self.assertEqual((nodes.value(self.window.document.node(), "solid_tiles"), palette.solid), ([0, 4, 5],) * 2)
        click(palette, spot, Qt.RightButton)
        self.assertEqual((nodes.value(self.window.document.node(), "solid_tiles"), palette.solid), ([0],) * 2)

    def test_rectangle_and_fill_repeat_the_brush(self):
        cells = self.ground("rect")
        self.window.brush = [[1, 2], [3, 4]]
        self.drag((8 + 16 * 3, 8 + 16 * 3), (8 + 16, 8 + 16))
        self.assertEqual([row[1:5] for row in cells()[1:5]], [[1, 2, 1, -1], [3, 4, 3, -1], [1, 2, 1, -1], [-1] * 4])
        self.window.tools["fill"].setChecked(True)
        click(self.window.viewport, self.at(8, 8 + 16 * 12))
        self.assertEqual(cells()[12][:3], [1, 2, 1])

    def test_a_block_is_copied_from_the_map(self):
        cells = self.ground("pick")
        self.window.document.paint({(2, 1): 5, (3, 2): 6})
        self.drag((8, 8), (8 + 16 * 5, 8 + 16 * 4))                         # its empty sides are left out
        self.assertEqual((self.window.brush, self.window.tool()), ([[5, -1], [-1, 6]], "paint"))
        click(self.window.viewport, self.at(8 + 16 * 8, 8))
        self.assertEqual([row[8:10] for row in cells()[:2]], [[5, -1], [-1, 6]])

    def test_a_brush_of_another_tileset_is_dropped(self):
        self.ground("paint")
        self.window.brush = [[7, 500]]
        self.window.inspector_fill()
        self.assertEqual(self.window.brush, [[0]])

    def test_the_tileset_zooms(self):
        self.ground("paint")
        window = self.window
        palette, view = window.fields["cells"], window.inspector.findChild(PaletteView)
        self.assertEqual((palette.scale, view.label.text()), (2, "200%"))
        for _ in range(10):
            view.closer.click()
        self.assertEqual((palette.scale, view.label.text(), view.closer.isEnabled()), (8, "800%", False))
        self.assertEqual(palette.width(), palette.picture.width() * 8)
        click(palette, QPointF(3.5, 0.5) * palette.size * 8)                # the tile under the mouse, still
        self.assertEqual(window.brush, [[3]])
        window.inspector_fill()                                             # kept
        palette, view = window.fields["cells"], window.inspector.findChildren(PaletteView)[-1]
        self.assertEqual((palette.scale, view.label.text()), (8, "800%"))
        for _ in range(10):
            view.out.click()
        self.assertEqual((palette.scale, view.out.isEnabled()), (1, False))

    def test_the_wheel_zooms_the_tileset_where_the_mouse_is(self):
        self.ground("paint")
        palette = self.window.fields["cells"]
        view = PaletteView(palette)
        self.addCleanup(view.deleteLater)
        view.resize(120, 130)
        view.show()
        self.app.processEvents()

        def wheel(turned, keys=Qt.ControlModifier):
            QApplication.sendEvent(palette, QWheelEvent(
                spot, palette.mapToGlobal(spot), QPoint(), QPoint(0, turned), Qt.NoButton, keys, Qt.NoScrollPhase, False))
        palette.zoom(2, QPointF(0, 0))
        spot = QPointF(palette.size * 2.5 * 4, palette.size * 0.5 * 4)      # the third tile
        tile, seen = palette.tile_at(spot), palette.mapTo(view.area.viewport(), spot)
        wheel(120)
        self.assertEqual(palette.scale, 5)
        now = palette.mapFrom(view.area.viewport(), seen)
        self.assertEqual(palette.tile_at(now), tile)
        self.assertLess(abs(now.x() / 5 - spot.x() / 4), 1)
        wheel(0)
        wheel(120, Qt.NoModifier)                                           # it scrolls
        self.assertEqual(palette.scale, 5)

    def test_the_big_tile_editor(self):
        window, document = self.window, self.window.document
        window.select(self.find("Ground"))
        document.paint({(0, 0): 3})                                         # before it: not undone from there
        window.refresh()
        errors = []

        def use():      # the real dialog, as in test_resize
            dialog = self.app.activeModalWidget()
            try:
                view = dialog.view
                at = lambda c, r: QPointF((c + 0.5) * 16, (r + 0.5) * 16) * view.zoom + view.pan
                self.assertEqual(window.tool(), "paint")
                window.tools["paint"].trigger()                             # there is always one on
                self.assertEqual(window.tool(), "paint")
                side = dialog.palette_.size * dialog.palette_.scale
                mouse(dialog.palette_, QEvent.MouseButtonPress, QPointF(side * 1.5, side / 2))
                mouse(dialog.palette_, QEvent.MouseMove, QPointF(side * 2.5, side / 2))
                mouse(dialog.palette_, QEvent.MouseButtonRelease, QPointF(side * 2.5, side / 2))
                click(view, at(64, 0))                                      # one past the right side: it grows
                self.assertEqual(document.cells()[0][64:], [1, 2])
                self.assertIn("66 x 14", dialog.size_button.text())
                self.assertIn("66 x 14", window.fields["map_size"].text())
                dialog.grab()
                for _ in range(3):
                    dialog.step(0)
                self.assertEqual((len(document.cells()[0]), document.cells()[0][0]), (64, 3))
                dialog.step(1)
                self.assertEqual(document.cells()[0][64:], [1, 2])
                dialog.view.others = False
                dialog.grab()
                view.keyPressEvent(QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
                self.assertTrue(dialog.isVisible())
            except BaseException as e:
                errors.append(e)
            QApplication.sendEvent(view, QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
        QTimer.singleShot(0, lambda: QTimer.singleShot(50, use))
        window.fields["expand"].click()
        for _ in range(50):
            self.app.processEvents()
        if errors:
            raise errors[0]
        self.assertIsNone(window.tile_editor)
        self.assertIsNone(window.tool())
        self.assertEqual(document.cells()[0][64:], [1, 2])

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

    def test_a_map_is_filled_with_a_whole_picture(self):
        document = self.window.document
        document.selected = ()
        document.add_type("TileMap")
        self.window.refresh()
        with self.assertRaisesRegex(ProjectError, "tileset first"):
            self.window.map_from_picture()
        self.window.set_prop("tileset", "assets/tiles.png")
        picture = self.window.viewport.pixmap("assets/tiles.png")
        columns, rows = picture.width() // 16, picture.height() // 16
        self.window.map_from_picture()
        self.assertEqual([tile for row in document.cells() for tile in row], list(range(columns * rows)))
        self.assertEqual(len(document.cells()), rows)
        document.set_prop("cells", [[1]])
        with mock.patch("saturnadot_tools.editor.QMessageBox.question", return_value=QMessageBox.No):
            self.window.map_from_picture()
        self.assertEqual(document.cells(), [[1]])

    def test_bands_are_cut_moved_and_removed(self):
        document, view = self.window.document, self.window.viewport
        QImage(320, 160, QImage.Format_RGB32).save(str(self.folder / "assets/far.png"))
        document.selected = ()
        document.add_type("TileMap")
        self.window.refresh()
        self.assertNotIn("bands", self.window.fields)
        document.selected = ()
        document.add_type("Parallax2D")
        self.window.refresh()
        with mock.patch("saturnadot_tools.editor.QMessageBox.warning") as warning:
            self.window.fields["bands"].way.setCurrentText("horizontal")
            self.app.processEvents()
        self.assertIn("texture first", warning.call_args[0][2])
        self.assertEqual(self.window.fields["bands"].way.currentText(), "none")
        document.set_props({"texture": "assets/far.png", "scroll_x": 25})
        self.window.refresh()
        bands = lambda: nodes.value(document.node(), "bands")
        self.window.fields["bands"].way.setCurrentText("horizontal")
        self.app.processEvents()
        self.assertEqual(bands(), {"direction": "horizontal", "list": [[0, 25], [80, 25]]})
        self.assertFalse(self.window.fields["scroll_x"].isEnabled())
        self.assertFalse(self.window.fields["autoscroll_x"].isEnabled())
        self.assertTrue(self.window.fields["autoscroll_y"].isEnabled())
        self.window.fields["bands"].rows[1][1].setValue(60)
        self.window.fields["bands"].rows[0][2].setValue(-0.25)
        self.assertEqual(bands()["list"], [[0, 25, -0.25], [80, 60]])
        self.window.fields["bands"].rows[0][2].setValue(0)
        view.repaint()
        # Its line is dragged, undone as one, and stops at the picture's end.
        mouse(view, QEvent.MouseButtonPress, self.at(100, 80))
        mouse(view, QEvent.MouseMove, self.at(100, 90))
        mouse(view, QEvent.MouseMove, self.at(100, 112))
        self.assertEqual(bands()["list"], [[0, 25], [112, 60]])
        self.assertEqual(self.window.fields["bands"].rows[1][0].value(), 112)
        mouse(view, QEvent.MouseMove, self.at(100, 400))
        mouse(view, QEvent.MouseButtonRelease, self.at(100, 400))
        self.assertEqual(bands()["list"][1][0], 159)
        self.window.edit(document.undo)
        self.assertEqual(bands()["list"], [[0, 25], [80, 60]])
        self.assertIn("and it is 320", self.window.fields["bands"].maps.text())
        self.window.fields["bands"].add()
        self.assertEqual(bands()["list"], [[0, 25], [80, 60], [120, 60]])
        self.window.fields["bands"].way.setCurrentText("vertical")
        self.app.processEvents()
        self.assertEqual(bands(), {"direction": "vertical", "list": [[0, 25], [106, 60], [213, 60]]})
        view.repaint()
        mouse(view, QEvent.MouseButtonPress, self.at(106, 50))
        mouse(view, QEvent.MouseMove, self.at(96, 50))
        mouse(view, QEvent.MouseButtonRelease, self.at(96, 50))
        self.assertEqual(bands()["list"][1], [96, 60])
        self.window.fields["bands"].remove(0)
        self.assertEqual(bands()["list"], [[0, 60], [213, 60]])
        self.window.fields["bands"].remove(1)
        self.assertEqual(bands(), {})
        self.assertTrue(self.window.fields["scroll_x"].isEnabled())
        # With nodes under it, scroll_x is still theirs.
        document.set_prop("bands", {"direction": "horizontal", "list": [[0, 25], [80, 25]]})
        document.node()["children"] = [{"name": "Ship", "type": "Sprite2D"}]
        self.window.refresh()
        self.assertTrue(self.window.fields["scroll_x"].isEnabled())

    def test_a_scene_dropped_goes_under_the_parallax_chosen(self):
        document = self.window.document
        document.selected = ()
        self.window.edit(lambda: document.add_type("Parallax2D"))
        chosen = document.selected
        self.window.fields["autoscroll_x"].setValue(0.25)
        self.assertEqual(document.node()["props"], {"autoscroll_x": 0.25})
        self.assertEqual(document.place_for("scenes/coin.scene"), chosen)

    def test_a_node_moves_to_another_parent(self):
        document = self.window.document
        document.scene = {"root": {"name": "Level", "type": "Node2D", "children": [
            {"name": "A", "type": "Timer"},
            {"name": "Far", "type": "Parallax2D", "props": {"x": 10, "y": 4}, "children": [
                {"name": "B", "type": "Sprite2D"}, {"name": "In", "type": "Node2D"}]},
            {"name": "B", "type": "Node2D", "props": {"x": 30}, "children": [{"name": "C", "type": "Area2D"}]}]},
            "connections": [{"from": "B/C", "signal": "area_entered", "to": "A", "method": "f"},
                            {"from": "Far/B", "signal": "area_entered", "to": "Far", "method": "f"}]}
        before = json.dumps(document.scene)
        names = lambda where: [c["name"] for c in document.node(where).get("children", [])]
        # Into Far, where there is a B: it is B2, at the same place on the scene, and its child's signal follows.
        self.assertTrue(document.put((2,), (1,), 1))
        self.assertEqual((names((1,)), document.selected), (["B", "B2", "In"], (1, 1)))
        self.assertEqual(document.node()["props"], {"x": 20, "y": -4})
        self.assertEqual([c["from"] for c in document.scene["connections"]], ["Far/B2/C", "Far/B"])
        document.undo()
        self.assertEqual(json.dumps(document.scene), before)
        # Past what is taken out: Far/In is one place earlier once A goes.
        document.put((0,), (1, 1), 0)
        self.assertEqual((names(()), names((0, 1)), document.selected), (["Far", "B"], ["A"], (0, 1, 0)))
        self.assertEqual(document.scene["connections"][0]["to"], "Far/In/A")
        document.undo()
        # Among its own siblings, down and up; beside itself nothing changes.
        document.put((0,), (), 3)
        self.assertEqual((names(()), document.selected), (["Far", "B", "A"], (2,)))
        document.put((2,), (), 1)
        self.assertEqual((names(()), document.selected), (["Far", "A", "B"], (1,)))
        self.assertFalse(document.put((1,), (), 1))
        self.assertFalse(document.put((1,), (), 2))
        for source, parent in (((0,), (0, 1)), ((0,), (0,)), ((), (0,))):
            with self.assertRaisesRegex(ProjectError, "inside itself"):
                document.put(source, parent, 0)

    def test_where_a_drop_in_the_tree_goes(self):
        document, tree = self.window.document, self.window.tree
        document.scene = {"root": {"name": "Level", "type": "Node2D", "children": [
            {"name": "A", "type": "Node2D"},
            {"name": "Far", "type": "Parallax2D", "children": [{"name": "B", "type": "Node2D"}]}]}, "connections": []}
        document.selected = (0,)
        self.window.refresh()
        root, View = tree.topLevelItem(0), QAbstractItemView
        a, far = root.child(0), root.child(1)
        for item, where, wanted in ((far, View.OnItem, ((1,), 1)), (far, View.AboveItem, ((), 1)),
                                    (far, View.BelowItem, ((1,), 0)), (far.child(0), View.BelowItem, ((1,), 1)),
                                    (None, View.OnViewport, ((), 2)), (root, View.AboveItem, None),
                                    (a, View.OnItem, None), (a, View.BelowItem, ((), 1))):
            self.assertEqual(tree.place(item, where), wanted, (item and item.text(0), where))
        tree.setCurrentItem(far)
        self.assertIsNone(tree.place(far.child(0), View.OnItem))
        tree.setCurrentItem(root)
        self.assertIsNone(tree.place(a, View.OnItem))

    def test_a_node_is_dragged_in_the_tree(self):
        window, document, tree = self.window, self.window.document, self.window.tree
        # With no screen Qt has no drag of its own, whose source this mode asks for: its events are sent here.
        tree.setDragDropMode(QAbstractItemView.DragDrop)
        document.scene = {"root": {"name": "Level", "type": "Node2D", "children": [
            {"name": name, "type": "Node2D"} for name in "ABCD"]}, "connections": []}
        document.selected = ()
        window.refresh()

        def item(name):
            return tree.findItems(name, Qt.MatchExactly | Qt.MatchRecursive)[0]

        def drag(name, over, part):
            """part: 0 the item's top edge, 0.5 its middle, 1 its bottom edge. True if it can be dropped there."""
            window.select(tuple(item(name).data(0, Qt.UserRole)))
            box = tree.visualItemRect(item(over))
            spot = QPoint(box.center().x(), round(box.top() + part * (box.height() - 1)))
            data = tree.model().mimeData([tree.indexFromItem(item(name))])
            here = spot, Qt.CopyAction | Qt.MoveAction, data, Qt.LeftButton, Qt.NoModifier
            view = tree.viewport()
            QApplication.sendEvent(view, QDragEnterEvent(*here))
            over_it = QDragMoveEvent(*here)
            QApplication.sendEvent(view, over_it)
            if over_it.isAccepted():
                drop = QDropEvent(QPointF(spot), *here[1:])
                QApplication.sendEvent(view, drop)
                self.assertEqual(drop.dropAction(), Qt.IgnoreAction)        # Qt takes no row away by itself
            else:
                QApplication.sendEvent(view, QDragLeaveEvent())
            self.app.processEvents()
            return over_it.isAccepted()

        def shape(node=None):
            node = node or document.scene["root"]
            inside = "".join(shape(c) for c in node.get("children", []))
            return node["name"] + (f"({inside})" if inside else "")
        self.assertTrue(drag("C", "A", 0.5))
        self.assertEqual(shape(), "Level(A(C)BD)")
        self.assertEqual((tree.currentItem().text(0), tree.currentItem().parent().text(0)), ("C", "A"))
        self.assertTrue(drag("D", "B", 0))
        self.assertEqual(shape(), "Level(A(C)DB)")
        self.assertTrue(drag("B", "A", 1))
        self.assertEqual(shape(), "Level(A(BC)D)")
        self.assertTrue(drag("B", "D", 1))
        self.assertEqual(shape(), "Level(A(C)DB)")
        self.assertFalse(drag("A", "C", 0.5))
        self.assertEqual(shape(), "Level(A(C)DB)")
        self.assertTrue(drag("C", "Level", 0.5))
        self.assertEqual(shape(), "Level(ADBC)")
        window.edit(document.undo)
        self.assertEqual(shape(), "Level(A(C)DB)")

    def test_a_parallax_shows_its_picture(self):
        document, view = self.window.document, self.window.viewport
        document.selected = ()
        self.window.edit(lambda: document.add_type("Parallax2D"))
        where = document.selected
        view.repaint()
        box = lambda: next(b for w, b in view.boxes if w == where)
        self.assertEqual(box().width(), 8)
        with mock.patch("saturnadot_tools.editor.QFileDialog.getOpenFileName",
                        return_value=(str(self.folder.resolve() / "assets/tiles.png"), "")):
            self.window.file_choose("texture", "image")
        self.app.processEvents()
        view.repaint()
        self.assertEqual(document.node()["props"], {"texture": "assets/tiles.png"})
        self.assertEqual(box().width(), view.pixmap("assets/tiles.png").width())
        self.window.set_and_show("texture", "")
        self.app.processEvents()
        self.assertEqual(document.node()["props"], {})

    def test_a_picture_is_made_to_fit(self):
        document = self.window.document
        # Two halves that repeat at 16 and at 32 dots: at 128, each can go on with no join to see.
        picture = Image.new("RGB", (96, 40))
        for x in range(96):
            picture.paste((x % 16 * 8, 0, 0), (x, 0, x + 1, 20))
            picture.paste((0, x % 32 * 8, 0), (x, 20, x + 1, 40))
        picture.save(self.folder / "assets/far.png")
        before = (self.folder / "assets/far.png").read_bytes()
        document.selected = ()
        document.add_type("Parallax2D")
        document.set_props({"texture": "assets/far.png",
                            "bands": {"direction": "horizontal", "list": [[0, 10], [20, 50]]}})
        self.window.refresh()
        panel = lambda: self.window.fields["bands"]
        self.assertFalse(panel().fit_button.isHidden())
        panel().fit_button.click()
        self.app.processEvents()
        self.assertEqual(nodes.value(document.node(), "texture"), "assets/far_128.png")
        self.assertIn("one of the scene's 4 maps in all", panel().maps.text())
        self.assertTrue(panel().fit_button.isHidden())
        self.assertIn("assets/far_128.png", self.window.project.asset_paths())
        self.assertEqual((self.folder / "assets/far.png").read_bytes(), before)
        made = Image.open(self.folder / "assets/far_128.png").convert("RGB")
        self.assertEqual(made.size, (128, 40))
        for x in range(128):
            self.assertEqual((made.getpixel((x, 5)), made.getpixel((x, 30))), ((x % 16 * 8, 0, 0), (0, x % 32 * 8, 0)))
        # Undone, and pressed again: the copy there is used, not made again.
        self.window.edit(document.undo)
        stamp = (self.folder / "assets/far_128.png").stat().st_mtime_ns
        panel().fit_button.click()
        self.app.processEvents()
        self.assertEqual(nodes.value(document.node(), "texture"), "assets/far_128.png")
        self.assertEqual((self.folder / "assets/far_128.png").stat().st_mtime_ns, stamp)
        # One of another size is somebody else's.
        self.window.edit(document.undo)
        Image.new("RGB", (8, 8)).save(self.folder / "assets/far_128.png")
        with mock.patch("saturnadot_tools.editor.QMessageBox.warning") as warning:
            panel().fit_button.click()
            self.app.processEvents()
        self.assertIn("rename it first", warning.call_args[0][2])
        self.assertEqual(Image.open(self.folder / "assets/far_128.png").size, (8, 8))
        # No width helps a picture that is too tall.
        Image.new("RGB", (96, 300)).save(self.folder / "assets/far.png")
        self.window.refresh()
        self.assertTrue(panel().fit_button.isHidden())

    def test_pictures_fit_wider_and_narrower(self):
        for width, wanted in ((40, 64), (112, 128), (176, 256), (384, 512), (544, 512), (1200, 512)):
            picture = Image.new("RGBA", (width, 9), (0, 0, 0, 0))
            picture.paste((200, 0, 0, 255), (3, 2, 20, 9))
            made = fit.fitted(picture, [0, 4])
            self.assertEqual(made.size, (wanted, 9))
            self.assertLessEqual({c for _, c in made.getcolors()}, {c for _, c in picture.getcolors()})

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

    def test_a_node_is_saved_as_a_scene(self):
        """The game is the same after it, for each node that can be: only the files change."""
        window = self.window
        project = window.project

        def game():
            root, connections = project.expand("scenes/level.scene")

            def plain(node):
                return {**{k: v for k, v in node.items() if v not in ({}, [])},
                        "children": [plain(c) for c in node.get("children", [])]}
            return plain(root), sorted(json.dumps(c, sort_keys=True) for c in connections)

        before, tried = game(), 0
        for number, child in enumerate(list(window.document.scene["root"]["children"])):
            window.select((number,))
            if "instance" in child:
                with self.assertRaisesRegex(ProjectError, "is a scene already"):
                    window.document.save_branch("again")
                continue
            tried += 1
            with mock.patch("saturnadot_tools.editor.QInputDialog.getText", return_value=(f"Part {number}", True)):
                window.branch_save()
            self.assertEqual(window.document.node()["instance"], f"scenes/part_{number}.scene")
            self.assertEqual(window.scenes.currentItem().text(), f"scenes/part_{number}.scene")
            window.save()
            self.assertEqual(game(), before, child["name"])
        self.assertGreater(tried, 2)
        Compiler(Project(self.folder), self.temporary / "out").compile()
        window.edit(window.document.undo)               # the last one is whole again, and still chosen
        self.assertNotIn("instance", window.document.node())
        with self.assertRaisesRegex(ProjectError, "exists already"):
            window.document.save_branch("coin")
        window.document.selected = ()
        with self.assertRaisesRegex(ProjectError, "this scene already"):
            window.document.save_branch("all")

    @unittest.skipIf(os.name == "nt", "the text editor here is a shell script")
    def test_scripts_open_in_the_text_editor_chosen(self):
        window, said = self.window, self.temporary / "said"
        program = self.temporary / "my editor"
        program.write_text(f'#!/bin/sh\nprintf "%s|" "$@" > "{said}.new"\nmv "{said}.new" "{said}"\n')
        program.chmod(0o755)
        script = str(window.project.folder / "scripts/player.c")

        def opened():
            for _ in range(300):
                if said.exists():
                    text = said.read_text()
                    said.unlink()
                    return text
                QTest.qWait(10)

        with mock.patch.dict(os.environ, {"SATURNADOT_CONFIG": str(self.temporary / "config")}), \
                mock.patch("saturnadot_tools.editor_settings.QDesktopServices.openUrl") as desktop:
            window.file_open("scripts/player.c")        # none chosen
            self.assertEqual(desktop.call_args[0][0].toLocalFile(), script)
            dialog = EditorSettings(window)
            self.addCleanup(dialog.deleteLater)
            save = dialog.buttons.button(QDialogButtonBox.Save)
            self.assertEqual((dialog.chosen(), save.isEnabled()), ("", True))
            for text in ("no-such-editor", "'open"):
                dialog.text_editor.setCurrentText(text)
                self.assertFalse(save.isEnabled(), text)
            for text, options in ((str(program), ""), (f"'{program}' -r --line", "-r|--line|")):
                dialog.text_editor.setCurrentText(text)
                self.assertTrue(save.isEnabled(), text)
                with mock.patch("saturnadot_tools.editor.EditorSettings", return_value=dialog), \
                        mock.patch.object(dialog, "exec", return_value=QDialog.Accepted), \
                        mock.patch.object(dialog, "deleteLater"):
                    window.editor_settings_open()
                window.open("scenes/player.scene")
                next(b for b in window.inspector.findChildren(QPushButton) if b.text() == "Open script").click()
                self.assertEqual(opened(), f"{options}{script}|")
            self.assertEqual(desktop.call_count, 1)
            self.assertEqual(EditorSettings(window).chosen(), text)     # from the disk
            program.unlink()
            with self.assertRaisesRegex(ProjectError, "Choose another text editor"):
                editor_settings.script_open(script)

    def test_project_settings(self):
        window, project = self.window, self.window.project
        project.settings["bios"] = "kept.bin"
        dialog = ProjectSettings(project, window)
        self.addCleanup(dialog.deleteLater)
        save = dialog.buttons.button(QDialogButtonBox.Save)
        self.assertEqual((dialog.changed(), save.isEnabled()), ({}, True))
        dialog.title.setText(" ")
        self.assertFalse(save.isEnabled())
        dialog.title.setText("Moon 2")
        dialog.scene.setCurrentText("scenes/level.scene")
        with mock.patch("saturnadot_tools.project_settings.QColorDialog.getColor", return_value=QColor(255, 0, 80)):
            dialog.color.click()
        names = [name for name, _ in dialog.actions()]
        jump = names.index("jump")
        for name, right in (("2x", False), ("LEFT", False), ("hop", True)):
            dialog.table.item(jump, 0).setText(name)
            self.assertEqual(save.isEnabled(), right, name)
        dialog.action_new()
        self.assertIn("Tick a button for action1", dialog.note.text())
        dialog.table.item(len(names), 1 + nodes.BUTTONS.index("Z")).setCheckState(Qt.Checked)
        self.assertTrue(save.isEnabled())
        with mock.patch("saturnadot_tools.editor.ProjectSettings", return_value=dialog), \
                mock.patch.object(dialog, "exec", return_value=QDialog.Accepted):
            window.settings_open()
        settings = Project(self.folder).settings                            # from the disk
        self.assertEqual(settings, project.settings)
        self.assertEqual([settings[k] for k in ("name", "title", "main_scene", "background", "bios")],
                         ["moonrun", "Moon 2", "scenes/level.scene", [31, 0, 10], "kept.bin"])
        self.assertEqual(settings["input"], {"left": ["LEFT"], "right": ["RIGHT"], "hop": ["A", "B", "C"],
                                             "start": ["START"], "action1": ["Z"]})
        self.assertIn("Moon 2", window.windowTitle())
        self.assertRegex(window.log.toPlainText(), r"no action jump now, but scripts/\w+\.c uses ACTION_JUMP")
        Compiler(Project(self.folder), self.temporary / "out").compile()
        dialog = ProjectSettings(project, window)
        dialog.table.setCurrentCell(len(names), 0)
        dialog.action_remove()
        self.assertEqual(list(dialog.changed()["input"]), ["left", "right", "hop", "start"])
        with mock.patch.object(project, "save_settings", side_effect=OSError("full")), self.assertRaises(OSError):
            window.settings_apply(dialog.changed())
        self.assertEqual(project.settings, settings)

    def test_the_view_draws_a_bar_and_puts_the_layers_in_order(self):
        window = self.window
        red, blue = [31, 0, 0], [0, 0, 31]
        window.document.scene = {"root": {"name": "One", "type": "Node2D", "children": [
            {"name": "Hud", "type": "CanvasLayer", "children": [{"name": "Bar", "type": "ProgressBar", "props": {
                "width": 100, "height": 40, "border": 0, "value": 50, "color": red, "background": blue}}]},
            {"name": "Over", "type": "ColorRect", "props": {"width": 200, "height": 200, "z_index": 900}}]}, "connections": []}
        window.document.selected = (0, 0)
        window.refresh()
        self.assertEqual(window.fields["fill_mode"].currentText(), "right")
        shot = window.viewport.grab().toImage()
        dot = lambda x, y: shot.pixelColor(self.at(x, y)).getRgb()[:3]
        self.assertEqual((dot(20, 20), dot(80, 20), dot(80, 60)), ((255, 0, 0), (0, 0, 255), (255, 255, 255)))

    def test_the_menus_have_everything_and_the_tile_tools_come_with_a_map(self):
        window = self.window
        menus = {a.text().replace("&", ""): a.menu() for a in window.menuBar().actions()}
        self.assertEqual(list(menus), ["Scene", "Edit", "Project", "Import", "Build", "View"])
        keys = [a.shortcut().toString() for m in menus.values() for a in m.actions() if not a.shortcut().isEmpty()]
        self.assertEqual(sorted(keys), sorted(["Ctrl+S", "Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+C", "Ctrl+V", "Ctrl+D", "F2", "Del",
                                               "Ctrl+Up", "Ctrl+Down", "F5", "F7"]))
        window.import_menu.aboutToShow.emit()
        self.assertEqual([a.text() for a in window.import_menu.actions() if a.text()],
                         ["Pictures and sounds...", "Sounds and music...", "Convert the sound chosen..."])
        window.project_menu_fill()
        self.assertIn("Project settings...", [a.text() for a in window.project_menu.actions()])
        self.assertEqual({a.text() for a in menus["View"].actions()}, {"Files", "Scene tree", "Node", "Output", "Sprite frames"})
        window.instance_menu_fill()
        self.assertEqual([a.text() for a in window.instance_menu.actions()],
                         [p for p in window.project.scene_paths() if p != window.document.path])
        # Their buttons come and go, and the view stays where it is; their keys work without them.
        window.select(())
        top = window.viewport.mapTo(window, QPoint(0, 0))
        self.assertFalse(window.tile_bar.isVisible())
        window.activateWindow()
        QTest.keyClick(window, Qt.Key_T)
        self.app.processEvents()
        self.assertEqual(window.tool(), "paint")
        self.assertTrue(window.tile_bar.isVisible())
        window.tool_off()
        self.assertFalse(window.tile_bar.isVisible())
        window.select(next((i,) for i, c in enumerate(window.document.scene["root"]["children"]) if c.get("type") == "TileMap"))
        self.assertTrue(window.tile_bar.isVisible())
        self.assertEqual(window.viewport.mapTo(window, QPoint(0, 0)), top)
        window.select(())
        self.assertFalse(window.tile_bar.isVisible())
        # Run is in sight, at the right end of the menus.
        self.assertTrue(window.run_bar.isVisible())
        self.assertGreater(window.run_bar.mapTo(window, QPoint(0, 0)).x(), window.width() // 2)
        self.assertLessEqual(window.run_bar.geometry().bottom(), window.menuBar().height())

    def test_every_node_and_button_has_its_icon(self):
        self.assertEqual(set(icons.NODES), set(nodes.TYPES))
        seen = set()
        for name in (*icons.NODES, *icons.OTHERS):
            picture = icons.icon(name).pixmap(16, 16).toImage()
            dots = tuple(picture.pixel(x, y) for x in range(picture.width()) for y in range(picture.height()))
            self.assertGreater(sum(dot >> 24 > 100 for dot in dots), 10, name)
            seen.add(dots)
        self.assertEqual(len(seen), len(icons.NODES) + len(icons.OTHERS))      # each its own
        self.assertFalse(self.window.tree.topLevelItem(0).icon(0).isNull())
        self.window.add_menu_fill()
        for menu in (self.window.add_menu, *(a.menu() for a in self.window.menuBar().actions()[:2])):
            self.assertFalse([a.text() for a in menu.actions() if not a.isSeparator() and a.icon().isNull()])

    def test_the_view_turns_and_scales_a_sprite(self):
        window = self.window
        picture = Image.new("RGB", (16, 8), (255, 0, 0))
        picture.paste((0, 0, 255), (8, 0, 16, 8))
        picture.save(self.folder / "assets/flag.png")
        window.document.scene = {"root": {"name": "One", "type": "Node2D", "children": [
            {"name": "Flag", "type": "Sprite2D", "props": {
                "x": 60, "y": 60, "texture": "assets/flag.png", "frame_w": 16, "frame_h": 8, "rotation": 90, "scale": 2}}]},
            "connections": []}
        window.document.selected = (0,)
        window.refresh()
        shot = window.viewport.grab().toImage()
        dot = lambda x, y: shot.pixelColor(self.at(x, y)).getRgb()[:3]
        self.assertEqual((dot(60, 48), dot(60, 72)), ((255, 0, 0), (0, 0, 255)))
        box = next(b for w, b in window.viewport.boxes if w == (0,))
        self.assertEqual([round(v) for v in box.getRect()], [52, 44, 16, 32])
        window.fields["rotation"].setValue(0)
        window.fields["scale"].setValue(1)
        self.app.processEvents()
        window.viewport.repaint()
        box = next(b for w, b in window.viewport.boxes if w == (0,))
        self.assertEqual([round(v) for v in box.getRect()], [52, 56, 16, 8])

    def test_a_node_is_copied_to_another_scene(self):
        window = self.window
        with mock.patch.object(QMessageBox, "warning") as warning:
            window.guard(window.paste)
        self.assertIn("Nothing is copied", warning.call_args[0][2])
        window.document.scene = {"root": {"name": "One", "type": "Node2D", "children": [
            {"name": "Box", "type": "Node2D", "props": {"x": 100, "y": 20}, "children": [
                {"name": "Eye", "type": "Sprite2D", "props": {"x": 5, "texture": "assets/tiles.png"},
                 "exports": {"up": "Box", "lid": "Box/Eye/Lid", "far": "Hero", "gone": "Boxer", "speed": 2},
                 "children": [{"name": "Lid", "type": "Node2D"}]}]},
            {"name": "Hero", "type": "Node2D"}, {"name": "Boxer", "type": "Node2D"}]},
            "connections": [{"from": "Box/Eye/Lid", "signal": "a", "to": "Box/Eye", "method": "m"},
                            {"from": "Box/Eye", "signal": "b", "to": "Hero", "method": "n"},
                            {"from": "Boxer", "signal": "c", "to": "Hero", "method": "o"}]}
        window.project.save_scene("scenes/two.scene", {"root": {"name": "Two", "type": "Node2D", "children": [
            {"name": "Eye", "type": "Node2D", "props": {"x": 40, "y": 1}}, {"name": "Hero", "type": "Node2D"}]},
            "connections": []})
        window.document.selected = (0, 0)
        window.refresh()
        window.copy_start()
        window.document.saved = json.dumps(window.document.scene)
        window.file_renamed("assets/tiles.png", "assets/other.png")         # while it waits to be pasted
        window.open("scenes/two.scene")
        document = window.document
        before = json.dumps(document.scene)
        window.paste()                                                      # the root is chosen: in it
        self.assertEqual((document.selected, document.node()["name"]), ((2,), "Eye2"))
        self.assertEqual(document.position((2,)), (105, 20))
        self.assertEqual(document.node()["props"]["texture"], "assets/other.png")
        self.assertEqual(document.node()["exports"], {"lid": "Eye2/Lid", "far": "Hero", "speed": 2})
        self.assertEqual(document.scene["connections"], [{"from": "Eye2/Lid", "signal": "a", "to": "Eye2", "method": "m"}])
        log = window.log.toPlainText()
        for said in ("up was Box,", "gone was Boxer,", "the signal b"):
            self.assertIn(said, log)
        self.assertNotIn("the signal c", log)
        window.paste()                                                      # beside it, and not in it
        self.assertEqual((document.selected, document.node()["name"]), ((3,), "Eye3"))
        window.select((0,))
        window.paste(True)
        self.assertEqual((document.selected, document.name_path(document.selected)), ((0, 0), "Eye/Eye"))
        self.assertEqual((document.position((0, 0)), document.node()["props"]["x"]), ((105, 20), 65))
        for _ in range(3):
            window.edit(document.undo)
        self.assertEqual(json.dumps(document.scene), before)

    def test_a_whole_scene_is_pasted_and_the_game_builds(self):
        window = self.window
        window.document.selected = ()
        window.copy_start()
        window.project.save_scene("scenes/two.scene", {"root": {"name": "Two", "type": "Node2D"}, "connections": []})
        window.open("scenes/two.scene")
        window.paste()
        window.save()
        (old, wired), (new, wired2) = (window.project.expand(f"scenes/{n}.scene") for n in ("level", "two"))
        count = lambda node: 1 + sum(map(count, node.get("children", [])))
        self.assertEqual((count(new), len(wired2)), (count(old) + 1, len(wired)))
        Compiler(Project(self.folder), self.temporary / "out").compile()

    def test_a_paste_cannot_put_a_scene_inside_itself(self):
        window = self.window
        window.select(self.find("Coins") + (0,))
        window.copy_start()
        window.open(window.document.node()["instance"])
        before = json.dumps(window.document.scene)
        with self.assertRaisesRegex(ProjectError, "inside itself"):
            window.paste()
        self.assertEqual((json.dumps(window.document.scene), window.document.undos), (before, []))

    def test_what_a_script_is_given_survives_a_new_scene(self):
        window, document = self.window, self.window.document
        document.scene = {"root": {"name": "Main", "type": "Node2D", "children": [
            {"name": "Hero", "type": "Node2D", "props": {"x": 5}},
            {"name": "Eye", "type": "Node2D", "props": {"x": 7, "y": 9, "z_index": 3},
             "exports": {"far": "Hero", "near": "Eye/Lid", "me": "Eye", "speed": 2},
             "children": [{"name": "Lid", "type": "Node2D", "exports": {"up": "Eye"}}]},
            {"name": "Watcher", "type": "Node2D", "exports": {"what": "Eye/Lid"}}]},
            "connections": [{"from": "Eye/Lid", "signal": "a", "to": "Eye", "method": "m"},
                            {"from": "Eye/Lid", "signal": "a", "to": "Hero", "method": "m"}]}
        window.project.save_scene("scenes/whole.scene", document.scene)
        document.selected = (1,)
        document.save_branch("eye")
        self.assertEqual(document.node(), {"name": "Eye", "instance": "scenes/eye.scene", "props": {"x": 7, "y": 9},
                                           "exports": {"far": "Hero"}})
        made = window.project.load_scene("scenes/eye.scene")
        self.assertEqual(made["root"]["props"], {"z_index": 3})
        self.assertEqual(made["root"]["exports"], {"near": "Lid", "me": ".", "speed": 2})
        self.assertEqual(made["root"]["children"][0]["exports"], {"up": "."})
        self.assertEqual(made["connections"], [{"from": "Lid", "signal": "a", "to": ".", "method": "m"}])
        self.assertEqual([c["to"] for c in document.scene["connections"]], ["Hero"])
        window.project.save_scene("scenes/parts.scene", document.scene)
        whole, parts = (window.project.expand(f"scenes/{n}.scene") for n in ("whole", "parts"))
        self.assertEqual(whole[0], parts[0])
        self.assertCountEqual(whole[1], parts[1])
        # a node inside that was given one outside: said, and nothing changes
        document.undo()
        document.scene["root"]["children"][1]["children"][0]["exports"]["up"] = "Hero"
        document.selected = (1,)
        text = json.dumps(document.scene)
        with self.assertRaisesRegex(ProjectError, "Eye/Lid's up is Hero"):
            document.save_branch("eye2")
        self.assertEqual(json.dumps(document.scene), text)
        self.assertFalse((self.folder / "scenes/eye2.scene").exists())
        for path in ("whole", "parts", "eye"):
            (self.folder / f"scenes/{path}.scene").unlink()

    def test_a_drop_on_the_view(self):
        self.window.scenes.setCurrentRow(self.window.project.scene_paths().index("scenes/coin.scene"))
        data = self.window.scenes.mimeData(self.window.scenes.selectedItems())
        drop = QDropEvent(QPointF(self.at(50, 60)), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        with mock.patch.object(QDropEvent, "source", lambda _: self.window.scenes, create=True):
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
        with mock.patch("saturnadot_tools.editor.QInputDialog.getText", return_value=(name, True)):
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
        self.assertIn("assets/Ground-1.png", window.assets.paths())
        project = Project(self.folder)
        self.assertEqual(project.settings["main_scene"], "scenes/start.scene")
        self.assertIn("&scene_flash", (self.folder / "scripts/coin.c").read_text())
        old = ("coin.scene", "level.scene", "player.c", "tiles.png", "player.png", "jump.wav")
        for path in project.scene_paths():
            text = (self.folder / path).read_text()
            self.assertFalse([name for name in old if f"/{name}" in text], path)
        build(project, "host", lambda _: None)

    def test_a_scripts_scene_is_chosen_in_a_list(self):
        script = self.folder / "scripts/player.c"
        script.write_text(re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(ScenePath, next, "scenes/title.scene");', script.read_text()))
        window = self.window
        window.project.reload_scripts()
        window.open("scenes/player.scene")
        window.select(())
        field = window.fields["export.next"]
        self.assertEqual([field.itemText(i) for i in range(field.count())], window.project.scene_paths())
        self.assertEqual(field.currentText(), "scenes/title.scene")
        field.setCurrentText("scenes/coin.scene")
        self.assertEqual(window.document.node()["exports"]["next"], "scenes/coin.scene")
        window.select(())
        self.assertEqual(window.fields["export.next"].currentText(), "scenes/coin.scene")
        window.edit(window.document.undo)
        self.assertNotIn("next", window.document.node().get("exports", {}))

    def test_a_scripts_basic_types_are_in_the_inspector(self):
        script = self.folder / "scripts/player.c"
        script.write_text(re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(int, n, 3); EXPORT(float, f, 0.0005f); EXPORT(bool, b, true); '
                                 r'EXPORT(String, s, "HELLO");', script.read_text()))
        window = self.window
        window.project.reload_scripts()
        window.open("scenes/player.scene")
        n, f, b, s = (window.fields[f"export.{name}"] for name in "nfbs")
        self.assertEqual((n.value(), f.value(), b.isChecked(), s.text()), (3, .0005, True, "HELLO"))
        self.assertEqual(f.text(), f"0{f.locale().decimalPoint()}0005")
        n.setValue(5)
        f.setValue(-20)
        self.assertEqual(f.text(), "-20")
        b.setChecked(False)
        s.setText("Sprite")                     # as one of its nodes
        s.textEdited.emit("Sprite")
        given = {"n": 5, "f": -20, "b": False, "s": {"text": "Sprite"}}
        self.assertEqual(window.document.node()["exports"], given)
        window.select((0,))
        window.edit(lambda: window.document.rename("Body"))
        window.select(())
        self.assertEqual(window.document.node()["exports"], given)     # it isn't the node
        self.assertEqual(window.fields["export.s"].text(), "Sprite")
        window.save()
        build(window.project, "host", lambda _: None)
        window.fields["export.s"].textEdited.emit("")                  # no text is a text too
        self.assertEqual(window.document.node()["exports"]["s"], {"text": ""})
        script.write_text(script.read_text().replace("EXPORT(String, s, \"HELLO\")", "EXPORT(int, s, 4)"))
        window.edit(lambda: None)
        self.assertEqual(window.fields["export.s"].value(), 4)

    def test_a_scripts_arrays_are_in_the_inspector(self):
        script = self.folder / "scripts/player.c"
        script.write_text(re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(int, n[2], {3}); EXPORT(Node *, to[2], {NULL});',
                                 script.read_text()))
        window = self.window
        window.project.reload_scripts()
        window.open("scenes/player.scene")
        self.assertEqual([window.fields[f"export.n[{i}]"].value() for i in range(2)], [3, 0])
        window.fields["export.n[1]"].setValue(8)
        to = window.fields["export.to[1]"]
        to.setCurrentIndex(to.findData("Sprite"))
        self.assertEqual(window.document.node()["exports"], {"n[1]": 8, "to[1]": "Sprite"})
        window.select((window.document.node_paths().index("Sprite") - 1,))
        window.edit(lambda: window.document.rename("Body"))
        window.select(())
        self.assertEqual(window.document.node()["exports"], {"n[1]": 8, "to[1]": "Body"})
        window.save()
        build(window.project, "host", lambda _: None)

    def test_an_instances_scene_is_opened_from_it(self):
        window = self.window
        children = window.document.scene["root"]["children"]
        number = next(i for i, c in enumerate(children) if "instance" in c)
        scene = children[number]["instance"]
        plain = next(i for i, c in enumerate(children) if "instance" not in c)

        def button(i):
            item = window.tree.topLevelItem(0).child(i)
            window.tree.scrollToItem(item)
            return item, window.tree.visualRect(window.tree.indexFromItem(item, 1)).center()

        def by_tree():
            click(window.tree.viewport(), button(number)[1])

        def by_inspector():
            window.select((number,))
            window.fields["open_scene"].click()

        def by_menu():
            shown = []

            class Menu(QMenu):
                def exec(self, *_):
                    shown.extend(self.actions())
            with mock.patch("saturnadot_tools.editor.QMenu", Menu):
                window.tree_menu(button(number)[1])
            next(action for action in shown if action.text() == "Open scene").trigger()
        for way in (by_tree, by_inspector, by_menu):
            way()
            self.app.processEvents()
            self.assertEqual(window.document.path, scene, way.__name__)
            self.assertNotIn("open_scene", window.fields)
            window.open("scenes/level.scene")
            self.app.processEvents()
        # A node that is no instance has no button, and there is nothing to write there.
        item, point = button(plain)
        self.assertTrue(item.icon(1).isNull())
        click(window.tree.viewport(), point)
        QTest.mouseDClick(window.tree.viewport(), Qt.LeftButton, pos=point)
        self.app.processEvents()
        self.assertEqual(window.document.path, "scenes/level.scene")
        self.assertNotEqual(window.tree.state(), QAbstractItemView.EditingState)
        # With changes not saved it asks, and Cancel stays.
        window.edit(lambda: window.document.add_type("Node2D"))
        with mock.patch("saturnadot_tools.editor.QMessageBox.question", return_value=QMessageBox.Cancel) as asked:
            by_tree()
            self.app.processEvents()
        self.assertEqual((asked.call_count, window.document.path), (1, "scenes/level.scene"))

    def test_a_node_is_dragged_to_a_scripts_field(self):
        script = self.folder / "scripts/player.c"
        script.write_text(re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(Node *, one, NULL); EXPORT(Node *, to[2], {NULL});',
                                 script.read_text()))
        window, tree = self.window, self.window.tree
        window.project.reload_scripts()
        window.open("scenes/player.scene")
        window.select(())
        self.app.processEvents()
        root = tree.topLevelItem(0)
        sprite = next(root.child(i) for i in range(root.childCount()) if root.child(i).text(0) == "Sprite")
        view, data = tree.viewport(), QMimeData()
        seen = []

        def drag(item, field, source=tree):
            """Pressed, dragged over the field and dropped there: what the drop did."""
            mouse(view, QEvent.MouseButtonPress, tree.visualItemRect(item).center())
            self.assertEqual(window.document.selected, ())          # the inspector keeps its node

            def over(_):
                here = field.rect().center(), Qt.MoveAction, data, Qt.LeftButton, Qt.NoModifier
                enter, drop = QDragEnterEvent(*here), QDropEvent(QPointF(here[0]), *here[1:])
                with mock.patch.object(QDragEnterEvent, "source", lambda _: source, create=True), \
                        mock.patch.object(QDropEvent, "source", lambda _: source, create=True):
                    field.dragEnterEvent(enter)
                    field.dropEvent(drop)
                seen.append((enter.isAccepted(), drop.dropAction()))
            with mock.patch.object(tree, "drag", over):
                tree.startDrag(Qt.MoveAction)
            self.assertEqual((window.document.selected, tree.currentItem()), ((), root))
            return window.document.node().get("exports")
        self.assertEqual(drag(sprite, window.fields["export.one"], None), None)     # from elsewhere
        self.assertEqual(drag(sprite, window.fields["export.one"]), {"one": "Sprite"})
        self.assertEqual(drag(root, window.fields["export.to[1]"]), {"one": "Sprite", "to[1]": "."})
        self.assertEqual(seen, [(False, Qt.IgnoreAction)] + [(True, Qt.IgnoreAction)] * 2)
        self.assertEqual(window.fields["export.one"].currentData(), "Sprite")
        window.edit(window.document.undo)
        self.assertEqual(window.document.node()["exports"], {"one": "Sprite"})
        # A click still chooses, as the button is let go; and the keys, at once.
        root = tree.topLevelItem(0)
        at = tree.visualItemRect(root.child(0)).center()
        mouse(view, QEvent.MouseButtonPress, at)
        self.assertEqual(window.document.selected, ())
        mouse(view, QEvent.MouseButtonRelease, at)
        self.assertEqual(window.document.selected, (0,))
        QTest.keyClick(tree, Qt.Key_Down)
        self.assertEqual(window.document.selected, (1,))

    def test_a_scene_is_dragged_to_a_scripts_field(self):
        script = self.folder / "scripts/player.c"
        script.write_text(re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(ScenePath, next, "scenes/title.scene"); EXPORT(Node *, one, NULL);',
                                 script.read_text()))
        window, data = self.window, QMimeData()
        window.project.reload_scripts()
        window.open("scenes/player.scene")
        window.select(())
        count = window.scenes.count()
        window.scenes.setCurrentItem(window.scenes.findItems("scenes/coin.scene", Qt.MatchExactly)[0])

        def drop(name, source):
            field = window.fields[f"export.{name}"]
            here = field.rect().center(), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
            enter, dropped = QDragEnterEvent(*here), QDropEvent(QPointF(here[0]), *here[1:])
            with mock.patch.object(QDragEnterEvent, "source", lambda _: source, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: source, create=True):
                self.assertTrue(field.acceptDrops())
                field.dragEnterEvent(enter)
                field.dropEvent(dropped)
            return enter.isAccepted(), window.document.node().get("exports")
        self.assertEqual(drop("next", window.tree), (False, None))      # a node is no scene
        self.assertEqual(drop("one", window.scenes), (False, None))     # nor a scene a node
        self.assertEqual(drop("next", window.scenes), (True, {"next": "scenes/coin.scene"}))
        self.assertEqual((window.fields["export.next"].currentText(), window.scenes.count()), ("scenes/coin.scene", count))

    def test_an_asset_is_dragged_to_a_nodes_property(self):
        window, assets, data = self.window, self.window.assets, QMimeData()
        (self.folder / "assets/more").mkdir()
        with wave.open(str(self.folder / "assets/high.wav"), "wb") as sound:       # one the Saturn can't play as it is
            sound.setparams((2, 2, 48000, 0, "NONE", ""))
            sound.writeframes(bytes(4 * 4800))
        window.open("scenes/player.scene")
        window.edit(lambda: window.document.add_type("AudioPlayer"))
        assets.fill()
        rows = len(assets.paths())

        def drop(path, name="sound", source=assets.tree):
            assets.select(path)
            self.assertEqual(assets.current(), path)
            field = window.fields[name]
            here = field.rect().center(), Qt.MoveAction, data, Qt.LeftButton, Qt.NoModifier
            enter, dropped = QDragEnterEvent(*here), QDropEvent(QPointF(here[0]), *here[1:])
            with mock.patch.object(QDragEnterEvent, "source", lambda _: source, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: source, create=True):
                self.assertTrue(field.acceptDrops())
                field.dragEnterEvent(enter)
                field.dropEvent(dropped)
            self.assertEqual(dropped.dropAction(), Qt.IgnoreAction)
            for _ in range(3):
                self.app.processEvents()
            return enter.isAccepted(), window.document.node().get("props", {}).get(name)
        self.assertEqual(drop("assets/coin.png"), (False, None))
        self.assertEqual(drop("assets/more"), (False, None))
        self.assertEqual(drop("assets/jump.wav", source=window.scenes), (False, None))
        self.assertEqual(drop("assets/jump.wav"), (True, "assets/jump.wav"))
        self.assertEqual(window.fields["sound"].text(), "assets/jump.wav")
        self.assertTrue(window.fields["play"].isEnabled())
        with mock.patch.object(assets, "add", return_value=["assets/low.wav"]) as convert:     # as if it was chosen
            self.assertEqual(drop("assets/high.wav"), (True, "assets/low.wav"))
        self.assertEqual(convert.call_count, 1)
        window.edit(lambda: window.document.add_type("Sprite2D"))
        self.assertEqual(drop("assets/jump.wav", "texture"), (False, None))
        self.assertEqual(drop("assets/coin.png", "texture"), (True, "assets/coin.png"))
        self.assertEqual(len(assets.paths()), rows)

    def test_a_script_is_dragged_to_a_node(self):
        window, data = self.window, QMimeData()
        window.open("scenes/player.scene")
        window.edit(lambda: window.document.add_type("Node2D"))
        self.assertTrue(window.scripts.dragEnabled())
        count = window.scripts.count()

        def drop(source, path):
            source.setCurrentItem(source.findItems(path, Qt.MatchExactly)[0])
            field = window.fields["script"]
            here = field.rect().center(), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
            enter, dropped = QDragEnterEvent(*here), QDropEvent(QPointF(here[0]), *here[1:])
            with mock.patch.object(QDragEnterEvent, "source", lambda _: source, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: source, create=True):
                self.assertTrue(field.acceptDrops())
                field.dragEnterEvent(enter)
                field.dropEvent(dropped)
            for _ in range(3):
                self.app.processEvents()
            return enter.isAccepted(), window.document.node().get("script")
        self.assertEqual(drop(window.scenes, "scenes/coin.scene"), (False, None))
        self.assertEqual(drop(window.scripts, "scripts/crab.c"), (True, "scripts/crab.c"))
        self.assertEqual((window.fields["script"].currentText(), window.scripts.count()), ("scripts/crab.c", count))
        window.fields["export.range"].setValue(50)
        drop(window.scripts, "scripts/crab.c")          # the one it has: its values stay
        self.assertEqual(window.document.node()["exports"], {"range": 50})
        window.edit(window.document.undo)
        window.edit(window.document.undo)
        self.assertNotIn("script", window.document.node())

    def test_a_script_is_dropped_on_a_node_of_the_tree(self):
        window, tree, data = self.window, self.window.tree, QMimeData()
        children = window.document.scene["root"]["children"]
        instance = next(i for i, c in enumerate(children) if "instance" in c)
        plain = next(i for i, c in enumerate(children) if "instance" not in c and "script" not in c)
        name, count = children[plain]["name"], window.scripts.count()
        window.scripts.setCurrentItem(window.scripts.findItems("scripts/crab.c", Qt.MatchExactly)[0])
        window.select(())

        def drop(number):
            item = tree.topLevelItem(0).child(number)
            tree.scrollToItem(item)
            spot = tree.visualItemRect(item).center()
            here = spot, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
            enter, over, dropped = QDragEnterEvent(*here), QDragMoveEvent(*here), QDropEvent(QPointF(spot), *here[1:])
            with mock.patch.object(QDragEnterEvent, "source", lambda _: window.scripts, create=True), \
                    mock.patch.object(QDragMoveEvent, "source", lambda _: window.scripts, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: window.scripts, create=True):
                tree.dragEnterEvent(enter)
                tree.dragMoveEvent(over)
                marked = tree.under
                tree.dropEvent(dropped)
            self.assertIs(marked, item if over.isAccepted() else None)
            self.assertIsNone(tree.under)
            for _ in range(3):
                self.app.processEvents()
            return over.isAccepted()
        before = json.dumps(window.document.scene)
        self.assertFalse(drop(instance))
        self.assertEqual((json.dumps(window.document.scene), window.document.selected), (before, ()))
        self.assertTrue(drop(plain))
        node = window.document.node()
        self.assertEqual((window.document.selected, node["name"], node["script"]), ((plain,), name, "scripts/crab.c"))
        self.assertEqual((window.fields["script"].currentText(), window.scripts.count()), ("scripts/crab.c", count))
        window.fields["export.range"].setValue(50)
        window.select(())
        self.assertTrue(drop(plain))                    # the one it has: its values stay
        self.assertEqual(window.document.node()["exports"], {"range": 50})
        window.edit(window.document.undo)
        window.edit(window.document.undo)
        self.assertEqual(json.dumps(window.document.scene), before)

    def test_a_sound_is_dropped_on_a_node_of_the_tree(self):
        window, tree, assets, data = self.window, self.window.tree, self.window.assets, QMimeData()
        children = window.document.scene["root"]["children"]
        number = {c["name"]: i for i, c in enumerate(children)}
        with wave.open(str(self.folder / "assets/big_high.wav"), "wb") as sound:       # one the Saturn can't play as it is
            sound.setparams((2, 2, 48000, 0, "NONE", ""))
            sound.writeframes(bytes(4 * 4800))
        assets.fill()
        rows, before = len(assets.paths()) + 1, json.dumps(window.document.scene)

        def drop(name, file):
            assets.select(file)
            item = tree.topLevelItem(0).child(number[name])
            tree.scrollToItem(item)
            spot = tree.visualItemRect(item).center()
            here = spot, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier
            enter, over, dropped = QDragEnterEvent(*here), QDragMoveEvent(*here), QDropEvent(QPointF(spot), *here[1:])
            with mock.patch.object(QDragEnterEvent, "source", lambda _: assets.tree, create=True), \
                    mock.patch.object(QDragMoveEvent, "source", lambda _: assets.tree, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: assets.tree, create=True):
                tree.dragEnterEvent(enter)
                tree.dragMoveEvent(over)
                tree.dropEvent(dropped)
            for _ in range(3):
                self.app.processEvents()
            self.assertEqual((tree.under, dropped.dropAction()), (None, Qt.IgnoreAction))
            return enter.isAccepted() and over.isAccepted()
        (self.folder / "assets/more").mkdir()
        assets.fill()
        self.assertFalse(drop("Walls", "assets/more"))
        self.assertEqual(json.dumps(window.document.scene), before)
        # An AudioPlayer takes it.
        self.assertTrue(drop("ClearSound", "assets/jump.wav"))
        self.assertEqual(window.document.selected, (number["ClearSound"],))
        self.assertEqual(window.document.node()["props"]["sound"], "assets/jump.wav")
        self.assertEqual(window.fields["sound"].text(), "assets/jump.wav")
        # The others, an instance too, have a new one in them.
        for name in ("Walls", "Player"):
            self.assertTrue(drop(name, "assets/jump.wav"))
            made = window.document.node()
            self.assertTrue(made["name"].startswith("JumpSound"))      # the player has one of that name already
            self.assertEqual((made["type"], made["props"]), ("AudioPlayer", {"sound": "assets/jump.wav"}))
            self.assertEqual(window.document.selected[:-1], (number[name],))
        with mock.patch.object(assets, "add", return_value=[]) as convert:             # cancelled
            drop("Walls", "assets/big_high.wav")
            self.assertEqual(window.document.selected, (number["Walls"],))
            convert.return_value = ["assets/big_high.wav"]
            drop("Walls", "assets/big_high.wav")
        self.assertEqual((convert.call_count, window.document.node()["name"]), (2, "BigHighSound"))
        for _ in range(4):
            window.edit(window.document.undo)
        self.assertEqual(json.dumps(window.document.scene), before)
        self.assertEqual(len(assets.paths()), rows)

    def test_a_picture_is_given_to_a_node_of_the_tree(self):
        window = self.window
        for name, size in (("big-tree", (48, 40)), ("two", (32, 16)), ("odd", (30, 16))):
            Image.new("RGBA", size, (248, 0, 0, 255)).save(self.folder / f"assets/{name}.png")
        children = window.document.scene["root"]["children"]
        number = {c["name"]: i for i, c in enumerate(children)}
        before = json.dumps(window.document.scene)

        def give(where, name):
            window.tree.given.emit(where, f"assets/{name}.png")
            return window.document.node().get("props", {})
        walls = (number["Walls"],)
        self.assertEqual(give(walls, "big-tree"), {"texture": "assets/big-tree.png", "frame_w": 48, "frame_h": 40, "frame": 0})
        made = window.document.selected
        self.assertEqual((made[:-1], window.document.node()["name"], window.document.node()["type"]), (walls, "BigTree", "Sprite2D"))
        # A sprite keeps its frames if the picture has them whole, or else shows it all.
        window.document.set_props({"frame_w": 16, "frame_h": 8})
        give(made, "two")
        self.assertEqual([nodes.value(window.document.node(), p) for p in ("texture", "frame_w", "frame_h")], ["assets/two.png", 16, 8])
        window.document.set_prop("frame_h", 12)
        give(made, "two")                               # the one it has: nothing changes
        self.assertEqual(nodes.value(window.document.node(), "frame_h"), 12)
        give(made, "big-tree")
        self.assertEqual([nodes.value(window.document.node(), p) for p in ("frame_w", "frame_h")], [48, 40])
        # One that no sprite can show whole is said.
        give(walls, "odd")
        self.assertIn("assets/odd.png is 30x16", window.log.toPlainText())
        self.assertEqual(give((number["Ground"],), "two")["tileset"], "assets/two.png")
        while json.dumps(window.document.scene) != before and window.document.dirty:
            window.edit(window.document.undo)
        self.assertEqual(json.dumps(window.document.scene), before)
        give(walls, "two")
        window.save()
        build(window.project, "host", lambda _: None)

    def test_a_picture_is_dropped_on_the_scene(self):
        window, view, assets, data = self.window, self.window.viewport, self.window.assets, QMimeData()
        Image.new("RGBA", (48, 40), (248, 0, 0, 255)).save(self.folder / "assets/big-tree.png")
        (self.folder / "assets/more").mkdir()
        assets.fill()
        rows = len(assets.paths())

        def drop(path, x, y, keys=Qt.NoModifier):
            assets.select(path)
            here = self.at(x, y), Qt.CopyAction, data, Qt.LeftButton, keys
            enter, dropped = QDragEnterEvent(*here), QDropEvent(QPointF(here[0]), *here[1:])
            enter.ignore()
            with mock.patch.object(QDragEnterEvent, "source", lambda _: assets.tree, create=True), \
                    mock.patch.object(QDropEvent, "source", lambda _: assets.tree, create=True):
                view.dragEnterEvent(enter)
                view.dropEvent(dropped)
            for _ in range(3):
                self.app.processEvents()
            return enter.isAccepted()
        window.select(())
        before = json.dumps(window.document.scene)
        for path in ("assets/jump.wav", "assets/more"):
            self.assertFalse(drop(path, 50, 60))
        self.assertEqual(json.dumps(window.document.scene), before)
        self.assertTrue(drop("assets/big-tree.png", 50, 60))
        node = window.document.node()
        self.assertEqual((len(window.document.selected), node["name"], node["type"]), (1, "BigTree", "Sprite2D"))
        self.assertEqual({k: node["props"][k] for k in ("texture", "frame_w", "frame_h")},
                         {"texture": "assets/big-tree.png", "frame_w": 48, "frame_h": 40})
        self.assertLessEqual(max(abs(node["props"]["x"] - 50), abs(node["props"]["y"] - 60)), 1)
        # In the plain node chosen, its place taken off; Ctrl snaps.
        walls = next(i for i, c in enumerate(window.document.scene["root"]["children"]) if c["name"] == "Walls")
        window.select((walls,))
        window.document.set_props({"x": 16, "y": 8})
        self.assertTrue(drop("assets/big-tree.png", 50, 60, Qt.ControlModifier))
        self.assertEqual(window.document.selected[:-1], (walls,))
        self.assertEqual([window.document.node()["props"][k] for k in "xy"], [48 - 16, 64 - 8])
        for _ in range(3):
            window.edit(window.document.undo)
        self.assertEqual((json.dumps(window.document.scene), len(assets.paths())), (before, rows))

    def test_a_rename_never_overwrites(self):
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        for path, name, why in (("scenes/coin.scene", "crab", "exists already"), ("assets/coin.png", "flag", "exists"),
                                ("scripts/coin.c", " ", "needs a letter"), ("assets/coin.png", "../..", "needs a letter")):
            with self.assertRaisesRegex(ProjectError, why):
                self.file_rename(path, name)
        self.file_rename("scenes/coin.scene", "Coin")           # the same name
        self.assertEqual(before, {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()})

    # The Assets tab

    def typed(self, name):
        return mock.patch("saturnadot_tools.assets.QInputDialog.getText", return_value=(name, True))

    def answer(self, button):
        return mock.patch("saturnadot_tools.assets.QMessageBox.question", return_value=button)

    def trash(self):
        """In place of the system's: the files that went to it."""
        gone = []

        def go(path):
            gone.append(path.name)
            path.rename(self.temporary / f"trash{len(gone)}")
        patch = mock.patch("saturnadot_tools.assets.trash", go)
        patch.start()
        self.addCleanup(patch.stop)
        return gone

    def test_assets_go_to_folders_and_the_scenes_follow(self):
        window, assets, document = self.window, self.window.assets, self.window.document
        document.selected = self.find("Goal")
        window.edit(lambda: document.set_prop("x", 77))         # not saved
        with self.typed("Back Grounds"):
            assets.folder_new("assets")
        self.assertEqual(assets.current(), "assets/Back_Grounds")
        assets.move("assets/tiles.png", "assets/Back_Grounds/tiles.png")
        self.assertEqual(assets.current(), "assets/Back_Grounds/tiles.png")
        self.assertIn("assets/Back_Grounds/tiles.png", json.dumps(document.scene))
        saved = (self.folder / "scenes/level.scene").read_text()
        self.assertIn("assets/Back_Grounds/tiles.png", saved)
        self.assertNotIn('"x": 77', saved)
        with self.typed("far"):
            assets.rename("assets/Back_Grounds")
        self.assertEqual(assets.current(), "assets/far")
        self.assertTrue((self.folder / "assets/far/tiles.png").is_file())
        window.edit(document.undo)
        self.assertFalse(document.dirty)
        self.assertNotIn("assets/tiles.png", json.dumps(document.scene))
        for old, new, why in (("assets/far", "assets/far/in", "inside itself"), ("assets/coin.png", "assets/flag.png", "exists"),
                              ("assets/none.png", "assets/x.png", "not found")):
            with self.assertRaisesRegex(ProjectError, why):
                assets.move(old, new)
        build(Project(self.folder), "host", lambda _: None)

    def test_assets_are_dragged_and_dropped(self):
        assets = self.window.assets
        self.window.files.setCurrentWidget(assets)
        (self.folder / "assets/far").mkdir()
        outside = self.temporary / "My Sky.PNG"
        Image.new("RGB", (16, 16)).save(outside, "PNG")
        assets.fill()
        self.app.processEvents()
        place = lambda path: QPointF(assets.tree.visualItemRect(
            next(i for i in assets.items() if i.data(0, Qt.UserRole) == path)).center())

        def drop(point, source, *files):
            data = QMimeData()
            data.setUrls([QUrl.fromLocalFile(str(f)) for f in files])
            event = QDropEvent(point, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
            with mock.patch.object(QDropEvent, "source", lambda _: source, create=True):
                assets.tree.dropEvent(event)
            self.app.processEvents()
        drop(place("assets/far"), None, outside)
        self.assertIn("assets/far/My_Sky.png", assets.paths())
        self.assertTrue(outside.is_file())
        assets.select("assets/coin.png")
        drop(place("assets/far/My_Sky.png"), assets.tree)       # on a file: its folder
        self.assertIn("assets/far/coin.png", assets.paths())
        self.assertIn("assets/far/coin.png", (self.folder / "scenes/coin.scene").read_text())
        assets.select("assets/far")
        drop(place("assets/far/coin.png"), assets.tree)         # into itself: nothing
        self.assertTrue((self.folder / "assets/far/coin.png").is_file())

    def test_assets_are_added_replaced_and_left_out(self):
        assets, gone = self.window.assets, self.trash()
        outside = self.temporary / "coin.png"
        Image.new("RGB", (24, 8), (255, 0, 0)).save(outside)
        before = (self.folder / "assets/coin.png").read_bytes()
        with self.answer(QMessageBox.No):
            self.assertEqual(assets.add([outside], "assets"), [])
        self.assertEqual((self.folder / "assets/coin.png").read_bytes(), before)
        with self.answer(QMessageBox.Yes):
            self.assertEqual(assets.add([outside], "assets"), ["assets/coin.png"])
        self.assertEqual((self.folder / "assets/coin.png").read_bytes(), outside.read_bytes())
        self.assertEqual(gone, ["coin.png"])
        self.assertIn("24x8, 1 colour,", assets.known["assets/coin.png"][3])
        notes = self.temporary / "notes.txt"
        notes.write_text("x")
        with self.assertRaisesRegex(ProjectError, "Left out: notes.txt"):
            assets.add([notes], "assets")
        # One already here isn't copied over itself.
        self.assertEqual(assets.add([self.folder / "assets/coin.png"], "assets"), ["assets/coin.png"])
        self.assertEqual((self.folder / "assets/coin.png").read_bytes(), outside.read_bytes())
        # A property's file from outside the project comes in by itself.
        other = self.temporary / "other.png"
        Image.new("RGB", (16, 16)).save(other)
        self.window.select(self.find("Ground"))
        with mock.patch("saturnadot_tools.editor.QFileDialog.getOpenFileName", return_value=(str(other), "")):
            self.window.file_choose("tileset", "image")
        self.assertEqual(self.window.document.node()["props"]["tileset"], "assets/other.png")

    def wav(self, name, *parts, rate=44100, channels=2):
        """A WAV of the PC: parts are (seconds, how loud)."""
        path = self.temporary / name
        with wave.open(str(path), "wb") as sound:
            sound.setnchannels(channels)
            sound.setsampwidth(2)
            sound.setframerate(rate)
            for seconds, loud in parts:
                dots = [round(loud * math.sin(i / 16)) for i in range(int(seconds * rate)) for _ in range(channels)]
                sound.writeframes(struct.pack(f"<{len(dots)}h", *dots))
        return path

    def read(self, path):
        with wave.open(str(path)) as sound:
            size, frames = sound.getsampwidth(), sound.readframes(sound.getnframes())
            dots = [b - 128 for b in frames] if size == 1 else struct.unpack(f"<{len(frames) // 2}h", frames)
            return sound.getframerate(), size * 8, sound.getnchannels(), dots

    def in_dialog(self, do):
        """What to do in the next dialog of sounds; its errors come out in the test."""
        errors = []

        def go():
            shown = self.app.activeModalWidget()
            try:
                self.assertIsInstance(shown, sounds.SoundImport)
                do(shown)
            except BaseException as e:
                errors.append(e)
                shown.reject()
        QTimer.singleShot(0, go)
        return errors

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg isn't installed")
    def test_sounds_of_the_pc_are_converted(self):
        assets, gone = self.window.assets, self.trash()

        def pick(name):
            assets.import_menu_fill(assets.import_menu)
            return next(a for a in assets.import_menu.actions() if a.text() == name)
        assets.select("assets/coin.png")
        self.assertFalse(pick("Convert the sound chosen...").isEnabled())
        # One that the Saturn plays as it is goes in with no question.
        ready = self.wav("ready.wav", (.1, 9000), rate=22050, channels=1)
        self.assertEqual(assets.add([ready], "assets"), ["assets/ready.wav"])
        self.assertEqual((self.folder / "assets/ready.wav").read_bytes(), ready.read_bytes())
        # The others are converted, from the menu, dropped or in a property.
        hit = self.wav("big hit.wav", (.5, 0), (.2, 9000), (.3, 0))
        original = hit.read_bytes()
        song = self.temporary / "song.ogg"
        sounds.ffmpeg("-i", self.wav("song.wav", (20, 9000), channels=1), "-c:a", "flac", "-f", "ogg", song)

        def both(shown):
            ok = shown.buttons.button(QDialogButtonBox.Ok)
            self.assertAlmostEqual(shown.sounds[0].size() / 2 / 22050, .21, delta=.01)
            shown.files.setCurrentRow(1)
            self.assertTrue(shown.current.music)        # too long for a sound
            shown.quality.setCurrentIndex(0)
            self.assertIn("11 seconds at most", shown.note.text())
            shown.end.setValue(5)
            shown.quality.setCurrentIndex(3)
            shown.name.setText("big_hit")
            self.assertIn("Two of them", shown.note.text())
            shown.name.setText("theme")
            self.assertTrue(ok.isEnabled())
            shown.accept()
        errors = self.in_dialog(both)
        with mock.patch("saturnadot_tools.assets.QFileDialog.getOpenFileNames", return_value=([str(hit), str(song)], "")):
            pick("Sounds and music...").trigger()
        self.assertEqual(errors, [])
        self.assertEqual(hit.read_bytes(), original)
        rate, bits, channels, dots = self.read(self.folder / "assets/big_hit.wav")
        self.assertEqual((rate, bits, channels), (22050, 16, 1))
        self.assertAlmostEqual(len(dots) / rate, .21, delta=.01)
        self.assertAlmostEqual(max(dots), sounds.LOUD, delta=1500)
        self.assertLess(abs(dots[0]) + abs(dots[-1]), 200)
        rate, bits, channels, dots = self.read(self.folder / "assets/theme.wav")
        self.assertEqual((rate, bits, channels), (11025, 8, 1))
        self.assertAlmostEqual(len(dots) / rate, 5, delta=.02)
        self.assertGreater(max(dots), 100)
        # A whole song is music: stereo, for a track of the disc.
        errors = self.in_dialog(lambda shown: shown.accept())
        assets.add([song], "assets")
        self.assertEqual(errors, [])
        rate, bits, channels, dots = self.read(self.folder / "assets/song.wav")
        self.assertEqual((rate, bits, channels), (44100, 16, 2))
        self.assertAlmostEqual(len(dots) / 2 / rate, 20, delta=.05)
        self.assertTrue(audio.is_music(self.folder / "assets/song.wav"))
        self.assertIn("music: a track of the disc", assets.known["assets/song.wav"][3])

        def short(shown):
            shown.quality.setCurrentIndex(sounds.MUSIC + 1)
            self.assertIn("4 seconds at least", shown.note.text())
            shown.reject()
        errors = self.in_dialog(short)
        assets.add([hit], "assets")
        self.assertEqual(errors, [])
        # One of the project, made smaller: the old one goes to the trash.
        assets.select("assets/big_hit.wav")

        def smaller(shown):
            shown.quality.setCurrentIndex(2)
            shown.accept()
        errors = self.in_dialog(smaller)
        with self.answer(QMessageBox.Yes):
            pick("Convert the sound chosen...").trigger()
        self.assertEqual((errors, gone), ([], ["big_hit.wav"]))
        self.assertEqual(self.read(self.folder / "assets/big_hit.wav")[:3], (22050, 8, 1))
        # Cancelled, nothing goes in.
        errors = self.in_dialog(lambda shown: shown.reject())
        self.assertEqual((assets.add([self.wav("no.wav", (.1, 9000))], "assets"), errors), ([], []))
        self.assertFalse((self.folder / "assets/no.wav").exists())
        # A property's file is converted too.
        self.window.open("scenes/player.scene")
        self.window.select(self.find("JumpSound"))
        errors = self.in_dialog(lambda shown: shown.accept())
        with mock.patch("saturnadot_tools.editor.QFileDialog.getOpenFileName", return_value=(str(self.wav("hop.wav", (.1, 9000))), "")):
            self.window.file_choose("sound", "wav")
        self.assertEqual(errors, [])
        self.assertEqual(self.window.document.node()["props"]["sound"], "assets/hop.wav")
        with mock.patch("saturnadot_tools.editor.QFileDialog.getOpenFileName",
                        return_value=(str(self.folder / "assets/song.wav"), "")):       # music of the project, as it is
            self.window.file_choose("sound", "wav")
        self.assertEqual(self.window.document.node()["props"]["sound"], "assets/song.wav")
        # Compressed: a small OGG in its place, and the scene follows, open and in its file.
        self.window.save()
        large, before = (self.folder / "assets/song.wav").stat().st_size, len(gone)
        assets.select("assets/song.wav")

        def pack(shown):
            self.assertTrue(shown.packed.isEnabled())
            shown.packed.setCurrentIndex(2)
            self.assertIn("MB in the project", shown.note.text())
            shown.quality.setCurrentIndex(0)
            self.assertFalse(shown.packed.isEnabled())      # it's for music
            shown.quality.setCurrentIndex(sounds.MUSIC + 1)
            shown.accept()
        errors = self.in_dialog(pack)
        pick("Convert the sound chosen...").trigger()
        self.assertEqual((errors, gone[before:]), ([], ["song.wav"]))
        song_ogg = self.folder / "assets/song.ogg"
        self.assertLess(song_ogg.stat().st_size * 5, large)
        self.assertAlmostEqual(audio.ogg_seconds(song_ogg), 20, delta=.05)
        self.assertIn("compressed here", assets.known["assets/song.ogg"][3])
        self.assertEqual(self.window.document.node()["props"]["sound"], "assets/song.ogg")
        self.assertIn("assets/song.ogg", (self.folder / "scenes/player.scene").read_text())
        broken = self.temporary / "broken.mp3"
        broken.write_text("not a sound")
        with self.assertRaisesRegex(ProjectError, "can't be read as sounds:\nbroken.mp3"):
            assets.add([broken], "assets")
        with mock.patch("saturnadot_tools.sounds.shutil.which", return_value=None):
            with self.assertRaisesRegex(ProjectError, "apt install ffmpeg"):
                assets.add([hit], "assets")

    def test_an_asset_deleted_tells_who_uses_it(self):
        window, assets, gone = self.window, self.window.assets, self.trash()
        window.files.setCurrentWidget(assets)
        nodes_before = len(window.document.scene["root"]["children"])
        assets.select("assets/tiles.png")
        self.assertIn("Used by", assets.details.text())
        self.assertIn("Ground (level)", assets.details.text())
        with self.answer(QMessageBox.No) as question:
            assets.delete("assets/tiles.png")
        self.assertIn("Ground (level)", question.call_args[0][2])
        self.assertEqual(gone, [])
        assets.duplicate("assets/tiles.png")
        assets.duplicate("assets/tiles.png")
        self.assertEqual(assets.current(), "assets/tiles_3.png")
        self.assertIn("No scene uses it", assets.details.text())
        # The Delete key is for the list that has the focus, and not for the node chosen.
        window.activateWindow()
        window.select(self.find("Goal"))
        assets.tree.setFocus()
        self.app.processEvents()
        self.assertTrue(window.asset_chosen())
        with self.answer(QMessageBox.Yes) as question:
            window.delete_start()
        self.assertNotIn("In use", question.call_args[0][2])
        self.assertEqual(gone, ["tiles_3.png"])
        self.assertNotIn("assets/tiles_3.png", assets.paths())
        self.assertEqual(len(window.document.scene["root"]["children"]), nodes_before)
        # One used only by what isn't saved yet is in use too.
        window.document.selected = self.find("Ground")
        window.edit(lambda: window.document.set_prop("tileset", "assets/tiles_2.png"))
        self.assertEqual(assets.uses(["assets/tiles_2.png"]), [("scenes/level.scene", "Ground")])

    def test_files_moved_outside_are_found(self):
        window, assets, document = self.window, self.window.assets, self.window.document
        self.assertEqual(assets.lost_files(), {})
        self.assertTrue(assets.lost.isHidden())
        document.selected = self.find("Goal")
        window.edit(lambda: document.set_prop("x", 77))         # not saved
        folder = self.folder / "assets"
        for sub in ("a", "b"):
            (folder / sub).mkdir()
        (folder / "tiles.png").rename(folder / "a/tiles.png")
        (folder / "jump.wav").rename(folder / "b/jump.wav")
        shutil.copy(folder / "coin.png", folder / "a/coin.png")     # two of that name: which one isn't known
        (folder / "coin.png").rename(folder / "b/coin.png")
        assets.fill()
        self.assertEqual(assets.lost_files(), {
            "assets/tiles.png": "assets/a/tiles.png", "assets/jump.wav": "assets/b/jump.wav", "assets/coin.png": None})
        self.assertFalse(assets.lost.isHidden())
        self.assertIn("Ground (level)", assets.lost.text())
        self.assertIn("2 of 3", assets.find_button.text())
        assets.find_button.click()
        self.assertEqual(assets.lost_files(), {"assets/coin.png": None})
        self.assertTrue(assets.find_button.isHidden())
        saved = (self.folder / "scenes/level.scene").read_text()
        self.assertIn("assets/a/tiles.png", saved)
        self.assertNotIn('"x": 77', saved)
        self.assertIn("assets/a/tiles.png", json.dumps(document.scene))
        window.edit(document.undo)
        self.assertFalse(document.dirty)
        (folder / "a/coin.png").unlink()
        assets.fill()
        assets.find_button.click()
        self.assertTrue(assets.lost.isHidden())
        build(Project(self.folder), "host", lambda _: None)

    def test_the_assets_are_found_and_kept_up_to_date(self):
        assets = self.window.assets
        (self.folder / "assets/far").mkdir()
        shutil.copy(self.folder / "assets/coin.png", self.folder / "assets/far/moon.png")
        (self.folder / "assets/broken.png").write_text("not a picture")
        assets.fill()
        self.assertIn("can't be read", assets.known["assets/broken.png"][3])
        assets.filter.setText("MOO")
        shown = [i.data(0, Qt.UserRole) for i in assets.items() if not i.isHidden()]
        self.assertEqual(shown, ["assets/far", "assets/far/moon.png"])
        assets.filter.clear()
        assets.select("assets/far")
        menu = [a.text() for a in assets.menu(assets.tree.visualItemRect(assets.tree.currentItem()).center()).actions()]
        self.assertIn("Delete...", menu)
        # A folder closed stays so when the list is made again.
        assets.tree.currentItem().setExpanded(False)
        shutil.copy(self.folder / "assets/coin.png", self.folder / "assets/new.png")
        QApplication.sendEvent(self.window, QEvent(QEvent.WindowActivate))
        self.app.processEvents()
        self.assertIn("assets/new.png", assets.paths())
        self.assertFalse(assets.tree.currentItem().isExpanded())

    def test_a_scene_cannot_go_inside_itself(self):
        self.window.open("scenes/coin.scene")
        with self.assertRaises(ProjectError):
            self.window.document.add_instance("scenes/level.scene")

    # The Sprite frames panel

    def frames_panel(self):
        self.window.open("scenes/player.scene")
        self.window.select(self.find("Sprite"))
        self.app.processEvents()
        panel = self.window.sprite_frames
        self.assertEqual(panel.pages.currentIndex(), 1)
        return panel

    def animations(self):
        return self.window.document.node()["props"]["animations"]

    def test_frames_are_added_moved_and_removed(self):
        panel, before = self.frames_panel(), dict(self.animations())
        panel.animation_new()
        self.assertEqual(self.animations()["new"]["frames"], [])
        at = lambda frames, place: QPointF(frames.box(place).center())
        click(panel.sheet, at(panel.sheet, 0))
        click(panel.sheet, at(panel.sheet, 2), keys=Qt.ShiftModifier)
        self.assertEqual(self.animations()["new"], {"first": 0, "count": 3, "ticks": 8, "loop": True})
        click(panel.sheet, at(panel.sheet, 1))
        self.assertEqual(self.animations()["new"]["frames"], [0, 1, 2, 1])
        mouse(panel.strip, QEvent.MouseButtonPress, at(panel.strip, 0))
        mouse(panel.strip, QEvent.MouseMove, at(panel.strip, 2))
        mouse(panel.strip, QEvent.MouseButtonRelease, at(panel.strip, 2))
        self.assertEqual(self.animations()["new"]["frames"], [1, 2, 0, 1])
        click(panel.strip, at(panel.strip, 1), Qt.RightButton)
        self.assertEqual(self.animations()["new"]["frames"], [1, 0, 1])
        for _ in range(6):
            self.window.edit(self.window.document.undo)
        self.assertEqual(self.animations(), before)

    def test_delete_takes_the_frame_and_not_the_node(self):
        panel = self.frames_panel()
        node = self.window.document.selected
        panel.animation_new([0, 1, 0])
        for widget in (panel.strip, panel.names):
            asked = QKeyEvent(QEvent.ShortcutOverride, Qt.Key_Delete, Qt.NoModifier)
            asked.ignore()
            QApplication.sendEvent(widget, asked)
            self.assertTrue(asked.isAccepted())
        click(panel.strip, QPointF(panel.strip.box(1).center()))
        QApplication.sendEvent(panel.strip, QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))
        self.assertEqual(self.animations()["new"]["frames"], [0, 0])
        QApplication.sendEvent(panel.names, QKeyEvent(QEvent.KeyPress, Qt.Key_Delete, Qt.NoModifier))
        self.assertNotIn("new", self.animations())
        self.assertEqual(self.window.document.selected, node)

    def test_an_animation_renamed_keeps_autoplay_and_tells_of_the_scripts(self):
        panel = self.frames_panel()
        old = self.window.document.node()["props"]["autoplay"]
        script = self.folder / "scripts/player.c"
        script.write_text(script.read_text() + f'\n/* sprite_play(x, "{old}") */\n')
        panel.rename(old, "calm")
        self.assertEqual(self.window.document.node()["props"]["autoplay"], "calm")
        self.assertIn("player.c", self.window.log.toPlainText())
        for bad in ("", "two words", 'quo"te'):
            panel.rename("calm", bad)
        self.assertIn("calm", self.animations())
        self.window.edit(self.window.document.undo)
        self.assertEqual(self.window.document.node()["props"]["autoplay"], old)

    def test_the_speed_undoes_as_one_and_shows_in_the_preview(self):
        panel = self.frames_panel()
        panel.animation_new([0, 1], loop=False)
        for ticks in (9, 10, 30):
            panel.ticks.setValue(ticks)
        preview = panel.preview
        preview.show_step(0)
        preview.advance(499)
        self.assertEqual(preview.step, 0)
        preview.advance(501)
        self.assertEqual(preview.step, 1)
        preview.advance(600)
        self.assertEqual(preview.step, 1, "the last one stays a little when it doesn't loop")
        self.window.edit(self.window.document.undo)
        self.assertEqual(self.animations()["new"]["ticks"], 8)

    def test_the_picture_is_cut_only_as_the_saturn_can(self):
        panel = self.frames_panel()
        for box, step in ((panel.columns, 8), (panel.rows, 1)):
            self.assertTrue(all(box.itemData(i) % step == 0 for i in range(box.count())))
        panel.cut("frame_w", 8)
        self.assertEqual(self.window.document.node()["props"]["frame_w"], 8)
        self.assertEqual(panel.columns.currentData(), 8)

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
        (self.folder / "bad/project.saturnadot").write_text("{")
        with self.assertRaises(ProjectError):
            self.session.open(self.folder / "bad")
        self.assertIs(self.session.window, window)

    def test_the_list_shows_what_is_gone_and_removing_deletes_nothing(self):
        one, two = self.make("One"), self.make("Two")
        self.session.manage()
        manager = self.session.window
        self.assertIsInstance(manager, Manager)
        manager.remove()
        self.assertTrue((two / "project.saturnadot").is_file())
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
        self.assertEqual(ProjectList(self.config).folders, [ROOT / "demos/turtlo"])


if __name__ == "__main__":
    unittest.main()
