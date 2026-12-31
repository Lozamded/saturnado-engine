"""The tiles to paint with: the brush, and the tileset where they are chosen.

A brush is rows of tiles, as a map's cells; -1 is a gap, which leaves the map as it is.
"""
from PySide6.QtCore import QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QScrollArea, QToolButton, QVBoxLayout, QWidget

from . import nodes

SCALE_MIN, SCALE_MAX = 1, 8


def brush_of(tiles, columns):
    """The brush of some tiles of a tileset, placed as they are in it."""
    spots = {(t % columns, t // columns): t for t in tiles}
    across, down = [c for c, _ in spots], [r for _, r in spots]
    return [[spots.get((c, r), -1) for c in range(min(across), max(across) + 1)]
            for r in range(min(down), max(down) + 1)]


def brush_tiles(brush):
    return {tile for row in brush for tile in row if tile >= 0}


def pattern(spots, brush, origin):
    """{cell: tile}: the brush repeated over some cells, with a corner of it at origin."""
    height, width = len(brush), len(brush[0])
    tiles = {(c, r): brush[(r - origin[1]) % height][(c - origin[0]) % width] for c, r in spots}
    return {spot: tile for spot, tile in tiles.items() if tile >= 0}


def stamp(cell, brush, start=None):
    """{cell: tile}: the brush put once, by its top left corner. In a stroke it goes side by side with the first
    one, at start, instead of over itself."""
    height, width = len(brush), len(brush[0])
    column, row = cell
    if start:
        column -= (column - start[0]) % width
        row -= (row - start[1]) % height
    return pattern([(column + c, row + r) for r in range(height) for c in range(width)], brush, (column, row))


class Palette(QWidget):
    """The tileset of the TileMap chosen, where the brush is taken from."""
    zoomed = Signal(int, QPointF)   # the scale it had, and the point of it that stays in its place

    def __init__(self, window, scale=2):
        super().__init__()
        self.window_, self.scale = window, scale
        self.picture, self.size, self.solid = QPixmap(), 16, []
        self.first = None           # the corner that a drag or Shift+click goes from
        self.dragging = False
        self.setToolTip("Click: the tile to paint. Drag, or Shift+click: a block of them. Ctrl+click: adds or takes "
                        "off one.\nRight click: solid or not (red), all those chosen if it is one of them.\n"
                        "Ctrl+wheel: zoom.")

    def show_node(self, node):
        self.size = nodes.value(node, "tile_size")
        self.solid = nodes.value(node, "solid_tiles")
        self.picture = self.window_.viewport.pixmap(nodes.value(node, "tileset"))
        count = self.columns() * (self.picture.height() // self.size)
        if count and max(brush_tiles(self.window_.brush)) >= count:
            self.window_.tile = 0           # they were another tileset's
        self.scale_set(self.scale)

    def scale_set(self, scale):
        self.scale = scale
        self.setFixedSize(max(32, self.picture.width() * scale), max(32, self.picture.height() * scale))
        self.update()

    def zoom(self, steps, point):
        before, scale = self.scale, min(SCALE_MAX, max(SCALE_MIN, self.scale + steps))
        if scale != before:
            self.scale_set(scale)
            self.zoomed.emit(before, point)

    def columns(self):
        return self.picture.width() // self.size

    def tile_at(self, point):
        column, row = int(point.x() // (self.size * self.scale)), int(point.y() // (self.size * self.scale))
        if 0 <= column < self.columns() and 0 <= row < self.picture.height() // self.size:
            return row * self.columns() + column
        return None

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#303440"))
        if self.picture.isNull():
            return
        painter.drawPixmap(self.rect(), self.picture)
        columns, side = max(1, self.columns()), self.size * self.scale
        place = lambda tile: QRect(tile % columns * side, tile // columns * side, side, side)
        for tile in self.solid:
            painter.fillRect(place(tile), QColor(255, 40, 40, 80))
        chosen = brush_tiles(self.window_.brush)
        if len(chosen) > 1:
            for tile in chosen:
                painter.fillRect(place(tile), QColor(255, 255, 255, 50))
        painter.setPen(QPen(QColor("#ffffff"), 2))
        for tile in chosen:
            painter.drawRect(place(tile).adjusted(1, 1, -1, -1))

    def block_to(self, tile):
        columns = self.columns()
        (left, right), (top, bottom) = (sorted(pair) for pair in zip(*(divmod(t, columns)[::-1]
                                                                       for t in (self.first, tile))))
        self.window_.brush_choose([[r * columns + c for c in range(left, right + 1)] for r in range(top, bottom + 1)])

    def mousePressEvent(self, event):
        tile = self.tile_at(event.position())
        if tile is None or event.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        chosen = brush_tiles(self.window_.brush)
        if event.button() == Qt.RightButton:
            these = chosen if tile in chosen else {tile}
            solid = set(self.solid)
            self.window_.solid_set(sorted(solid - these if tile in solid else solid | these))
            return
        if event.modifiers() & Qt.ControlModifier:
            self.first = tile
            self.window_.brush_choose(brush_of(chosen ^ {tile} or {tile}, self.columns()))
        else:
            if self.first is None or not event.modifiers() & Qt.ShiftModifier:
                self.first = tile
            self.dragging = True
            self.block_to(tile)
        if self.window_.tool() in (None, "pick"):
            self.window_.tools["paint"].setChecked(True)

    def mouseMoveEvent(self, event):
        if self.dragging:
            side = self.size * self.scale
            inside = QPointF(min(max(event.position().x(), 0), self.columns() * side - 1),
                             min(max(event.position().y(), 0), self.picture.height() // self.size * side - 1))
            self.block_to(self.tile_at(inside))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.dragging = False

    def wheelEvent(self, event):
        if not event.modifiers() & Qt.ControlModifier:
            event.ignore()                  # it scrolls
            return
        turned = event.angleDelta().y()
        self.zoom((turned > 0) - (turned < 0), event.position())
        event.accept()


class PaletteView(QWidget):
    """A palette with its scroll bars, and the buttons of its zoom."""
    def __init__(self, palette):
        super().__init__()
        self.palette_ = palette
        self.area = QScrollArea()
        self.area.setWidget(palette)
        self.area.setMinimumHeight(110)
        self.out, self.closer, self.label = QToolButton(), QToolButton(), QLabel()
        for button, text, tip, step in ((self.out, "\u2212", "Zoom out", -1), (self.closer, "+", "Zoom in", 1)):
            button.setText(text)
            button.setToolTip(f"{tip} (Ctrl+wheel over the tileset)")
            button.clicked.connect(lambda _=False, step=step: palette.zoom(step, self.middle()))
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setMinimumWidth(self.label.fontMetrics().horizontalAdvance("0000%"))
        row = QHBoxLayout()
        row.addWidget(QLabel("Zoom"))
        for widget in (self.out, self.label, self.closer):
            row.addWidget(widget)
        row.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.area, 1)
        layout.addLayout(row)
        palette.zoomed.connect(self.zoomed)
        self.scale_show()

    def middle(self):
        """The point of the palette in the middle of what is seen."""
        return QPointF(self.palette_.mapFrom(self.area.viewport(), self.area.viewport().rect().center()))

    def zoomed(self, before, point):
        moved = point * (self.palette_.scale / before) - point
        for bar, by in ((self.area.horizontalScrollBar(), moved.x()), (self.area.verticalScrollBar(), moved.y())):
            bar.setValue(bar.value() + round(by))
        self.scale_show()

    def scale_show(self):
        scale = self.palette_.scale
        self.label.setText(f"{scale * 100}%")
        self.out.setEnabled(scale > SCALE_MIN)
        self.closer.setEnabled(scale < SCALE_MAX)
