"""The editor: the scene's tree, its viewport, and the inspector of the node chosen."""
import re
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QProcess, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QDesktopServices, QFont, QKeySequence, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QDoubleSpinBox,
    QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow, QMenu, QMessageBox, QPlainTextEdit,
    QPushButton, QScrollArea, QSpinBox, QTabWidget, QToolButton, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import nodes
from .assets import Assets
from .bands import Bands
from .build import disc_folder
from .document import MAP_SIDE_MAX, Document
from .manager import project_title
from .project import PROJECT_FILE, Project, ProjectError
from .scene_tree import SceneTree
from .sprite_frames import SpriteFrames

ROOT = Path(__file__).resolve().parent.parent
SCREEN_W, SCREEN_H = 320, 224
MAP_CELL_BYTES = 9      # the map, libgame2d's copy of it, and a byte for the solid ones
SPRITES = ("Sprite2D", "AnimatedSprite2D")
SHAPES = {"CharacterBody2D": "#50a0ff", "StaticBody2D": "#40d0a0", "Area2D": "#ff70c0"}


def qcolor(rgb):
    return QColor(*(v * 255 // 31 for v in rgb))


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
        # Tile maps are the VDP2's: under everything else, or over it.
        is_map = lambda node: node["type"] == "TileMap" or (node["type"] == "Parallax2D" and nodes.value(node, "texture"))
        front = lambda node: node["type"] == "TileMap" and nodes.value(node, "front")
        maps = [i for i in items if is_map(i[0])]
        rest = sorted((i for i in items if not is_map(i[0])), key=lambda i: nodes.value(i[0], "z_index"))
        for item in [m for m in maps if not front(m[0])] + rest + [m for m in maps if front(m[0])]:
            self.draw(painter, *item)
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
        """The cells that the tile tool is over, with the tile it would put there."""
        node = self.painting()
        if node is None or self.hover is None:
            return
        size, tool, picture = nodes.value(node, "tile_size"), self.window_.tool(), self.pixmap(nodes.value(node, "tileset"))
        erase, first = False, self.hover
        if self.drag and self.drag[0] == "rect":
            _, erase, first = self.drag
        spots = rectangle(first, self.hover)
        x, y = self.window_.document.position(self.window_.document.selected)
        painter.save()
        painter.translate(int(x // 1), int(y // 1))
        columns, tile = max(1, picture.width() // size), self.window_.tile
        if tool != "pick" and not erase and not picture.isNull():
            painter.setOpacity(0.6)
            for c, r in spots:
                painter.drawPixmap(c * size, r * size, picture, tile % columns * size, tile // columns * size, size, size)
            painter.setOpacity(1)
        (left, top), (right, bottom) = spots[0], spots[-1]
        painter.setPen(QPen(QColor("#ff5050" if erase else "#ffffff"), 0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(left * size, top * size, (right - left + 1) * size, (bottom - top + 1) * size))
        painter.restore()

    def collect(self, document, node, where, x, y, items, own):
        full = document.resolved(node)
        if not nodes.value(full, "visible"):
            return
        x += float(nodes.value(full, "x"))
        y += float(nodes.value(full, "y"))
        items.append((full, where, x, y, own))
        inner = len(full.get("children", [])) - len(node.get("children", []))
        for i, child in enumerate(full.get("children", [])):
            # What is inside an instance is picked as the instance.
            mine = own and i >= inner
            self.collect(document, child, where + (i - inner,) if mine else where, x, y, items, mine)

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
        if own or not self.boxes or self.boxes[-1][0] != where:
            self.boxes.append((where, box))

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

    def put(self, spots, erase, key=None):
        self.changed(self.window_.document.paint(spots, -1 if erase else self.window_.tile, key))

    def changed(self, change):
        if change:
            self.painted.emit()
            self.update()

    def pick(self, cell):
        cells, (column, row) = self.window_.document.cells(), cell
        if 0 <= row < len(cells) and 0 <= column < len(cells[0]) and cells[row][column] >= 0:
            self.window_.tile_choose(cells[row][column])
            return True
        return False

    def tool_press(self, event):
        tool, cell, erase = self.window_.tool(), self.cell_at(event.position()), event.button() == Qt.RightButton
        self.hover = cell
        if tool == "pick" or event.modifiers() & Qt.ControlModifier:
            if self.pick(cell) and tool == "pick":
                self.window_.tools["paint"].setChecked(True)
        elif tool == "fill":
            self.changed(self.window_.document.fill(*cell, -1 if erase else self.window_.tile))
        elif tool == "rect":
            self.drag = ("rect", erase, cell)
        else:
            self.stroke += 1
            self.drag = ("paint", erase, cell)
            self.put([cell], erase, ("paint", self.stroke))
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
        if self.painting() is not None and (self.drag is None or self.drag[0] in ("paint", "rect")):
            self.tool_move(self.cell_at(event.position()))
            return
        if self.drag is None:
            spot = self.scene_pos(event.position())
            self.window_.statusBar().showMessage(f"{int(spot.x() // 1)}, {int(spot.y() // 1)}")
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
            _, erase, last = self.drag
            self.put(line(last, cell), erase, ("paint", self.stroke))     # a fast mouse skips cells
            self.drag = ("paint", erase, cell)
        elif self.drag:
            first = self.drag[2]
            text += f": {abs(cell[0] - first[0]) + 1} x {abs(cell[1] - first[1]) + 1} tiles"
        self.window_.statusBar().showMessage(text)
        if cell != self.hover:
            self.hover = cell
            self.update()

    def mouseReleaseEvent(self, event):
        drag, self.drag = self.drag, None
        if drag and drag[0] == "rect" and self.painting() is not None:
            self.put(rectangle(drag[2], self.cell_at(event.position())), drag[1])
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def keyPressEvent(self, event):
        """Escape leaves a rectangle half drawn, or else the tool."""
        if event.key() != Qt.Key_Escape:
            super().keyPressEvent(event)
        elif self.drag and self.drag[0] == "rect":
            self.drag = None
            self.update()
        else:
            self.window_.tool_off()

    # A scene dragged from the list

    def dragEnterEvent(self, event):
        if event.source() is self.window_.scenes and self.window_.scenes.currentItem():
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dropEvent(self, event):
        path, spot = self.window_.scenes.currentItem().text(), self.scene_pos(event.position())
        snap = 8 if event.modifiers() & Qt.ControlModifier else 1
        event.setDropAction(Qt.CopyAction)
        event.accept()
        # After the drag has ended: a message box inside it would hold the mouse.
        QTimer.singleShot(0, lambda: self.window_.guard(lambda: self.window_.scene_drop(path, spot, snap)))

    def wheelEvent(self, event):
        before = self.scene_pos(event.position())
        self.zoom = min(12.0, max(0.25, self.zoom * (1.25 if event.angleDelta().y() > 0 else 0.8)))
        self.pan = event.position() - before * self.zoom
        self.update()


class Palette(QWidget):
    """The tileset of the TileMap chosen: a click takes a tile, a right click makes it solid or not."""
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.picture, self.size, self.solid = QPixmap(), 16, []
        self.setToolTip("Click: the tile to paint. Right click: solid or not (red).")

    def show_node(self, node):
        self.size = nodes.value(node, "tile_size")
        self.solid = nodes.value(node, "solid_tiles")
        self.picture = self.window_.viewport.pixmap(nodes.value(node, "tileset"))
        self.setFixedSize(max(32, self.picture.width() * 2), max(32, self.picture.height() * 2))
        self.update()

    def tile_at(self, point):
        columns = self.picture.width() // self.size
        column, row = int(point.x()) // (self.size * 2), int(point.y()) // (self.size * 2)
        if column < columns and row < self.picture.height() // self.size:
            return row * columns + column
        return None

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#303440"))
        if self.picture.isNull():
            return
        painter.drawPixmap(self.rect(), self.picture)
        columns, side = max(1, self.picture.width() // self.size), self.size * 2
        for tile in self.solid:
            painter.fillRect(QRect(tile % columns * side, tile // columns * side, side, side), QColor(255, 40, 40, 80))
        painter.setPen(QPen(QColor("#ffffff"), 2))
        tile = self.window_.tile
        painter.drawRect(QRect(tile % columns * side + 1, tile // columns * side + 1, side - 2, side - 2))

    def mousePressEvent(self, event):
        tile = self.tile_at(event.position())
        if tile is None:
            return
        if event.button() == Qt.RightButton:
            solid = [t for t in self.solid if t != tile] if tile in self.solid else sorted([*self.solid, tile])
            self.window_.set_prop("solid_tiles", solid)
            self.solid = solid
        else:
            self.window_.tile_choose(tile)
            if self.window_.tool() in (None, "pick"):
                self.window_.tools["paint"].setChecked(True)
        self.update()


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
        _, cut = self.result_cells()
        size = nodes.value(self.document.resolved(self.document.node()), "tile_size")
        columns, rows = self.columns.value(), self.rows.value()
        text = (f"{columns * size} x {rows * size} dots: {columns * size / SCREEN_W:.1f} x {rows * size / SCREEN_H:.1f} "
                f"screens. About {columns * rows * MAP_CELL_BYTES / 1024:.0f} KB of the Saturn's 1 MB of main RAM.")
        if cut:
            text += f"<br><b>It cuts off {cut} tile{'s' if cut > 1 else ''}.</b>"
        if self.right.currentIndex() or self.bottom.currentIndex():
            text += "<br>The tiles move in the scene; the other nodes stay where they are."
        self.note.setText(text)


class Window(QMainWindow):
    def __init__(self, folder, session=None):
        """session: what opens other projects, manager.py's; None where there is only this window."""
        super().__init__()
        self.project = Project(folder)
        self.session = session
        self.leaving = False
        self.document = None
        self.tile = 0
        self.process = None
        self.filling = False
        self.resize(1360, 820)

        self.viewport = Viewport(self)
        self.setCentralWidget(self.viewport)
        self.viewport.selected.connect(self.select)
        self.viewport.moved.connect(self.moved)
        self.viewport.painted.connect(self.painted)

        self.scenes = QListWidget()
        self.scenes.setDragEnabled(True)
        self.scenes.setToolTip("Double click: opens it. Drag it onto the scene to add it there; Ctrl snaps to 8 dots.")
        self.scenes.itemDoubleClicked.connect(lambda item: self.open(item.text()))
        self.scenes.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scenes.customContextMenuRequested.connect(self.scenes_menu)
        self.scripts = QListWidget()
        self.files = QTabWidget()
        self.files.addTab(self.scenes, "Scenes")
        self.scripts.setToolTip("Double click: opens it in its own program")
        self.scripts.itemDoubleClicked.connect(lambda item: self.file_open(item.text()))
        self.scripts.setContextMenuPolicy(Qt.CustomContextMenu)
        self.scripts.customContextMenuRequested.connect(self.scripts_menu)
        self.files.addTab(self.scripts, "Scripts")
        self.assets = Assets(self)
        self.files.addTab(self.assets, "Assets")
        self.files.currentChanged.connect(self.files_fill)
        self.dock("Files", self.files, Qt.LeftDockWidgetArea)

        self.tree = SceneTree()
        self.tree.dropped.connect(lambda *place: self.guard(lambda: self.node_dropped(*place)))
        self.tree.currentItemChanged.connect(self.tree_selected)
        self.tree.itemChanged.connect(self.tree_renamed)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        self.dock("Scene tree", self.tree, Qt.LeftDockWidgetArea)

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
        bar = self.addToolBar("Main")
        bar.setMovable(False)

        def action(text, slot, key=None, tip=None):
            made = QAction(text, self)
            if key:
                made.setShortcut(QKeySequence(key))
            made.triggered.connect(lambda _=False: self.guard(slot))
            made.setToolTip(f"{tip or text}{f' ({made.shortcut().toString()})' if key else ''}")
            bar.addAction(made)
            return made

        if self.session:
            button = QToolButton(text="Project", popupMode=QToolButton.InstantPopup)
            self.project_menu = QMenu(self)
            self.project_menu.aboutToShow.connect(self.project_menu_fill)
            button.setMenu(self.project_menu)
            bar.addWidget(button)
            bar.addSeparator()
        add = QToolButton(text="+ Node", popupMode=QToolButton.InstantPopup)
        self.add_menu = QMenu(self)
        self.add_menu.aboutToShow.connect(self.add_menu_fill)
        add.setMenu(self.add_menu)
        bar.addWidget(add)
        action("Delete", self.delete_start, "Del", "The node chosen, or the file if the Assets list was clicked last")
        action("Duplicate", self.duplicate_start, "Ctrl+D", "The node chosen, or the file if the Assets list was clicked last")
        action("Rename", self.rename_start, "F2", "Another name for the node chosen, or for the file if its list was clicked last")
        action("Up", lambda: self.edit(lambda: self.document.move(-1)), "Ctrl+Up", "Before its sibling: drawn under it")
        action("Down", lambda: self.edit(lambda: self.document.move(1)), "Ctrl+Down", "After its sibling: drawn over it")
        bar.addSeparator()
        self.tools = {}
        group = QActionGroup(self)
        group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        for name, text, key, tip in (
                ("paint", "Paint", "T", "left paints, right erases"),
                ("rect", "Rectangle", "R", "drag with the left button to fill it, with the right one to empty it"),
                ("fill", "Fill", "G", "changes the tile clicked and all like it that touch it; right empties them"),
                ("pick", "Pick", "I", "takes the tile clicked, to paint with it")):
            made = QAction(text, self, checkable=True)
            made.setShortcut(key)
            made.setToolTip(f"Tiles: {tip} ({key})" + ("" if name == "pick" else ". Ctrl+click picks a tile"))
            made.toggled.connect(self.tool_toggled)
            group.addAction(made)
            bar.addAction(made)
            self.tools[name] = made
        bar.addSeparator()
        action("Undo", lambda: self.edit(self.document.undo), "Ctrl+Z")
        action("Redo", lambda: self.edit(self.document.redo), "Ctrl+Shift+Z")
        action("Save", self.save, "Ctrl+S")
        bar.addSeparator()
        action("Build", lambda: self.launch("build"), "F7", "Builds the Saturn disc")
        action("Run", lambda: self.launch("run"), "F5", "Builds the disc and plays it in the emulator")
        action("Open disc folder", self.disc_open, None, "The .cue and .iso, to copy to a SAROO or open in an emulator")

    # The tile tools

    def tool(self):
        """paint, rect, fill, pick, or None."""
        return next((name for name, action in self.tools.items() if action.isChecked()), None)

    def tool_off(self):
        for action in self.tools.values():
            action.setChecked(False)

    def tool_toggled(self, on):
        self.viewport.drag = None
        self.viewport.update()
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

    def tile_choose(self, tile):
        self.tile = tile
        if "cells" in self.fields:
            self.fields["cells"].update()
        self.viewport.update()

    def painted(self):
        self.update_title()
        self.map_size_show()

    def map_size_show(self):
        if "map_size" in self.fields:
            cells = self.document.cells()
            self.fields["map_size"].setText(f"{len(cells[0]) if cells else 0} x {len(cells)} tiles - Resize...")

    def map_resize(self):
        dialog = ResizeMap(self.document, self)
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
                self, "Saturnado", f"Replace the tiles that {node['name']} has now?") != QMessageBox.Yes:
            return
        self.edit(lambda: self.document.set_prop("cells", cells))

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
        document = self.document
        before, document.selected = document.selected, document.place_for(path)
        x, y = document.position(document.selected)
        try:
            document.add_instance(path, {"x": round(spot.x() / snap) * snap - int(x // 1),
                                         "y": round(spot.y() / snap) * snap - int(y // 1)})
        except ProjectError:
            document.selected = before
            raise
        self.refresh()

    def guard(self, slot):
        try:
            slot()
        except (ProjectError, OSError) as e:
            QMessageBox.warning(self, "Saturnado", str(e))

    # Projects

    def project_menu_fill(self):
        menu, session = self.project_menu, self.session
        menu.clear()
        menu.addAction("New project...", lambda: session.new(self))
        menu.addAction("Open project...", lambda: session.browse(self))
        others = [f for f in session.projects.folders if f != self.project.folder and project_title(f)]
        if others:
            menu.addSection("Recent")
        for folder in others[:8]:
            action = menu.addAction(project_title(folder).replace("&", "&&"),
                                    lambda f=folder: session.guard(lambda: session.open(f), self))
            action.setToolTip(str(folder))
        menu.setToolTipsVisible(True)
        menu.addSeparator()
        menu.addAction("Open this project's folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.project.folder))))
        menu.addAction("Project manager", lambda: session.guard(session.manage, self))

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
        self.assets.fill()

    def file_open(self, path):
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
        self.document.file_renamed(path, new)
        self.refresh()
        for files in (self.scenes, self.scripts):
            for item in files.findItems(new, Qt.MatchExactly):
                files.setCurrentItem(item)
        self.assets.select(new)
        self.log.appendPlainText(f"{path} is now {new}" + (f"; changed too: {', '.join(changed)}" if changed else ""))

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
        answer = QMessageBox.question(self, "Saturnado", f"Save {self.document.path}?",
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
        event.accept() if self.leaving or self.may_leave() else event.ignore()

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

    def update_title(self):
        self.setWindowTitle(f"{'*' if self.document.dirty else ''}{self.document.path} - "
                            f"{self.project.settings.get('title', self.project.name)} - Saturnado")

    def tree_fill(self):
        self.filling = True
        self.tree.clear()

        def add(node, where, parent):
            kind = node.get("type") or node["instance"].rsplit("/", 1)[-1]
            item = QTreeWidgetItem(parent, [node["name"]])
            item.setData(0, Qt.UserRole, where)
            item.setToolTip(0, kind + (f"\n{node['script']}" if node.get("script") else ""))
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            if not where:
                item.setFlags(item.flags() & ~Qt.ItemIsDragEnabled)
            if "instance" in node:
                item.setForeground(0, QColor("#e0a040"))
            for i, child in enumerate(node.get("children", [])):
                add(child, where + (i,), item)
            if where == self.document.selected:
                self.tree.setCurrentItem(item)

        add(self.document.scene["root"], (), self.tree)
        self.tree.expandAll()
        self.filling = False

    def tree_selected(self, item, _):
        if not self.filling and item is not None:
            self.select(tuple(item.data(0, Qt.UserRole)))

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
        menu.addAction("Rename", self.node_rename_start)
        menu.addAction("Duplicate", lambda: self.guard(lambda: self.edit(self.document.duplicate)))
        menu.addAction("Delete", lambda: self.guard(lambda: self.edit(self.document.delete)))
        menu.exec(self.tree.viewport().mapToGlobal(point))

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
        self.filling = True
        item = self.tree.topLevelItem(0)
        for i in where:
            item = item.child(i)
        self.tree.setCurrentItem(item)
        self.filling = False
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
            self.add_menu.addAction(name, lambda n=name: self.guard(
                lambda: self.edit(lambda: self.document.add_type(n))))
        self.add_menu.addSeparator()
        for path in self.project.scene_paths():
            if path != self.document.path:
                self.add_menu.addAction(path, lambda p=path: self.guard(
                    lambda: self.edit(lambda: self.document.add_instance(p))))

    # The inspector

    def set_prop(self, name, value):
        if self.filling:
            return
        self.document.set_prop(name, value, ("prop", name))
        self.viewport.update()
        self.update_title()
        self.sprite_frames_show()

    def set_export(self, name, value):
        if not self.filling:
            self.document.set_export(name, value, ("export", name))
            self.update_title()

    def inspector_fill(self):
        self.filling = True
        self.fields = {}
        node = self.document.resolved(self.document.node())
        panel = QWidget()
        form = QFormLayout(panel)
        own = self.document.node()
        title = f"<b>{node['type']}</b>"
        if "instance" in own:
            title += f"<br>instance of {own['instance']}"
        form.addRow(QLabel(title))
        field = self.fields["name"] = QLineEdit(node["name"])
        field.setToolTip("What scripts and signals call this node")
        field.editingFinished.connect(self.name_commit)
        form.addRow("name", field)
        for name, schema in nodes.properties(node["type"]).items():
            value = nodes.value(node, name)
            if schema["kind"] == "tiles":
                continue                    # the palette sets them
            if schema["kind"] == "cells":
                palette = Palette(self)
                palette.show_node(node)
                self.fields[name] = palette
                area = QScrollArea()
                area.setWidget(palette)
                area.setMinimumHeight(110)
                form.addRow(area)
                self.fields["map_size"] = QPushButton()
                self.fields["map_size"].clicked.connect(lambda: self.guard(self.map_resize))
                form.addRow("size", self.fields["map_size"])
                whole = QPushButton("Fill with the whole picture")
                whole.setToolTip("Puts every tile in its place: for a background that is one picture. It repeats on every side.")
                whole.clicked.connect(lambda: self.guard(self.map_from_picture))
                form.addRow("", whole)
                self.map_size_show()
                continue
            if schema["kind"] == "bands":
                self.fields[name] = Bands(self, node)
                form.addRow(name, self.fields[name])
                if value and not node.get("children"):
                    # The bands' speeds are in its place; with nodes under it, it is still theirs.
                    self.fields[nodes.band_speed(value["direction"])].setEnabled(False)
                continue
            field = self.field(name, schema, value, self.set_prop)
            field.setToolTip(schema["doc"])
            self.fields[name] = field
            form.addRow(name, field)
            if schema.get("optional") and value:
                none = QPushButton("Take the picture off")
                none.clicked.connect(lambda _=False, name=name: self.set_and_show(name, ""))
                form.addRow("", none)
        self.script_rows(form, node, own)
        self.inspector.setWidget(panel)
        self.filling = False
        self.sprite_frames_show()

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
            field = QPushButton(value or "(choose)")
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
                                              "PNG (*.png)" if kind == "image" else "WAV (*.wav)")
        if not path:
            return
        if not Path(path).resolve().is_relative_to(self.project.folder):
            added = self.assets.add([path], "assets")       # from outside the project: a copy goes in
            if added:
                self.set_and_show(name, added[0])
            return
        self.set_and_show(name, Path(path).resolve().relative_to(self.project.folder).as_posix())

    def script_rows(self, form, node, own):
        script = node.get("script")
        if "instance" in own:
            form.addRow("script", QLabel(script or "(none)"))
        else:
            box = QComboBox()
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
            button.clicked.connect(lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self.project.folder / script))))
            row.addWidget(button)
        elif "instance" not in own:
            button = QPushButton("New script")
            button.clicked.connect(lambda: self.guard(self.script_new))
            row.addWidget(button)
        form.addRow(buttons)
        info = self.project.scripts.get(script)
        for export in info.exports if info else []:
            value = node.get("exports", {}).get(export["name"])
            if value is None:
                try:
                    value = float(export["text"])
                except ValueError:
                    value = 0       # an expression: the compiler knows it, the inspector doesn't
            value = int(value) if export["kind"] == "int" else value
            field = self.field(export["name"], {"kind": export["kind"]}, value, self.set_export)
            field.setToolTip(f"The script's own: {export['text']}")
            form.addRow(export["name"], field)

    def edit_later(self, change):
        QTimer.singleShot(0, lambda: self.guard(lambda: self.edit(change)))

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

        def walk(n, where):
            to.addItem(self.document.name_path(where))
            for i, child in enumerate(n.get("children", [])):
                walk(child, where + (i,))
        walk(self.document.scene["root"], ())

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
        self.process.start(sys.executable, [str(ROOT / "saturnado.py"), command, str(self.project.folder)])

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
