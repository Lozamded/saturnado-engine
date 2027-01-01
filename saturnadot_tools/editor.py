"""The editor: the scene's tree, its viewport, and the inspector of the node chosen."""
import re
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QProcess, QRect, QRectF, QSize, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPen, QPixmap, \
    QTransform
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QDoubleSpinBox,
    QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QSplitter, QTabWidget, QToolBar, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import nodes
from .assets import Assets, FileField
from .bands import Bands
from .build import disc_folder
from .document import MAP_SIDE_MAX, Document
from .audio import is_music
from .editor_settings import EditorSettings, script_open
from .icons import icon
from .manager import project_title
from .project import PROJECT_FILE, Project, ProjectError, join, plain_name, scene_renamed
from .project_settings import ProjectSettings, qcolor
from .scene_tree import OPEN, DropField, NodeField, SceneTree
from .sprite_frames import SpriteFrames
from .sounds import FILTER as SOUND_FILES, Player, fits as sound_fits
from .tiles import Palette, PaletteView, pattern, stamp

ROOT = Path(__file__).resolve().parent.parent
SCREEN_W, SCREEN_H = 320, 224
MAP_CELL_BYTES = 9      # the map, libgame2d's copy of it, and a byte for the solid ones
SPRITES = ("Sprite2D", "AnimatedSprite2D")
SHAPES = {"CharacterBody2D": "#50a0ff", "StaticBody2D": "#40d0a0", "Area2D": "#ff70c0"}


def rectangle(a, b):
    """The cells from one corner to the other, row by row; none past the largest map."""
    (left, right), (top, bottom) = (sorted(min(MAP_SIDE_MAX, max(-1, v)) for v in pair) for pair in zip(a, b))
    return [(c, r) for r in range(top, bottom + 1) for c in range(left, right + 1)]


def line(a, b):
    """The cells from one to another, both included."""
    steps = max(abs(b[0] - a[0]), abs(b[1] - a[1]), 1)
    return [(a[0] + round((b[0] - a[0]) * i / steps), a[1] + round((b[1] - a[1]) * i / steps))
            for i in range(steps + 1)]


class Viewport(QWidget):
    """Draws the scene as the engine would, with its boxes; the mouse picks, moves, and uses the tile tools."""
    selected = Signal(tuple)
    moved = Signal()
    painted = Signal()

    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.zoom, self.pan = 2.0, QPointF(40, 40)
        self.pixmaps = {}
        self.boxes = []             # (where, box on the scene), in the order drawn
        self.drag = None
        self.stroke = 0
        self.hover = None           # the cell under the mouse, with a tile tool on
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 224)

    def pixmap(self, path):
        full = self.window_.project.folder / path
        stamp = full.stat().st_mtime_ns if path and full.is_file() else 0
        if self.pixmaps.get(path, (None,))[0] != stamp:
            self.pixmaps[path] = (stamp, QPixmap(str(full)) if stamp else QPixmap())
        return self.pixmaps[path][1]

    def scene_pos(self, point):
        return (QPointF(point) - self.pan) / self.zoom

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#202228"))
        document = self.window_.document
        if document is None:
            return
        painter.translate(self.pan)
        painter.scale(self.zoom, self.zoom)
        painter.fillRect(0, 0, SCREEN_W, SCREEN_H, qcolor(self.window_.project.settings.get("background", [0, 0, 0])))
        self.boxes = []
        items = []
        try:
            self.collect(document, document.scene["root"], (), 0, 0, items, True)
        except (ProjectError, KeyError) as e:
            painter.resetTransform()
            painter.setPen(QColor("#ff8080"))
            painter.drawText(20, 30, str(e))
            return
        items = self.shown(items)
        # Tile maps are the VDP2's: under everything else, or over it.
        is_map = lambda node: node["type"] == "TileMap" or (node["type"] == "Parallax2D" and nodes.value(node, "texture"))
        front = lambda node: node["type"] == "TileMap" and nodes.value(node, "front")
        maps = [i for i in items if is_map(i[0])]
        rest = sorted((i for i in items if not is_map(i[0])), key=lambda i: (i[5], nodes.value(i[0], "z_index")))
        for item in [m for m in maps if not front(m[0])] + rest + [m for m in maps if front(m[0])]:
            self.draw(painter, *item[:5])
        pen = QPen(QColor("#ffffff"), 0, Qt.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(0, 0, SCREEN_W, SCREEN_H))
        for where, box in self.boxes:
            if where == document.selected:
                painter.setPen(QPen(QColor("#ffa030"), 0))
                painter.drawRect(box)
        self.draw_bands(painter)
        self.draw_tool(painter)

    def shown(self, items):
        return items

    def say(self, text):
        self.window_.statusBar().showMessage(text)

    def band_extent(self, node, way=None):
        """The dots of a Parallax2D's texture that its bands share out."""
        way = way or nodes.value(node, "bands")["direction"]
        picture = self.pixmap(nodes.value(node, "texture"))
        return picture.height() if way == "horizontal" else picture.width()

    def band_lines(self):
        """Where the bands of the node chosen start: the way they go, and a line on the scene for each."""
        document = self.window_.document
        node = document.resolved(document.node())
        if node["type"] != "Parallax2D" or not nodes.bands(node):
            return None, []
        x, y = (int(v // 1) for v in document.position(document.selected))
        way = nodes.value(node, "bands")["direction"]
        width, height = self.band_extent(node, "vertical"), self.band_extent(node, "horizontal")
        return way, [QRectF(x, y + start, width, 0) if way == "horizontal" else QRectF(x + start, y, 0, height)
                     for start, _, _ in nodes.bands(node)]

    def draw_bands(self, painter):
        way, lines = self.band_lines()
        if not lines:
            return
        document = self.window_.document
        rows = nodes.bands(document.resolved(document.node()))
        painter.save()
        font = QFont("sans-serif")
        font.setPixelSize(8)
        painter.setFont(font)
        for (_, speed, _), at in zip(rows, lines):
            painter.setPen(QPen(QColor("#ff2060"), 2 / self.zoom))
            painter.drawLine(at.topLeft(), at.bottomRight())
            label = QRectF(at.left() + 2, at.top() + 2, 27, 11)
            painter.fillRect(label, QColor(0, 0, 0, 170))
            painter.setPen(QColor("#ffffff"))
            painter.drawText(label, Qt.AlignCenter, f"{speed}%")
        painter.restore()

    def band_under(self, point):
        """The way of the bands, and which line is under the mouse; not the first, which stays at the edge."""
        way, lines = self.band_lines()
        spot, near = self.scene_pos(point), 5 / self.zoom
        for i, at in list(enumerate(lines))[1:]:
            if at.adjusted(-near, -near, near, near).contains(spot):
                return way, i
        return way, None

    def draw_tool(self, painter):
        """The cells that the tile tool is over, with the tiles it would put there."""
        node = self.painting()
        if node is None or self.hover is None:
            return
        size, tool, picture = nodes.value(node, "tile_size"), self.window_.tool(), self.pixmap(nodes.value(node, "tileset"))
        brush, kind, erase, tiles = self.window_.brush, self.drag and self.drag[0], bool(self.drag and self.drag[1]), {}
        spots = [self.hover]
        if kind in ("rect", "pick"):
            spots = rectangle(self.drag[2], self.hover)
            tiles = pattern(spots, brush, spots[0]) if kind == "rect" else {}
        elif tool in ("rect", "fill"):
            tiles = pattern(spots, brush, self.hover)
        elif tool != "pick":
            tiles = stamp(self.hover, brush, self.drag[3] if kind == "paint" else None)
            spots = sorted(tiles)
        x, y = self.window_.document.position(self.window_.document.selected)
        painter.save()
        painter.translate(int(x // 1), int(y // 1))
        columns = max(1, picture.width() // size)
        if not erase and not picture.isNull():
            painter.setOpacity(0.6)
            for (c, r), tile in tiles.items():
                painter.drawPixmap(c * size, r * size, picture, tile % columns * size, tile // columns * size, size, size)
            painter.setOpacity(1)
        left, top = min(c for c, _ in spots), min(r for _, r in spots)
        right, bottom = max(c for c, _ in spots), max(r for _, r in spots)
        painter.setPen(QPen(QColor("#ff5050" if erase else "#ffffff"), 0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(left * size, top * size, (right - left + 1) * size, (bottom - top + 1) * size))
        painter.restore()

    def collect(self, document, node, where, x, y, items, own, layer=0):
        """items: (node, where, x, y, own, its CanvasLayer's layer)"""
        full = document.resolved(node)
        if not nodes.value(full, "visible"):
            return
        x += float(nodes.value(full, "x"))
        y += float(nodes.value(full, "y"))
        layer = nodes.value(full, "layer") if full["type"] == "CanvasLayer" else layer
        items.append((full, where, x, y, own, layer))
        inner = len(full.get("children", [])) - len(node.get("children", []))
        for i, child in enumerate(full.get("children", [])):
            # What is inside an instance is picked as the instance.
            mine = own and i >= inner
            self.collect(document, child, where + (i - inner,) if mine else where, x, y, items, mine, layer)

    def draw(self, painter, node, where, x, y, own):
        kind = node["type"]
        get = lambda name: nodes.value(node, name)
        x, y = int(x // 1), int(y // 1)
        box = QRectF(x - 4, y - 4, 8, 8)
        if kind in SPRITES:
            w, h, picture = get("frame_w"), get("frame_h"), self.pixmap(get("texture"))
            frame = get("frame")
            if kind == "AnimatedSprite2D" and get("autoplay") in get("animations"):
                frame = next(iter(nodes.animation_frames(get("animations")[get("autoplay")])), frame)
            columns = max(1, picture.width() // w)
            left, top = (x - w // 2, y - h // 2) if get("centered") else (x, y)
            box = QRectF(left, top, w, h)
            if picture.isNull():
                painter.fillRect(box, QColor(255, 0, 255, 90))
            else:
                part = picture.copy(frame % columns * w, frame // columns * h, w, h)
                if get("flip_h"):
                    part = QPixmap.fromImage(part.toImage().flipped(Qt.Horizontal))
                turn, scale = float(get("rotation")), float(get("scale"))
                if turn or scale != 1:          # about the node
                    placed = QTransform().translate(x, y).rotate(turn).scale(scale, scale).translate(-x, -y)
                    box = placed.mapRect(box)
                    painter.save()
                    painter.setTransform(placed, True)
                    painter.drawPixmap(left, top, part)
                    painter.restore()
                else:
                    painter.drawPixmap(left, top, part)
        elif kind == "TileMap":
            size, cells, picture = get("tile_size"), get("cells"), self.pixmap(get("tileset"))
            columns = max(1, picture.width() // size)
            for row, line in enumerate(cells):
                for column, tile in enumerate(line):
                    if tile >= 0:
                        painter.drawPixmap(x + column * size, y + row * size, picture,
                                           tile % columns * size, tile // columns * size, size, size)
            box = QRectF(x, y, (len(cells[0]) if cells else 1) * size, max(1, len(cells)) * size)
        elif kind == "Parallax2D" and get("texture"):
            picture = self.pixmap(get("texture"))
            box = QRectF(x, y, max(8, picture.width()), max(8, picture.height()))
            if picture.isNull():
                painter.fillRect(box, QColor(255, 0, 255, 90))
            else:
                # Its repeats too, as far as the view goes: a narrow one would look cut.
                seen = QRectF(self.scene_pos(QPointF(0, 0)), self.scene_pos(QPointF(self.width(), self.height())))
                area = QRectF(box)
                if get("repeat_x"):
                    area.setLeft(seen.left())
                    area.setRight(seen.right())
                if get("repeat_y"):
                    area.setTop(seen.top())
                    area.setBottom(seen.bottom())
                painter.drawTiledPixmap(area, picture, QPointF((area.left() - x) % picture.width(),
                                                               (area.top() - y) % picture.height()))
        elif kind == "Label":
            painter.setPen(qcolor(get("color")))
            font = QFont("monospace")
            font.setPixelSize(10)
            painter.setFont(font)
            for i, c in enumerate(get("text")):
                painter.drawText(QRectF(x + 8 * i, y - 2, 12, 14), c)
            box = QRectF(x, y, max(8, 8 * len(get("text"))), 8)
        elif kind == "ColorRect":
            box = QRectF(x, y, get("width"), get("height"))
            painter.fillRect(box, qcolor(get("color")))
        elif kind == "ProgressBar":
            box = QRectF(x, y, get("width"), get("height"))
            for left, top, width, height, color in nodes.bar_parts(node):
                painter.fillRect(QRectF(x + left, y + top, width, height), qcolor(color))
        elif kind == "CPUParticles2D":
            for x0, y0, x1, y1 in nodes.particle_marks(node):
                if get("shape") == "line":
                    painter.setPen(QPen(qcolor(get("color")), 1))
                    painter.drawLine(QPointF(x + x0, y + y0), QPointF(x + x1, y + y1))
                else:
                    painter.fillRect(QRectF(x + x0, y + y0, x1 - x0, y1 - y0), qcolor(get("color")))
            width, height = max(8, get("emission_w")), max(8, get("emission_h"))
            box = QRectF(x - width / 2, y - height / 2, width, height)      # where they begin
            painter.setPen(QPen(QColor("#50a0ff"), 0, Qt.DotLine))
            painter.drawRect(box)
        elif kind in SHAPES:
            box = QRectF(x + get("shape_x"), y + get("shape_y"), get("shape_w"), get("shape_h"))
            tint = QColor(SHAPES[kind])
            painter.setPen(QPen(tint, 0))
            tint.setAlpha(40)
            painter.fillRect(box, tint)
            painter.drawRect(box)
        elif kind == "Camera2D":
            painter.setPen(QPen(QColor("#b080ff"), 0, Qt.DotLine))
            painter.drawRect(QRectF(x - SCREEN_W / 2, y - SCREEN_H / 2, SCREEN_W, SCREEN_H))
            if own and where == self.window_.document.selected:
                left, top, right, bottom = self.camera_limits(node)
                pen = QPen(QColor("#ff60ff"), 2)
                pen.setCosmetic(True)
                painter.setPen(pen)         # as far as the view goes
                painter.drawRect(QRectF(left, top, right - left, bottom - top))
        if own or not self.boxes or self.boxes[-1][0] != where:
            self.boxes.append((where, box))

    def camera_limits(self, camera):
        """The left, top, right and bottom that stop a camera, as the engine finds them."""
        sides = [nodes.value(camera, f"limit_{side}") for side in ("left", "top", "right", "bottom")]
        if not nodes.value(camera, "limit_to_map"):
            return sides
        document, boxes = self.window_.document, []

        def walk(node, x, y):
            full = document.resolved(node)
            x += float(nodes.value(full, "x"))
            y += float(nodes.value(full, "y"))
            if full["type"] == "Parallax2D":
                return
            if full["type"] == "TileMap" and nodes.value(full, "parallax_x") == nodes.value(full, "parallax_y") == 100:
                (columns, rows), size = nodes.used_cells(nodes.value(full, "cells")), nodes.value(full, "tile_size")
                if columns:
                    left, top = int(x // 1), int(y // 1)
                    boxes.append((left, top, left + columns * size, top + rows * size))
            for child in full.get("children", []):
                walk(child, x, y)
        walk(document.scene["root"], 0, 0)
        if not boxes:
            return sides
        left, top, right, bottom = zip(*boxes)
        return [min(left), min(top), max(right), max(bottom)]

    def painting(self):
        """The TileMap chosen, if a tile tool is on."""
        document = self.window_.document
        if document is None or not self.window_.tool():
            return None
        node = document.resolved(document.node())
        return node if node["type"] == "TileMap" else None

    def cell_at(self, point):
        """The column and row of the TileMap chosen, though it may be outside it."""
        document = self.window_.document
        spot = self.scene_pos(point) - QPointF(*(v // 1 for v in document.position(document.selected)))
        size = nodes.value(self.painting(), "tile_size")
        return int(spot.x() // size), int(spot.y() // size)

    def put(self, tiles, erase, key=None):
        if self.window_.document.paint(dict.fromkeys(tiles, -1) if erase else tiles, key):
            self.painted.emit()
            self.update()

    def pick(self, first, last):
        """Takes the map's tiles from one cell to another as the brush, unless there are none."""
        cells = self.window_.document.cells()
        spots = rectangle(first, last)
        across, down = {c for c, _ in spots}, {r for _, r in spots}
        brush = [[cells[r][c] if 0 <= r < len(cells) and 0 <= c < len(cells[0]) else -1 for c in sorted(across)]
                 for r in sorted(down)]
        # Without its empty sides, so the corner put down is a tile's.
        while brush and max(brush[0]) < 0:
            brush.pop(0)
        while brush and max(brush[-1]) < 0:
            brush.pop()
        if not brush:
            return
        used = [i for i in range(len(brush[0])) if any(row[i] >= 0 for row in brush)]
        self.window_.brush_choose([row[used[0]:used[-1] + 1] for row in brush])
        if self.window_.tool() == "pick":
            self.window_.tools["paint"].setChecked(True)

    def tool_press(self, event):
        tool, cell, erase = self.window_.tool(), self.cell_at(event.position()), event.button() == Qt.RightButton
        self.hover = cell
        if tool == "pick" or event.modifiers() & Qt.ControlModifier:
            self.drag = ("pick", False, cell)
        elif tool == "fill":
            spots = self.window_.document.touching(*cell)
            self.put(spots if erase else pattern(spots, self.window_.brush, cell), erase)
        elif tool == "rect":
            self.drag = ("rect", erase, cell)
        else:
            self.stroke += 1
            self.drag = ("paint", erase, cell, cell)
            self.put(stamp(cell, self.window_.brush), erase, ("paint", self.stroke))
        self.update()

    def mousePressEvent(self, event):
        document = self.window_.document
        if document is None:
            return
        if event.button() == Qt.MiddleButton:
            self.drag = ("pan", event.position(), QPointF(self.pan))
            return
        if self.painting() is not None and event.button() in (Qt.LeftButton, Qt.RightButton):
            if self.drag is None:       # not a second button in the middle of a drag
                self.tool_press(event)
            return
        if event.button() != Qt.LeftButton:
            return
        spot = self.scene_pos(event.position())
        way, band = self.band_under(event.position())
        if band is not None:
            self.stroke += 1
            self.drag = ("band", way, band)
            return
        # The smallest thing under the mouse: a coin before the map behind it. A tie goes to the one drawn last.
        under = [(b.width() * b.height(), -i, w) for i, (w, b) in enumerate(self.boxes) if b.contains(spot)]
        if under:
            where = min(under)[2]
            if any(w == document.selected for _, _, w in under):
                where = document.selected       # what is chosen already is dragged, though something covers it
            self.selected.emit(where)
            node = document.resolved(document.node())
            start = QPointF(float(nodes.value(node, "x")), float(nodes.value(node, "y")))
            self.stroke += 1
            self.drag = ("move", spot, start)

    def mouseDoubleClickEvent(self, event):
        """Picks through what is chosen."""
        if self.window_.document and self.painting() is None and event.button() == Qt.LeftButton:
            spot = self.scene_pos(event.position())
            under = [(b.width() * b.height(), -i, w) for i, (w, b) in enumerate(self.boxes) if b.contains(spot)]
            if under:
                self.selected.emit(min(under)[2])

    def mouseMoveEvent(self, event):
        if self.painting() is not None and (self.drag is None or self.drag[0] in ("paint", "rect", "pick")):
            self.tool_move(self.cell_at(event.position()))
            return
        if self.drag is None:
            spot = self.scene_pos(event.position())
            self.say(f"{int(spot.x() // 1)}, {int(spot.y() // 1)}")
            way, band = self.band_under(event.position()) if self.window_.document else (None, None)
            self.setCursor(Qt.ArrowCursor if band is None else
                           Qt.SplitVCursor if way == "horizontal" else Qt.SplitHCursor)
            return
        kind, start, origin = self.drag
        if kind == "pan":
            self.pan = origin + event.position() - start
            self.update()
        elif kind == "band":
            document = self.window_.document
            left, top = document.position(document.selected)
            spot = self.scene_pos(event.position())
            at = round(spot.y() - int(top // 1) if start == "horizontal" else spot.x() - int(left // 1))
            node = document.resolved(document.node())
            low, high = nodes.band_room(node, origin, self.band_extent(node))
            self.window_.band_put(origin, 0, max(low, min(high, at)), ("band", self.stroke))
        elif kind == "move":
            to = origin + self.scene_pos(event.position()) - start
            snap = 8 if event.modifiers() & Qt.ControlModifier else 1
            document = self.window_.document
            new = [round(v / snap) * snap for v in (to.x(), to.y())]
            node = document.resolved(document.node())
            if new != [nodes.value(node, "x"), nodes.value(node, "y")]:
                document.set_prop("x", new[0], ("move", self.stroke))
                document.set_prop("y", new[1], ("move", self.stroke))
                self.moved.emit()
                self.update()

    def tool_move(self, cell):
        text = f"column {cell[0]}, row {cell[1]}"
        if self.drag and self.drag[0] == "paint":
            _, erase, last, start = self.drag
            tiles = {}
            for spot in line(last, cell):       # a fast mouse skips cells
                tiles.update(stamp(spot, self.window_.brush, start))
            self.put(tiles, erase, ("paint", self.stroke))
            self.drag = ("paint", erase, cell, start)
        elif self.drag:
            first = self.drag[2]
            text += f": {abs(cell[0] - first[0]) + 1} x {abs(cell[1] - first[1]) + 1} tiles"
        self.say(text)
        if cell != self.hover:
            self.hover = cell
            self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag and drag[0] in ("rect", "pick") and self.painting() is not None:
            cell = self.cell_at(event.position())
            if drag[0] == "pick":
                self.pick(drag[2], cell)
            else:
                spots = rectangle(drag[2], cell)
                self.put(spots if drag[1] else pattern(spots, self.window_.brush, spots[0]), drag[1])
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def keyPressEvent(self, event):
        """Escape leaves a rectangle half drawn, or else the tool."""
        if event.key() != Qt.Key_Escape:
            super().keyPressEvent(event)
        elif self.drag and self.drag[0] in ("rect", "pick"):
            self.drag = None
            self.update()
        else:
            self.escape(event)

    def escape(self, event):
        self.window_.tool_off()

    # A scene dragged from the list

    def file(self, event):
        """The scene or the picture dragged, or None."""
        window = self.window_
        if event.source() is window.scenes and window.scenes.currentItem():
            return window.scenes.currentItem().text()
        path = window.assets.current() if event.source() is window.assets.tree else None
        return path if path and path.lower().endswith(".png") and not window.assets.is_folder(path) else None

    def dragEnterEvent(self, event):
        if self.file(event):
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dropEvent(self, event):
        path, spot = self.file(event), self.scene_pos(event.position())
        snap = 8 if event.modifiers() & Qt.ControlModifier else 1
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if path is None:
            return
        drop = self.window_.scene_drop if path.endswith(".scene") else self.window_.picture_drop
        # After the drag has ended: a message box inside it would hold the mouse.
        QTimer.singleShot(0, lambda: self.window_.guard(lambda: drop(path, spot, snap)))

    def wheelEvent(self, event):
        before = self.scene_pos(event.position())
        self.zoom = min(12.0, max(0.25, self.zoom * (1.25 if event.angleDelta().y() > 0 else 0.8)))
        self.pan = event.position() - before * self.zoom
        self.update()


class MapView(Viewport):
    """The view in the big tile editor: the tile tools alone, on the TileMap chosen."""
    def __init__(self, window, say):
        super().__init__(window)
        self.say = say
        self.placed = False         # moved or zoomed by hand: no longer fitted to the window
        self.grid, self.others = True, True
        self.setAcceptDrops(False)

    def painting(self):
        document = self.window_.document
        return document.resolved(document.node())

    def shown(self, items):
        return [i for i in items if self.others or i[1] == self.window_.document.selected]

    def fit(self):
        """The whole height of the map, from its left side."""
        cells, size = self.window_.document.cells(), nodes.value(self.painting(), "tile_size")
        x, y = self.window_.document.position(self.window_.document.selected)
        self.zoom = min(4.0, max(0.5, (self.height() - 40) / (len(cells) * size or SCREEN_H)))
        self.pan = QPointF(20 - float(x) * self.zoom, 20 - float(y) * self.zoom)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.placed:
            self.fit()

    def mousePressEvent(self, event):
        self.placed = True
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        self.placed = True
        super().wheelEvent(event)

    def escape(self, event):
        event.ignore()              # the dialog's: it closes

    def paintEvent(self, event):
        super().paintEvent(event)
        cells, side = self.window_.document.cells(), nodes.value(self.painting(), "tile_size") * self.zoom
        if not self.grid or not cells or side < 6:
            return
        x, y = self.window_.document.position(self.window_.document.selected)
        left, top = self.pan.x() + int(x // 1) * self.zoom, self.pan.y() + int(y // 1) * self.zoom
        right, bottom = left + len(cells[0]) * side, top + len(cells) * side
        painter = QPainter(self)
        painter.setPen(QPen(QColor(255, 255, 255, 45), 0))
        for i in range(len(cells[0]) + 1):
            painter.drawLine(QPointF(left + i * side, top), QPointF(left + i * side, bottom))
        for i in range(len(cells) + 1):
            painter.drawLine(QPointF(left, top + i * side), QPointF(right, top + i * side))


class TileEditor(QDialog):
    """The TileMap chosen, big: its tileset beside the map. It changes the scene as the main window does."""
    def __init__(self, window):
        super().__init__(window)
        self.window_, document = window, window.document
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        self.resize(window.size() * 0.94)
        document.end_group()
        # What was done before this opened isn't undone from here: it may be about another node.
        self.before = [steps[-1] if steps else None for steps in (document.undos, document.redos)]
        self.note = QLabel()
        self.view = MapView(window, self.note.setText)
        self.view.painted.connect(window.painted)
        width = window.viewport.pixmap(nodes.value(self.view.painting(), "tileset")).width()
        self.palette_ = Palette(window, max(2, min(4, 520 // max(1, width))))

        bar = QToolBar()
        bar.addActions(list(window.tools.values()))
        bar.addSeparator()
        for text, key, slot in (("Undo", "Ctrl+Z", lambda: self.step(0)), ("Redo", "Ctrl+Shift+Z", lambda: self.step(1)),
                                ("Save", "Ctrl+S", lambda: (window.guard(window.save), self.show_node()))):
            made = bar.addAction(text)
            made.setShortcut(QKeySequence(key))
            made.setToolTip(f"{text} ({key})")
            made.triggered.connect(lambda _=False, slot=slot: slot())
        bar.addSeparator()
        self.size_button = QPushButton(autoDefault=False)
        self.size_button.clicked.connect(lambda: window.map_resize(self))
        bar.addWidget(self.size_button)
        bar.addSeparator()
        for name, text in (("grid", "Grid"), ("others", "Other nodes")):
            box = QCheckBox(text, checked=True)
            box.toggled.connect(lambda on, name=name: (setattr(self.view, name, on), self.view.update()))
            bar.addWidget(box)

        split = QSplitter()
        split.addWidget(PaletteView(self.palette_))
        split.addWidget(self.view)
        split.setStretchFactor(1, 1)
        split.setSizes([min(self.width() // 2, max(200, width * self.palette_.scale + 24)), self.width()])
        close = QPushButton("Close", autoDefault=False)
        close.clicked.connect(self.accept)
        below = QHBoxLayout()
        below.addWidget(self.note, 1)
        below.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(bar)
        layout.addWidget(split, 1)
        layout.addLayout(below)
        self.note.setText("Wheel: zoom (Ctrl+wheel over the tileset). Middle button: moves the view.")
        self.show_node()

    def step(self, redo):
        document = self.window_.document
        steps = document.redos if redo else document.undos
        if steps and steps[-1] is not self.before[redo]:
            self.window_.edit(document.redo if redo else document.undo)

    def show_node(self):
        """After the scene changed."""
        node, cells = self.view.painting(), self.window_.document.cells()
        self.setWindowTitle(f"{'*' if self.window_.document.dirty else ''}{node['name']} - Tile editor")
        self.size_button.setText(f"{len(cells[0]) if cells else 0} x {len(cells)} tiles - Resize...")
        self.palette_.show_node(node)
        self.view.update()


class ResizeMap(QDialog):
    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Resize map")
        self.document = document
        cells = document.cells()
        self.columns, self.rows = QSpinBox(), QSpinBox()
        for field, value in ((self.columns, len(cells[0]) if cells else 20), (self.rows, len(cells) or 14)):
            field.setRange(1, MAP_SIDE_MAX)
            field.setValue(value)
            field.valueChanged.connect(self.check)
        self.right, self.bottom = QComboBox(), QComboBox()
        self.right.addItems(["right", "left"])
        self.bottom.addItems(["bottom", "top"])
        for field in (self.right, self.bottom):
            field.currentIndexChanged.connect(self.check)
        self.note = QLabel(wordWrap=True)
        self.note.setMinimumWidth(340)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        form.addRow("Columns", self.columns)
        form.addRow("change them at the", self.right)
        form.addRow("Rows", self.rows)
        form.addRow("change them at the", self.bottom)
        form.addRow(self.note)
        form.addRow(buttons)
        self.check()

    def result_cells(self):
        return self.document.resized(self.columns.value(), self.rows.value(),
                                     self.right.currentIndex() == 1, self.bottom.currentIndex() == 1)

    def check(self):
        cells, cut = self.result_cells()
        size = nodes.value(self.document.resolved(self.document.node()), "tile_size")
        columns, rows = self.columns.value(), self.rows.value()
        node = self.document.resolved(self.document.node())
        across, down = nodes.map_size(cells, size, nodes.value(node, "repeat_x"), nodes.value(node, "repeat_y"))
        text = (f"{columns * size} x {rows * size} dots: {columns * size / SCREEN_W:.1f} x {rows * size / SCREEN_H:.1f} "
                f"screens. About {across * down * MAP_CELL_BYTES / 1024:.0f} KB of the Saturn's 1 MB of main RAM.")
        if cut:
            text += f"<br><b>It cuts off {cut} tile{'s' if cut > 1 else ''}.</b>"
        if self.right.currentIndex() or self.bottom.currentIndex():
            text += "<br>The tiles move in the scene; the other nodes stay where they are."
        self.note.setText(text)


def row(*parts):
    """Widgets side by side; None pushes the next ones to the right."""
    made = QWidget()
    layout = QHBoxLayout(made)
    layout.setContentsMargins(4, 2, 4, 2)
    layout.setSpacing(2)
    for part in parts:
        if part is None:
            layout.addStretch(1)
        else:
            layout.addWidget(part)
    return made


def camel(file):
    """A node's name for a file: assets/big-tree.png is BigTree."""
    return "".join(part[0].upper() + part[1:] for part in re.findall(r"[A-Za-z0-9]+", Path(file).stem))


class FloatBox(QDoubleSpinBox):
    """A float's: with the decimals it has, and no zeros after them."""
    def __init__(self):
        super().__init__(decimals=6)

    def textFromValue(self, value):
        text, point = super().textFromValue(value), self.locale().decimalPoint()
        return text.rstrip("0").removesuffix(point) if point in text else text


def column(bar, widget):
    """A widget with its bar over it."""
    made = QWidget()
    layout = QVBoxLayout(made)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(bar)
    layout.addWidget(widget, 1)
    return made


class Window(QMainWindow):
    def __init__(self, folder, session=None):
        """session: what opens other projects, manager.py's; None where there is only this window."""
        super().__init__()
        self.project = Project(folder)
        self.session = session
        self.leaving = False
        self.document = None
        self.copied = None          # the node to paste, from any scene: Document.copied()
        self.brush = [[0]]          # the tiles to paint with: tiles.py
        self.tileset_scale = 2      # the inspector's: it is kept from one node to another
        self.tile_editor = None     # the big one, while it is open
        self.process = None
        self.player = Player(self)  # what the inspector's Play plays
        self.player.finished.connect(lambda *_: self.play_show())
        self.played = None          # the scene, the node and the sound that it plays
        self.filling = False
        self.resize(1360, 820)

        self.viewport = Viewport(self)
        self.viewport.selected.connect(self.select)
        self.viewport.moved.connect(self.moved)
        self.viewport.painted.connect(self.painted)

        self.scenes = QListWidget()
        self.scenes.setDragEnabled(True)
        self.scenes.setToolTip("Double click: opens it. Drag it onto the scene to add it there; Ctrl snaps to 8 dots. "
                               "Or onto a script's ScenePath, in the inspector.")
        self.scenes.itemDoubleClicked.connect(lambda item: self.open(item.text()))
        self.scenes.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scenes.customContextMenuRequested.connect(self.scenes_menu)
        self.scripts = QListWidget()
        self.files = QTabWidget()
        self.files.addTab(self.scenes, "Scenes")
        self.scripts.setDragEnabled(True)
        self.scripts.setToolTip("Double click: opens it in the text editor chosen in Edit > Editor settings. "
                                "Drag it onto a node, in the Scene tree, or onto its script, in the inspector.")
        self.scripts.itemDoubleClicked.connect(lambda item: self.file_open(item.text()))
        self.scripts.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scripts.customContextMenuRequested.connect(self.scripts_menu)
        self.files.addTab(self.scripts, "Scripts")
        for files in (self.scenes, self.scripts):
            files.setIconSize(QSize(16, 16))
        self.assets = Assets(self)
        self.files.addTab(self.assets, "Assets")
        self.files.currentChanged.connect(self.files_fill)
        self.dock("Files", self.files, Qt.LeftDockWidgetArea)

        self.tree = SceneTree(self.scripts, self.assets)
        self.tree.given.connect(lambda where, file: self.guard(
            lambda: (self.script_give if file.endswith(".c") else self.asset_give)(where, file)))
        self.tree.dropped.connect(lambda *place: self.guard(lambda: self.node_dropped(*place)))
        # Once the click has ended: another scene makes the tree again.
        self.tree.opened.connect(lambda where: QTimer.singleShot(0, lambda: self.instance_open(where)))
        self.tree.chosen.connect(self.tree_selected)
        self.tree.dragged.connect(self.tree_row_show)
        self.tree.itemChanged.connect(self.tree_renamed)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        tree_dock = self.dock("Scene tree", self.tree, Qt.LeftDockWidgetArea)

        self.inspector = QScrollArea()
        self.inspector.setWidgetResizable(True)
        self.signals = QScrollArea()
        self.signals.setWidgetResizable(True)
        tabs = QTabWidget()
        tabs.addTab(self.inspector, "Inspector")
        tabs.addTab(self.signals, "Signals")
        self.dock("Node", tabs, Qt.RightDockWidgetArea).setMinimumWidth(330)

        self.log = QPlainTextEdit(readOnly=True)
        self.output = self.dock("Output", self.log, Qt.BottomDockWidgetArea)
        self.sprite_frames = SpriteFrames(self)
        self.frames_dock = self.dock("Sprite frames", self.sprite_frames, Qt.BottomDockWidgetArea)
        self.tabifyDockWidget(self.output, self.frames_dock)
        self.output.raise_()
        self.resizeDocks([self.output], [270], Qt.Vertical)
        self.actions_make()
        tree_dock.setWidget(column(self.tree_bar, self.tree))
        self.setCentralWidget(column(self.view_bar, self.viewport))
        self.files_fill()
        main, scenes = self.project.settings.get("main_scene"), self.project.scene_paths()
        if not scenes:
            raise ProjectError(f"{self.project.folder}: it has no scenes")
        self._open(main if main in scenes else scenes[0])

    def dock(self, title, widget, area):
        dock = QDockWidget(title)
        dock.setObjectName(title)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        return dock

    def actions_make(self):
        """The menus, and what is done most beside what it changes: over the tree, over the view, and Run on the right."""
        bar = self.menuBar()
        bar.setNativeMenuBar(False)         # a desktop's own menu bar has no place for Run

        def action(menu, picture, text, slot, key=None, tip=None):
            made = QAction(icon(picture), text, self)
            if key:
                made.setShortcut(QKeySequence(key))
            made.triggered.connect(lambda _=False: self.guard(slot))
            made.setToolTip(f"{tip or text}{f' ({made.shortcut().toString()})' if key else ''}")
            menu.addAction(made)
            return made

        def button(text, made=None, menu=None, picture=None, tip=""):
            """For an action, or that opens a menu. With no text, its icon alone."""
            shown = QToolButton(autoRaise=True, focusPolicy=Qt.NoFocus)
            if made:
                shown.setDefaultAction(made)
            else:
                shown.setIcon(icon(picture))
                shown.setMenu(menu)
                shown.setPopupMode(QToolButton.InstantPopup)
                shown.setToolTip(tip)
            shown.setText(text)
            shown.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if text else Qt.ToolButtonIconOnly)
            return shown

        def menu(title):
            made = bar.addMenu(title)
            made.setToolTipsVisible(True)
            return made

        scene = menu("&Scene")
        action(scene, "scene", "New scene...", self.scene_new)
        action(scene, "save", "Save", self.save, "Ctrl+S", "The scene")

        edit = menu("&Edit")
        action(edit, "undo", "Undo", lambda: self.edit(self.document.undo), "Ctrl+Z")
        action(edit, "redo", "Redo", lambda: self.edit(self.document.redo), "Ctrl+Shift+Z")
        edit.addSeparator()
        action(edit, "copy", "Copy", self.copy_start, "Ctrl+C", "The node chosen and all under it, to paste here or in another scene")
        action(edit, "paste", "Paste", self.paste, "Ctrl+V", "Beside the node chosen, or in the scene's first node if it is that one")
        action(edit, "duplicate", "Duplicate", self.duplicate_start, "Ctrl+D", "The node chosen, or the file if the Assets list was clicked last")
        action(edit, "rename", "Rename", self.rename_start, "F2",
               "Another name for the node chosen, or for the file if its list was clicked last")
        action(edit, "delete", "Delete", self.delete_start, "Del", "The node chosen, or the file if the Assets list was clicked last")
        edit.addSeparator()
        up = action(edit, "up", "Move up", lambda: self.edit(lambda: self.document.move(-1)), "Ctrl+Up",
                    "Before its sibling: drawn under it")
        down = action(edit, "down", "Move down", lambda: self.edit(lambda: self.document.move(1)), "Ctrl+Down",
                      "After its sibling: drawn over it")
        edit.addSeparator()
        action(edit, "settings", "Editor settings...", self.editor_settings_open, None,
               "Of this computer, for every project: the text editor that opens the scripts")

        self.project_menu = menu("&Project")
        self.project_menu.aboutToShow.connect(self.project_menu_fill)

        self.import_menu = menu("&Import")
        self.import_menu.aboutToShow.connect(lambda: self.assets.import_menu_fill(self.import_menu))
        self.assets.import_menu_fill(self.import_menu)          # some desktops don't open an empty one

        disc = menu("&Build")
        run = action(disc, "run", "Run", lambda: self.launch("run"), "F5", "Builds the disc and plays it in the emulator")
        build = action(disc, "build", "Build", lambda: self.launch("build"), "F7", "Builds the Saturn disc")
        disc.addSeparator()
        action(disc, "folder", "Open disc folder", self.disc_open, None, "The .cue and .iso, to copy to a SAROO or open in an emulator")

        view = menu("&View")
        for dock in self.findChildren(QDockWidget):
            view.addAction(dock.toggleViewAction())

        self.run_bar = row(button("Run", run), button("Build", build))
        bar.setCornerWidget(self.run_bar)
        self.run_bar.show()

        self.add_menu, self.instance_menu = QMenu(self), QMenu(self)
        self.add_menu.aboutToShow.connect(self.add_menu_fill)
        self.instance_menu.aboutToShow.connect(self.instance_menu_fill)
        self.tree_bar = row(button("Node", menu=self.add_menu, picture="new", tip="A new node under the one chosen"),
                            button("Scene", menu=self.instance_menu, picture="new", tip="Another scene of the project, under the node chosen"),
                            None, button("", up), button("", down))

        self.tools = {}
        group = self.tool_group = QActionGroup(self)
        group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        for name, text, key, tip in (
                ("paint", "Paint", "T", "left paints, right erases"),
                ("rect", "Rectangle", "R", "drag with the left button to fill it, with the right one to empty it"),
                ("fill", "Fill", "G", "changes the tile clicked and all like it that touch it; right empties them"),
                ("pick", "Pick", "I", "takes the tile clicked, or a block of them if dragged, to paint with")):
            made = QAction(icon(name), text, self, checkable=True)
            made.setShortcut(key)
            made.setToolTip(f"Tiles: {tip} ({key})" + ("" if name == "pick" else ". Ctrl+click or Ctrl+drag picks tiles"))
            made.toggled.connect(self.tool_toggled)
            group.addAction(made)
            self.tools[name] = made
        self.addActions(list(self.tools.values()))      # their keys work though their buttons are hidden
        self.scene_label = QLabel()
        self.tile_bar = row(QLabel("Tiles:"), *(button(made.text(), made) for made in self.tools.values()))
        self.view_bar = row(self.scene_label, None, self.tile_bar)
        self.view_bar.setMinimumHeight(self.view_bar.sizeHint().height())      # the view stays put as they come and go

    def tile_bar_show(self):
        """The tile tools, for as long as there is a TileMap to use them on."""
        self.tile_bar.setVisible(self.tool() is not None or
                                 self.document.resolved(self.document.node())["type"] == "TileMap")

    # The tile tools

    def tool(self):
        """paint, rect, fill, pick, or None."""
        return next((name for name, action in self.tools.items() if action.isChecked()), None)

    def tool_off(self):
        for action in self.tools.values():
            action.setChecked(False)

    def tool_toggled(self, on):
        if self.document is not None:
            self.tile_bar_show()
        for view in self.views():
            view.drag = None
            view.update()
        if not on or self.document is None or self.document.resolved(self.document.node())["type"] == "TileMap":
            return
        maps = []

        def walk(node, where):
            if node.get("type") == "TileMap":
                maps.append(where)
            for i, child in enumerate(node.get("children", [])):
                walk(child, where + (i,))
        walk(self.document.scene["root"], ())
        if len(maps) == 1:
            self.select(maps[0])
        else:
            self.statusBar().showMessage("Choose which TileMap to change in the scene tree" if maps
                                         else "This scene has no TileMap: add one with + Node")

    @property
    def tile(self):
        """The brush's first tile; set, the only one."""
        return next(tile for row in self.brush for tile in row if tile >= 0)

    @tile.setter
    def tile(self, tile):
        self.brush = [[tile]]

    def views(self):
        return [self.viewport, *([self.tile_editor.view] if self.tile_editor else [])]

    def brush_choose(self, brush):
        self.brush = brush
        if "cells" in self.fields:
            self.fields["cells"].update()
        if self.tile_editor:
            self.tile_editor.palette_.update()
        for view in self.views():
            view.update()

    def solid_set(self, tiles):
        self.set_prop("solid_tiles", tiles)
        node = self.document.resolved(self.document.node())
        self.fields["cells"].show_node(node)
        if self.tile_editor:
            self.tile_editor.show_node()

    def painted(self):
        self.update_title()
        self.map_size_show()
        if self.tile_editor:
            self.tile_editor.show_node()
        self.viewport.update()

    def tiles_expand(self):
        """The big tile editor, until it is closed."""
        off = self.tool() is None
        if off:
            self.tools["paint"].setChecked(True)
        self.tool_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.Exclusive)      # there, always one
        self.tile_editor = TileEditor(self)
        try:
            self.tile_editor.exec()
        finally:
            self.tile_editor.deleteLater()
            self.tile_editor = None
            self.tool_group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
            if off:
                self.tool_off()
            self.document.end_group()
            self.viewport.update()

    def map_size_show(self):
        if "map_size" in self.fields:
            cells = self.document.cells()
            self.fields["map_size"].setText(f"{len(cells[0]) if cells else 0} x {len(cells)} tiles - Resize...")

    def map_resize(self, parent=None):
        dialog = ResizeMap(self.document, parent or self)
        if dialog.exec() == QDialog.Accepted:
            cells, _ = dialog.result_cells()
            if cells != self.document.cells():
                self.edit(lambda: self.document.set_prop("cells", cells))

    def map_from_picture(self):
        """The tileset as it is, for a background drawn as one picture."""
        node = self.document.resolved(self.document.node())
        size, picture = nodes.value(node, "tile_size"), self.viewport.pixmap(nodes.value(node, "tileset"))
        columns, rows = picture.width() // size, picture.height() // size
        if not columns or not rows:
            raise ProjectError("Choose its tileset first: the picture to fill it with")
        if max(columns, rows) > MAP_SIDE_MAX:
            raise ProjectError(f"The picture is {columns} x {rows} tiles, and a map has up to {MAP_SIDE_MAX} on a side")
        cells = [[row * columns + column for column in range(columns)] for row in range(rows)]
        if any(tile >= 0 for row in self.document.cells() for tile in row) and QMessageBox.question(
                self, "Saturnadot", f"Replace the tiles that {node['name']} has now?") != QMessageBox.Yes:
            return
        self.edit(lambda: self.document.set_props({"cells": cells, "repeat_x": True, "repeat_y": True}))

    def band_put(self, i, part, v, key):
        """A band's start (part 0), speed (1) or autoscroll (2), from the inspector or the view."""
        node = self.document.resolved(self.document.node())
        rows = nodes.bands(node)
        if rows[i][part] == v:
            return
        rows[i][part] = v
        self.document.set_prop("bands", nodes.bands_value(nodes.value(node, "bands")["direction"], rows), key)
        self.fields["bands"].show_places()
        self.viewport.update()
        self.update_title()

    def scene_drop(self, path, spot, snap=1):
        self.drop_at(path, spot, snap, lambda place: self.document.add_instance(path, place))

    def picture_drop(self, path, spot, snap=1):
        """A new Sprite2D with it, its centre there."""
        self.name_commit()
        self.drop_at(path, spot, snap, lambda place: self.document.add(
            {"name": camel(path), "type": "Sprite2D", "props": {**place, "texture": path, **self.frame_size(path)}}))

    def drop_at(self, path, spot, snap, add):
        document = self.document
        before, document.selected = document.selected, document.place_for(path)
        x, y = document.position(document.selected)
        try:
            add({"x": round(spot.x() / snap) * snap - int(x // 1), "y": round(spot.y() / snap) * snap - int(y // 1)})
        except ProjectError:
            document.selected = before
            raise
        self.refresh()

    def guard(self, slot):
        try:
            slot()
        except (ProjectError, OSError) as e:
            QMessageBox.warning(self.tile_editor or self, "Saturnadot", str(e))

    # Projects

    def project_menu_fill(self):
        menu, session = self.project_menu, self.session
        menu.clear()
        menu.addAction(icon("settings"), "Project settings...", lambda: self.guard(self.settings_open)).setToolTip(
            "The game's title, main scene, background and input actions")
        menu.addAction(icon("folder"), "Open this project's folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.project.folder))))
        if not session:
            return
        menu.addSeparator()
        menu.addAction("New project...", lambda: session.new(self))
        menu.addAction("Open project...", lambda: session.browse(self))
        others = [f for f in session.projects.folders if f != self.project.folder and project_title(f)]
        if others:
            menu.addSection("Recent")
        for folder in others[:8]:
            action = menu.addAction(project_title(folder).replace("&", "&&"),
                                    lambda f=folder: session.guard(lambda: session.open(f), self))
            action.setToolTip(str(folder))
        menu.addSeparator()
        menu.addAction("Project manager", lambda: session.guard(session.manage, self))

    def editor_settings_open(self):
        dialog = EditorSettings(self)
        if dialog.exec() == QDialog.Accepted:
            dialog.save()
        dialog.deleteLater()

    def settings_open(self):
        dialog = ProjectSettings(self.project, self)
        if dialog.exec() == QDialog.Accepted:
            self.settings_apply(dialog.changed())

    def settings_apply(self, values):
        if not values:
            return
        before = self.project.settings.get("input", {})
        self.project.settings_change(values)
        self.viewport.update()
        self.update_title()
        self.log.appendPlainText(f"Project settings saved: {', '.join(values)}")
        now = {name.upper() for name in self.project.settings.get("input", {})}
        for name in before:
            if name.upper() in now:
                continue
            for path in self.project.scripts:
                text = (self.project.folder / path).read_text(encoding="utf-8", errors="replace")
                if re.search(rf"\bACTION_{re.escape(name.upper())}\b", text):
                    self.log.appendPlainText(f"There is no action {name} now, but {path} uses ACTION_{name.upper()}: "
                                             "change it there too")

    def may_leave_project(self):
        if self.process is not None:
            raise ProjectError("The build or the game is still running: wait for it, or close the emulator, first")
        return self.may_leave()

    # Files

    def files_fill(self, *_):
        for files, paths in ((self.scenes, self.project.scene_paths()), (self.scripts, list(self.project.scripts))):
            if paths != [files.item(i).text() for i in range(files.count())]:
                files.clear()
                files.addItems(paths)
                for i in range(files.count()):
                    files.item(i).setIcon(icon("scene" if files is self.scenes else "script"))
        self.assets.fill()

    def file_open(self, path):
        if path in self.project.scripts:
            self.guard(lambda: script_open(self.project.folder / path))
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.project.folder / path)))

    def scripts_menu(self, point):
        item = self.scripts.itemAt(point)
        if item:
            path, menu = item.text(), QMenu(self)
            menu.addAction("Open", lambda: self.file_open(path))
            menu.addAction("Rename...", lambda: self.guard(lambda: self.file_rename(path)))
            menu.exec(self.scripts.mapToGlobal(point))

    def files_free(self):
        if self.process is not None:
            raise ProjectError("The build or the game is still running: wait for it, or close the emulator, first")

    def file_rename(self, path):
        self.files_free()
        name, ok = QInputDialog.getText(self, "Rename", f"New name for {path}:", text=Path(path).stem)
        if not ok:
            return
        self.name_commit()
        new, changed = self.project.rename_file(path, name)
        if new == path:
            return
        self.file_renamed(path, new)
        self.refresh()
        for files in (self.scenes, self.scripts):
            for item in files.findItems(new, Qt.MatchExactly):
                files.setCurrentItem(item)
        self.assets.select(new)
        self.log.appendPlainText(f"{path} is now {new}" + (f"; changed too: {', '.join(changed)}" if changed else ""))

    def file_renamed(self, old, new):
        """What isn't in the files knows it too: the open scene, and the node copied."""
        self.document.file_renamed(old, new)
        if self.copied:
            scene_renamed(self.copied, old, new)

    def scenes_menu(self, point):
        menu = QMenu(self)
        menu.addAction("New scene...", lambda: self.guard(self.scene_new))
        item = self.scenes.itemAt(point)
        if item:
            menu.addAction("Make it the main scene", lambda: self.guard(lambda: self.main_scene(item.text())))
            menu.addAction("Rename...", lambda: self.guard(lambda: self.file_rename(item.text())))
        menu.exec(self.scenes.mapToGlobal(point))

    def scene_new(self):
        name, ok = QInputDialog.getText(self, "New scene", "Name:")
        name = "".join(c if c.isalnum() or c == "_" else "_" for c in name.strip().lower())
        if not ok or not name:
            return
        path = f"scenes/{name}.scene"
        if (self.project.folder / path).exists():
            raise ProjectError(f"{path} exists already")
        self.project.save_scene(path, {"root": {"name": name.capitalize(), "type": "Node2D"}, "connections": []})
        self.files_fill()
        self.open(path)

    def main_scene(self, path):
        self.project.settings["main_scene"] = path
        self.project.save_settings()
        self.log.appendPlainText(f"{path} is the main scene")

    def may_leave(self):
        if self.document is not None:
            self.name_commit()
        if self.document is None or not self.document.dirty:
            return True
        answer = QMessageBox.question(self, "Saturnadot", f"Save {self.document.path}?",
                                      QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if answer == QMessageBox.Save:
            self.save()
        return answer != QMessageBox.Cancel

    def open(self, path):
        if self.may_leave():
            self.guard(lambda: self._open(path))

    def _open(self, path):
        self.document = Document(self.project, path)
        self.tool_off()
        self.refresh()

    def save(self):
        self.name_commit()
        self.document.save()
        self.update_title()

    def closeEvent(self, event):
        if self.leaving or self.may_leave():
            self.player.stop()
            event.accept()
        else:
            event.ignore()

    # What is shown

    def edit(self, change):
        self.name_commit()
        change()
        self.refresh()

    def refresh(self):
        self.project.reload_scripts()
        self.files_fill()
        self.tree_fill()
        self.inspector_fill()
        self.signals_fill()
        self.viewport.update()
        self.update_title()
        if self.tile_editor:
            self.tile_editor.show_node()

    def update_title(self):
        self.scene_label.setText(f"{self.document.path}{' *' if self.document.dirty else ''}")
        self.setWindowTitle(f"{'*' if self.document.dirty else ''}{self.document.path} - "
                            f"{self.project.settings.get('title', self.project.name)} - Saturnadot")

    def tree_fill(self):
        self.filling = True
        self.tree.clear()

        def add(node, where, parent):
            kind = node.get("type") or node["instance"].rsplit("/", 1)[-1]
            item = QTreeWidgetItem(parent, [node["name"]])
            item.setData(0, Qt.UserRole, where)
            item.setIcon(0, icon(self.document.resolved(node)["type"]))
            item.setToolTip(0, kind + (f"\n{node['script']}" if node.get("script") else ""))
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            if "instance" in node:
                item.setForeground(0, QColor("#e0a040"))
                item.setIcon(OPEN, icon("scene"))
                item.setToolTip(OPEN, f"Open {node['instance']}")
            for i, child in enumerate(node.get("children", [])):
                add(child, where + (i,), item)
            if where == self.document.selected:
                self.tree.setCurrentItem(item)

        add(self.document.scene["root"], (), self.tree)
        self.tree.expandAll()
        self.filling = False

    def instance_open(self, where):
        """The scene that a node is an instance of."""
        self.open(self.document.node(where)["instance"])

    def tree_selected(self, where):
        if not self.filling:
            self.select(where)

    def tree_row_show(self):
        """The tree's row is the node chosen's."""
        self.filling = True
        item = self.tree.topLevelItem(0)
        for i in self.document.selected:
            item = item.child(i)
        self.tree.setCurrentItem(item)
        self.filling = False

    def tree_renamed(self, item, _):
        if not self.filling:
            self.document.selected = tuple(item.data(0, Qt.UserRole))
            self.rename(item.text(0))

    def tree_menu(self, point):
        item = self.tree.itemAt(point)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        menu = QMenu(self)
        if "instance" in self.document.node():
            menu.addAction(icon("scene"), "Open scene", lambda: self.instance_open(self.document.selected)).setToolTip(
                self.document.node()["instance"])
            menu.addSeparator()
        menu.addAction("Rename", self.node_rename_start)
        menu.addAction("Duplicate", lambda: self.guard(lambda: self.edit(self.document.duplicate)))
        menu.addAction("Copy", lambda: self.guard(self.node_copy))
        for text, inside in (("Paste beside", False), ("Paste inside", True)):
            made = menu.addAction(text, lambda inside=inside: self.guard(lambda: self.paste(inside)))
            made.setEnabled(self.copied is not None and (inside or bool(self.document.selected)))
        menu.addAction("Delete", lambda: self.guard(lambda: self.edit(self.document.delete)))
        menu.addSeparator()
        problem = self.document.branch_problem()
        save = menu.addAction("Save as scene...", lambda: self.guard(self.branch_save))
        save.setEnabled(problem is None)
        save.setToolTip(problem or "The node and all under it, in a scene file to use again: an instance of it stays here")
        menu.setToolTipsVisible(True)
        menu.exec(self.tree.viewport().mapToGlobal(point))

    def branch_save(self):
        self.name_commit()
        name = self.document.node()["name"]
        name, ok = QInputDialog.getText(self, "Save as scene", f"{name} and all under it. The new scene's name:",
                                        text=plain_name(name))
        if not ok:
            return
        path = self.document.save_branch(name)
        self.refresh()
        self.files_fill()
        for item in self.scenes.findItems(path, Qt.MatchExactly):
            self.scenes.setCurrentItem(item)
        self.log.appendPlainText(f"{path} is a new scene, and {self.document.name_path(self.document.selected)} is an "
                                 f"instance of it now. Save {self.document.path} too, to keep it so")

    def asset_chosen(self):
        """Whether the list of assets was clicked last: Delete, Duplicate and Rename are for its file then."""
        return self.assets.tree.hasFocus() and self.assets.current() is not None

    def delete_start(self):
        if self.asset_chosen():
            return self.assets.delete(self.assets.current())
        self.edit(self.document.delete)

    def duplicate_start(self):
        if self.asset_chosen():
            if self.assets.is_folder(self.assets.current()):
                raise ProjectError("Only files are duplicated, not folders")
            return self.assets.duplicate(self.assets.current())
        self.edit(self.document.duplicate)

    def copy_start(self):
        if self.asset_chosen():
            raise ProjectError("Copy is for the scene's nodes: click one first. For a file there is Duplicate")
        self.node_copy()

    def node_copy(self):
        self.name_commit()
        self.copied = self.document.copied()
        self.statusBar().showMessage(f"{self.copied['root']['name']} copied: open any scene and paste it", 5000)

    def paste(self, inside=False):
        if self.copied is None:
            raise ProjectError("Nothing is copied yet: choose a node and press Ctrl+C")
        notes = []
        self.edit(lambda: notes.extend(self.document.paste(self.copied, inside or not self.document.selected)))
        for note in notes:
            self.log.appendPlainText(f"{self.document.name_path(self.document.selected)} pasted: {note}")

    def rename_start(self):
        for files in (self.scenes, self.scripts):
            if files.hasFocus() and files.currentItem():
                return self.file_rename(files.currentItem().text())
        if self.asset_chosen():
            return self.assets.rename(self.assets.current())
        self.node_rename_start()

    def node_rename_start(self):
        self.tree.setFocus()
        self.tree.editItem(self.tree.currentItem())

    def scripts_with(self, name):
        """The scripts that may look for a node of that name: one that isn't where they say stops the game."""
        return [path for path in self.project.scripts if re.search(
            rf'"(?:[^"\n]*/)?{re.escape(name)}(?:/[^"\n]*)?"',
            (self.project.folder / path).read_text(encoding="utf-8", errors="replace"))]

    def node_dropped(self, source, parent, number):
        document = self.document
        self.name_commit()
        old, before = document.node(source)["name"], document.name_path(source)
        if not document.put(source, parent, number):
            return
        now = document.name_path(document.selected)
        self.refresh()
        if now != before:
            for path in self.scripts_with(old):
                self.log.appendPlainText(f'{before} is now {now}, but {path} has "{old}" in it: change its path there too '
                                         "if it means this node")

    def rename(self, name):
        old = self.document.node()["name"]
        self.document.rename(name)
        new = self.document.node()["name"]
        if new != old:
            for path in self.scripts_with(old):
                self.log.appendPlainText(f'{old} is now {new}, but {path} has "{old}" in it: change it there too '
                                         "if it means this node")
        # The tree and the inspector can't be made again inside their own signals.
        QTimer.singleShot(0, self.refresh)

    def name_commit(self):
        """Takes the name typed in the inspector, if there is one not taken yet."""
        field = self.fields.get("name")
        if field is not None and field.isModified():
            field.setModified(False)
            self.rename(field.text())

    def select(self, where):
        if where == self.document.selected:
            return
        self.name_commit()
        self.document.selected = where
        self.document.end_group()
        self.tree_row_show()
        self.inspector_fill()
        self.signals_fill()
        self.viewport.update()
        if self.document.resolved(self.document.node())["type"] == "AnimatedSprite2D":
            self.frames_dock.raise_()

    def moved(self):
        self.update_title()
        node = self.document.resolved(self.document.node())
        self.filling = True
        for name in ("x", "y"):
            self.fields[name].setValue(float(nodes.value(node, name)))
        self.filling = False

    def add_menu_fill(self):
        self.add_menu.clear()
        for name in nodes.TYPES:
            self.add_menu.addAction(icon(name), name, lambda n=name: self.guard(
                lambda: self.edit(lambda: self.document.add_type(n))))

    def instance_menu_fill(self):
        self.instance_menu.clear()
        for path in self.project.scene_paths():
            if path != self.document.path:
                self.instance_menu.addAction(icon("scene"), path, lambda p=path: self.guard(
                    lambda: self.edit(lambda: self.document.add_instance(p))))

    # The inspector

    def set_prop(self, name, value):
        if self.filling:
            return
        self.document.set_prop(name, value, ("prop", name))
        node = self.document.resolved(self.document.node())
        if node["type"] == "Camera2D":
            self.camera_limits_show(node)
        self.viewport.update()
        self.update_title()
        self.sprite_frames_show()

    def set_export(self, name, value):
        if not self.filling:
            self.document.set_export(name, value, ("export", name))
            self.update_title()

    def inspector_fill(self):
        self.tile_bar_show()
        self.filling = True
        self.fields = {}
        node = self.document.resolved(self.document.node())
        if self.played != self.sound_shown():
            self.player.stop()
        panel = QWidget()
        form = QFormLayout(panel)
        own = self.document.node()
        title = f"<b>{node['type']}</b>"
        if "instance" in own:
            title += f"<br>instance of {own['instance']}"
        picture = QLabel()
        picture.setPixmap(icon(node["type"]).pixmap(24, 24))
        head = row(picture, QLabel(title), None)
        head.layout().setSpacing(8)
        form.addRow(head)
        if "instance" in own:
            button = self.fields["open_scene"] = QPushButton(icon("scene"), "Open scene")
            button.setToolTip(f"{own['instance']}: what changes there, changes in all its instances")
            button.clicked.connect(lambda: QTimer.singleShot(0, lambda: self.instance_open(self.document.selected)))
            form.addRow(button)
        field = self.fields["name"] = QLineEdit(node["name"])
        field.setToolTip("What scripts and signals call this node")
        field.editingFinished.connect(self.name_commit)
        form.addRow("name", field)
        for name, schema in nodes.properties(node["type"]).items():
            value = nodes.value(node, name)
            if schema["kind"] == "tiles":
                continue                    # the palette sets them
            if schema["kind"] == "cells":
                palette = Palette(self, self.tileset_scale)
                palette.show_node(node)
                self.fields[name] = palette
                palette.zoomed.connect(lambda *_, palette=palette: setattr(self, "tileset_scale", palette.scale))
                form.addRow(PaletteView(palette))
                big = self.fields["expand"] = QPushButton("Expand...")
                big.setToolTip("The tileset and the map in a big window of their own")
                # Once the click has ended: what is done there fills the inspector again, this button included.
                big.clicked.connect(lambda: QTimer.singleShot(0, self.tiles_expand))
                form.addRow("", big)
                self.fields["map_size"] = QPushButton()
                self.fields["map_size"].clicked.connect(lambda: self.guard(self.map_resize))
                form.addRow("size", self.fields["map_size"])
                whole = QPushButton("Fill with the whole picture")
                whole.setToolTip("Puts every tile in its place: for a background that is one picture. It repeats on every side: see repeat_x and repeat_y.")
                whole.clicked.connect(lambda: self.guard(self.map_from_picture))
                form.addRow("", whole)
                self.map_size_show()
                continue
            if schema["kind"] == "bands":
                self.fields[name] = Bands(self, node)
                form.addRow(name, self.fields[name])
                if value and not node.get("children"):
                    # The bands' own are in their place; with nodes under it, they are still those nodes'.
                    for whole in nodes.band_speed(value["direction"]):
                        self.fields[whole].setEnabled(False)
                        self.fields[whole].setToolTip("Each band has its own, below")
                continue
            field = self.field(name, schema, value, self.set_prop)
            field.setToolTip(schema["doc"])
            if schema["kind"] in ("image", "wav"):
                field.setToolTip(f"{schema['doc']}\nClick to choose it, or drag it here from the Assets list".strip())
            self.fields[name] = field
            form.addRow(name, field)
            if schema["kind"] == "wav":
                play = self.fields["play"] = QPushButton()
                play.setToolTip("Plays it here, about as loud as its volume says, and with loop, until it is stopped")
                play.setEnabled(bool(value) and (self.project.folder / value).is_file())
                play.clicked.connect(lambda: self.guard(self.sound_play))
                form.addRow("", play)
                self.play_show()
            if schema.get("optional") and value:
                none = QPushButton("Take the picture off")
                none.clicked.connect(lambda _=False, name=name: self.set_and_show(name, ""))
                form.addRow("", none)
        if node["type"] == "Camera2D":
            self.camera_limits_show(node)
        self.script_rows(form, node, own)
        self.inspector.setWidget(panel)
        self.filling = False
        self.sprite_frames_show()

    def sound_shown(self):
        """The scene, the node chosen and its sound."""
        node = self.document.resolved(self.document.node())
        return self.document.path, self.document.selected, node.get("props", {}).get("sound")

    def sound_play(self):
        """Plays the node's sound, or stops it."""
        if self.player.playing():
            return self.player.stop()
        node = self.document.resolved(self.document.node())
        path = self.project.folder / nodes.value(node, "sound")
        if not path.is_file():
            raise ProjectError(f"{nodes.value(node, 'sound')} isn't there")
        full = 128 if is_music(path) else 255       # as the game: music is at its loudest from 128
        self.played = self.sound_shown()
        self.player.play(path, "-volume", min(100, round(nodes.value(node, "volume") * 100 / full)),
                         "-loop", 0 if nodes.value(node, "loop") else 1)
        self.play_show()

    def play_show(self):
        button = self.fields.get("play")
        if button is not None:
            playing = self.player.playing()
            button.setText("Stop" if playing else "Play")
            button.setIcon(icon("stop" if playing else "run"))

    def sprite_frames_show(self):
        document = self.document
        self.sprite_frames.show_node(document.resolved(document.node()), (document.path, document.selected))

    def sprite_changed(self):
        """The Sprite frames panel changed the node."""
        self.inspector_fill()
        self.viewport.update()
        self.update_title()

    def animation_used(self, name, what):
        """An animation went or has another name: says which scripts play it."""
        for path in self.project.scripts:
            text = (self.project.folder / path).read_text(encoding="utf-8", errors="replace")
            if f'"{name}"' in text and "sprite_play" in text:
                self.log.appendPlainText(f'The animation {name} {what}, but {path} has "{name}" in it: change it there '
                                         "too if it plays this one")
                self.statusBar().showMessage(f'{path} has "{name}" in it: see Output', 10000)

    def field(self, name, schema, value, change):
        kind = schema["kind"]
        if kind in ("int", "fixed"):
            field = QSpinBox() if kind == "int" else QDoubleSpinBox(decimals=3)
            field.setRange(schema.get("min", -32768 if kind == "fixed" else -2**31),
                           schema.get("max", 32767 if kind == "fixed" else 2**31 - 1))
            field.setSingleStep(schema.get("step", 1))
            field.setValue(value if kind == "int" else float(value))
            field.valueChanged.connect(lambda v: change(name, int(v) if v == int(v) else v))
        elif kind == "float":
            field = FloatBox()
            field.setRange(-1e9, 1e9)
            field.setSingleStep(.1)
            field.setValue(float(value))
            field.valueChanged.connect(lambda v: change(name, v))
        elif kind == "bool":
            field = QCheckBox(checked=value)
            field.toggled.connect(lambda v: change(name, v))
        elif kind == "enum":
            field = QComboBox()
            field.addItems([str(v) for v in schema["values"]])
            field.setCurrentIndex(schema["values"].index(value))
            field.currentIndexChanged.connect(lambda i: self.set_and_show(name, schema["values"][i]))
        elif kind == "color":
            field = QPushButton(" ".join(map(str, value)))
            field.setStyleSheet(f"background: {qcolor(value).name()}; color: "
                                f"{'black' if sum(value) > 46 else 'white'}")
            field.clicked.connect(lambda: self.color_choose(name, value))
        elif kind in ("image", "wav"):
            field = FileField(value or "(choose)", self.assets, kind, lambda path: self.guard(
                lambda: self.file_give(name, kind, self.project.folder / path)))
            field.clicked.connect(lambda: self.guard(lambda: self.file_choose(name, kind)))
        elif kind == "animations":
            field = QPushButton(", ".join(value) or "(none)")
            field.clicked.connect(self.frames_open)
        else:
            field = QLineEdit(value)
            field.textEdited.connect(lambda v: change(name, v))
        return field

    def frames_open(self):
        self.frames_dock.show()
        self.frames_dock.raise_()

    def set_and_show(self, name, value):
        if not self.filling:
            self.set_prop(name, value)
            QTimer.singleShot(0, self.inspector_fill)

    def color_choose(self, name, value):
        chosen = QColorDialog.getColor(qcolor(value), self)
        if chosen.isValid():
            self.set_and_show(name, [chosen.red() >> 3, chosen.green() >> 3, chosen.blue() >> 3])

    def file_choose(self, name, kind):
        path, _ = QFileDialog.getOpenFileName(self, name, str(self.project.folder / "assets"),
                                              "PNG (*.png)" if kind == "image" else SOUND_FILES)
        if path:
            self.file_give(name, kind, path)

    def file_give(self, name, kind, path):
        path = self.file_fit(kind, path)
        if path:
            self.set_and_show(name, path)

    def file_fit(self, kind, path):
        """The file as the scenes have it, once it is in the project and the Saturn can use it; None if that was cancelled."""
        if not Path(path).resolve().is_relative_to(self.project.folder) or (
                kind == "wav" and not sound_fits(path) and not is_music(path)):
            added = self.assets.add([path], "assets")       # from outside the project, or to convert
            return added[0] if added else None
        return Path(path).resolve().relative_to(self.project.folder).as_posix()

    def camera_limits_show(self, node):
        """limit_to_map takes the place of the four: they show where it stops."""
        for side, limit in zip(("left", "top", "right", "bottom"), self.viewport.camera_limits(node)):
            field = self.fields[f"limit_{side}"]
            field.setEnabled(not nodes.value(node, "limit_to_map"))
            field.blockSignals(True)
            field.setValue(limit)
            field.blockSignals(False)

    def script_rows(self, form, node, own):
        script = node.get("script")
        if "instance" in own:
            form.addRow("script", QLabel(script or "(none)"))
        else:
            box = self.fields["script"] = DropField(self.scripts, lambda text: self.statusBar().showMessage(text, 2000))
            box.setToolTip("What the node does. Choose it, or drag it here from the Scripts list")
            box.addItems(["(none)", *self.project.scripts])
            box.setCurrentText(script or "(none)")
            box.activated.connect(lambda i: self.edit_later(
                lambda: self.document.set_script(box.itemText(i) if i else None)))
            form.addRow("script", box)
        buttons = QWidget()
        row = QHBoxLayout(buttons)
        row.setContentsMargins(0, 0, 0, 0)
        if script:
            button = QPushButton("Open script")
            button.setToolTip("In the text editor chosen in Edit > Editor settings")
            button.clicked.connect(lambda: self.file_open(script))
            row.addWidget(button)
        elif "instance" not in own:
            button = QPushButton("New script")
            button.clicked.connect(lambda: self.guard(self.script_new))
            row.addWidget(button)
        form.addRow(buttons)
        info = self.project.scripts.get(script)
        for export in info.exports if info else []:
            value = node.get("exports", {}).get(export["name"])
            if export["kind"] == "node":
                form.addRow(export["name"], self.node_choice(export["name"], value, own))
                continue
            if export["kind"] == "scene":
                form.addRow(export["name"], self.scene_choice(export["name"], value or export["text"]))
                continue
            if export["kind"] == "string":      # kept as {"text": ...}: a str alone is a node's path, or a scene's
                value = value["text"] if isinstance(value, dict) else export["text"]
                field = self.fields[f"export.{export['name']}"] = self.field(
                    export["name"], {"kind": "string"}, value, lambda name, text: self.set_export(name, {"text": text}))
                field.setToolTip(f"The script's own: {export['text']}")
                form.addRow(export["name"], field)
                continue
            if isinstance(value, (dict, str)):  # the script had another type for it
                value = None
            if value is None and export["kind"] == "bool":
                value = export["text"] == "true"
            if value is None:
                try:
                    value = float(export["text"].rstrip("fF"))
                except ValueError:
                    value = 0       # an expression: the compiler knows it, the inspector doesn't
            value = int(value) if export["kind"] == "int" else bool(value) if export["kind"] == "bool" else value
            field = self.fields[f"export.{export['name']}"] = self.field(export["name"], {"kind": export["kind"]}, value, self.set_export)
            field.setToolTip(f"The script's own: {export['text']}")
            form.addRow(export["name"], field)

    def scene_choice(self, name, value):
        """The list of the project's scenes, for a script's EXPORT(ScenePath, ...)."""
        field = self.fields[f"export.{name}"] = DropField(self.scenes, lambda text: self.statusBar().showMessage(text, 2000))
        field.setToolTip("The script's own: a scene of the project. Choose it, or drag it here from the Scenes list")
        paths = self.project.scene_paths()
        field.addItems(paths if value in paths else [value, *paths])       # one that is gone is shown too
        field.setCurrentIndex(field.findText(value))
        field.currentTextChanged.connect(lambda path: self.set_export(name, path))
        return field

    def node_choice(self, name, value, own):
        """The list of the scene's nodes, for a script's EXPORT(Node *, ...)."""
        if value and name not in own.get("exports", {}):
            value = join(self.document.name_path(self.document.selected), value)    # the instance's own, inside it
        field = self.fields[f"export.{name}"] = NodeField(self.tree, lambda text: self.statusBar().showMessage(text, 2000))
        field.setToolTip("The script's own: a node of this scene. Choose it, or drag it here from the Scene tree")
        paths = self.document.node_paths()
        field.addItem("(none)", "")
        for path in paths:
            field.addItem(path if path != "." else f". ({self.document.scene['root']['name']})", path)
        if value and value not in paths:
            field.addItem(value, value)         # inside an instance
        field.setCurrentIndex(field.findData(value or ""))
        field.currentIndexChanged.connect(lambda i: self.set_export(name, field.itemData(i)))
        return field

    def edit_later(self, change):
        QTimer.singleShot(0, lambda: self.guard(lambda: self.edit(change)))

    def script_give(self, where, script):
        self.select(where)
        if self.document.node().get("script") != script:       # the one it has keeps its values
            self.edit(lambda: self.document.set_script(script))

    def asset_give(self, where, file):
        """To a node that has a picture or a sound, as its own; in any other, a new Sprite2D or AudioPlayer with it."""
        self.select(where)
        kind = "image" if file.lower().endswith(".png") else "wav"
        file = self.file_fit(kind, self.project.folder / file)
        if not file:
            return
        node = self.document.resolved(self.document.node())
        takes = next((name for name, schema in nodes.properties(node["type"]).items() if schema["kind"] == kind), None)
        if takes is None:
            name = camel(file)
            new = ({"name": name, "type": "Sprite2D", "props": {"texture": file, **self.frame_size(file)}} if kind == "image" else
                   {"name": name + "Sound", "type": "AudioPlayer", "props": {"sound": file}})
            self.edit(lambda: self.document.add(new))
        elif nodes.value(node, takes) != file:
            size = self.frame_size(file, node) if node["type"] in SPRITES else {}
            self.edit(lambda: self.document.set_props({takes: file, **size}))

    def frame_size(self, file, node=None):
        """The sprite's properties for its frames to be right in another picture: as they are if it is cut whole in them, else all
        of it, if a sprite can be that large."""
        picture = QPixmap(str(self.project.folder / file))
        w, h = picture.width(), picture.height()
        if node and nodes.value(node, "texture") and not w % nodes.value(node, "frame_w") and not h % nodes.value(node, "frame_h"):
            return {}
        if w and not w % 8 and w <= nodes.SPRITE["frame_w"]["max"] and h <= nodes.SPRITE["frame_h"]["max"]:
            return {"frame_w": w, "frame_h": h, "frame": 0}
        self.log.appendPlainText(f"{file} is {w}x{h}, and a sprite's frame is a multiple of 8 wide, up to "
                                 f"{nodes.SPRITE['frame_w']['max']}x{nodes.SPRITE['frame_h']['max']}: set its frame_w and frame_h")
        return {}

    def script_new(self):
        name, ok = QInputDialog.getText(self, "New script", "Name:", text=self.document.node()["name"].lower())
        name = "".join(c if c.isalnum() and c.isascii() or c == "_" else "_" for c in name.strip().lower())
        if not ok or not name:
            return
        name = "_" + name if name[0].isdigit() else name
        path = f"scripts/{name}.c"
        if (self.project.folder / path).exists():
            raise ProjectError(f"{path} exists already")
        kind = "".join(part.capitalize() for part in name.split("_"))
        (self.project.folder / path).write_text(SCRIPT.format(name=name, kind=kind))
        self.project.reload_scripts()
        self.edit(lambda: self.document.set_script(path))

    # Signals

    def signals_fill(self):
        panel = QWidget()
        column = QVBoxLayout(panel)
        here = self.document.name_path(self.document.selected)
        column.addWidget(QLabel(f"From <b>{here}</b>:"))
        for c in self.document.scene["connections"]:
            if c["from"] != here:
                continue
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{c['signal']} → {c['to']}: {c['method']}()"), 1)
            button = QToolButton(text="✕")
            button.clicked.connect(lambda _=False, c=c: self.edit_later(lambda: self.disconnect_(c)))
            row.addWidget(button)
            column.addLayout(row)
        form = QFormLayout()
        signal, to, method = QComboBox(), QComboBox(), QComboBox(editable=True)
        node = self.document.resolved(self.document.node())
        info = self.project.scripts.get(node.get("script"))
        own = {"Area2D": nodes.SIGNALS[:4], "Timer": ["timeout"], "AnimatedSprite2D": ["animation_finished"]}
        signal.addItems([*(info.signals if info else []), *own.get(node["type"], [])])
        to.addItems(self.document.node_paths())

        def methods(*_):
            method.clear()
            info = self.project.scripts.get(self.script_at(to.currentText()))
            method.addItems(sorted(info.functions) if info else [])
            method.setCurrentText("")
        to.currentIndexChanged.connect(methods)
        methods()
        form.addRow("signal", signal)
        form.addRow("to", to)
        form.addRow("function", method)
        column.addLayout(form)
        button = QPushButton("Connect")
        button.setEnabled(signal.count() > 0)
        button.clicked.connect(lambda: self.edit_later(
            lambda: self.connect_(here, signal.currentText(), to.currentText(), method.currentText().strip())))
        column.addWidget(button)
        column.addWidget(QLabel("The function is in the script of the node it goes to.\nWith a new name, it is added there."))
        column.addStretch(1)
        self.signals.setWidget(panel)

    def script_at(self, path):
        """The script of the node at a path from the root, its instance's included."""
        node = self.document.scene["root"]
        for name in path.split("/") if path != "." else []:
            node = next(c for c in node["children"] if c["name"] == name)
        return self.document.resolved(node).get("script")

    def connect_(self, source, signal, to, method):
        if not method.isidentifier():
            raise ProjectError("The function needs a C name, as coin_on_body_entered")
        script = self.script_at(to)
        if not script:
            raise ProjectError(f"{to} has no script to put the function in")
        self.project.reload_scripts()
        if method not in self.project.scripts[script].functions:
            for path, info in self.project.scripts.items():
                if method in info.defined:
                    raise ProjectError(f"{path} has another function named {method}")
            with open(self.project.folder / script, "a", encoding="utf-8") as f:
                f.write(HANDLER.format(name=method))
            self.log.appendPlainText(f"Added {method}() to {script}")
        self.document.checkpoint()
        self.document.scene["connections"].append({"from": source, "signal": signal, "to": to, "method": method})

    def disconnect_(self, connection):
        self.document.checkpoint()
        self.document.scene["connections"].remove(connection)

    # The build: the command line's, in a process of its own.

    def launch(self, command):
        if self.process is not None:
            raise ProjectError("It is still running")
        self.save()
        self.output.show()
        self.output.raise_()
        self.log.clear()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(lambda: self.log.appendPlainText(
            bytes(self.process.readAllStandardOutput()).decode(errors="replace").rstrip()))
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.process.start(sys.executable, [str(ROOT / "saturnadot.py"), command, str(self.project.folder)])

    def disc_open(self):
        folder = disc_folder(self.project)
        if not folder.is_dir():
            raise ProjectError("There is no disc yet: press Build (F7) first")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder.resolve())))

    def finished(self, code, _):
        self.log.appendPlainText("Done." if code == 0 else "It failed.")
        self.process = None

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.log.appendPlainText("Python didn't start.")
            self.process = None


SCRIPT = """#include "project.h"

SCRIPT({kind})
{{
	EXPORT(fx, speed, 1);
}};

void
_ready(Node *self)
{{
}}

void
_process(Node *self)
{{
}}
"""

HANDLER = """
void
{name}(Node *self, Node *other)
{{
}}
"""
