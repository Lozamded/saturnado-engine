"""The scene tree's widget: a QTreeWidget whose nodes are dragged to another place in it."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHeaderView, QTreeWidget


def path(item):
    """The children's numbers from the root, as Document.selected has them."""
    return tuple(item.data(0, Qt.UserRole))


OPEN = 1        # the column of the button that opens an instance's scene
EDGE = 5        # dots from the top or the bottom where a drag scrolls: less than half a row, to aim at the last ones


class SceneTree(QTreeWidget):
    """It only says what was dropped where: the document moves the node, and the tree is made again from it.
    A node is chosen as the mouse's button is let go: dragged, it isn't, so that the inspector keeps the one it is given to."""
    dropped = Signal(tuple, tuple, int)         # the node, its new parent, and its number among the children there
    chosen = Signal(tuple)
    dragged = Signal()                          # a drag has ended, wherever it was dropped
    given = Signal(tuple, str)                  # the node that a script, a picture or a sound was dropped on, and its file
    opened = Signal(tuple)                      # the node whose button was clicked

    def __init__(self, scripts, assets):
        """scripts, assets: the lists whose files can be dropped on the nodes."""
        super().__init__()
        self.scripts, self.assets = scripts, assets
        self.under = None                       # the node marked, under a file dragged
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        header = self.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(16)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(OPEN, QHeaderView.Fixed)
        header.resizeSection(OPEN, 26)
        self.itemClicked.connect(self.clicked_at)
        self.held = None                        # the node under the mouse's button, while it is down
        self.pressing = False
        self.currentItemChanged.connect(self.current_changed)
        self.setDragDropMode(QAbstractItemView.InternalMove)

    def current_changed(self, item, _):
        if item is not None and not self.pressing:
            self.chosen.emit(path(item))

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        self.pressing = event.button() == Qt.LeftButton
        self.held = path(item) if item and self.pressing else None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if event.button() == Qt.LeftButton:
            held, self.held, self.pressing = self.held, None, False
            if held is not None:
                self.chosen.emit(held)

    def startDrag(self, actions):
        try:
            self.drag(actions)
        finally:                                # the drag took the button's release
            self.held, self.pressing = None, False
            self.dragged.emit()

    def drag(self, actions):
        super().startDrag(actions)

    def clicked_at(self, item, column):
        if column == OPEN and not item.icon(OPEN).isNull():
            self.opened.emit(path(item))

    def edit(self, index, trigger, event):
        """Only the name is written here."""
        return index.column() != OPEN and super().edit(index, trigger, event)

    def place(self, item, where):
        """The parent and the number for a drop there, or None if the node dragged can't go there."""
        source = self.currentItem()
        if source is None or not path(source):
            return None
        root = self.topLevelItem(0)
        if item is None or where == QAbstractItemView.OnViewport:
            parent, number = root, root.childCount()
        elif where == QAbstractItemView.OnItem:
            parent, number = item, item.childCount()
        elif where == QAbstractItemView.BelowItem and item.isExpanded() and item.childCount():
            parent, number = item, 0            # the line is between it and its first child
        elif item is root:
            if where == QAbstractItemView.AboveItem:
                return None
            parent, number = root, 0
        else:
            parent = item.parent()
            number = parent.indexOfChild(item) + (where == QAbstractItemView.BelowItem)
        if path(parent)[:len(path(source))] == path(source):
            return None                         # itself, or something in it
        return path(parent), number

    def mark(self, item):
        """Shows which node would take the file."""
        if item is not self.under:
            blocked = self.blockSignals(True)           # it isn't another name
            for one, brush in ((self.under, QBrush()), (item, QColor(74, 144, 232, 110))):
                if one is not None:
                    one.setBackground(0, brush)
            self.blockSignals(blocked)
            self.under = item

    def file(self, event):
        """The file dragged; "" for a folder, and None if it comes from elsewhere."""
        if event.source() is self.scripts:
            return self.scripts.currentItem().text() if self.scripts.currentItem() else ""
        if event.source() is self.assets.tree:
            path = self.assets.current() or ""
            return "" if self.assets.is_folder(path) else path
        return None

    def takes(self, event, file):
        """The node under the file dragged, or None; an instance takes no script: its own is its scene's."""
        item = self.itemAt(event.position().toPoint())
        return item if file and item is not None and (item.icon(OPEN).isNull() or not file.endswith(".c")) else None

    def dragEnterEvent(self, event):
        file = self.file(event)
        if file is not None:
            event.setDropAction(Qt.CopyAction)
            event.setAccepted(bool(file))               # where it can't go, the moves say
        else:
            super().dragEnterEvent(event)

    def dragLeaveEvent(self, event):
        self.mark(None)
        super().dragLeaveEvent(event)

    def dragMoveEvent(self, event):
        file = self.file(event)
        if file is not None:
            y, bar = event.position().y(), self.verticalScrollBar()
            if y < EDGE or y > self.viewport().height() - EDGE:
                bar.setValue(bar.value() + (bar.singleStep() if y >= EDGE else -bar.singleStep()))
            item = self.takes(event, file)
            self.mark(item)
            event.setDropAction(Qt.CopyAction)
            event.setAccepted(item is not None)
            return
        super().dragMoveEvent(event)
        if self.place(self.itemAt(event.position().toPoint()), self.dropIndicatorPosition()) is None:
            event.ignore()

    def dropEvent(self, event):
        file = self.file(event)
        if file is not None:
            item = self.takes(event, file)
            self.mark(None)
            event.setDropAction(Qt.IgnoreAction)        # a move would take the row out of its list
            event.accept()
            if item is not None:
                where = path(item)
                QTimer.singleShot(0, self, lambda: self.given.emit(where, file))
            return
        place = self.place(self.itemAt(event.position().toPoint()), self.dropIndicatorPosition())
        # Not a move for Qt: it would take the row away by itself.
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
        if place:
            source = path(self.currentItem())
            QTimer.singleShot(0, self, lambda: self.dropped.emit(source, *place))


class DropField(QComboBox):
    """A list to choose from, or to drop on it what is dragged from another widget, its source."""
    def __init__(self, source, say):
        super().__init__()
        self.source, self.say = source, say
        self.setAcceptDrops(True)

    def number(self, item):
        """Where the source's item is in this list, or -1."""
        return self.findText(item.text())

    def given(self, event):
        item = self.source.currentItem()
        return self.number(item) if event.source() is self.source and item is not None else -1

    def dragEnterEvent(self, event):
        number = self.given(event)
        event.setAccepted(number >= 0)
        if number >= 0:
            self.say(f"Gives it {self.itemText(number)}")

    def dragMoveEvent(self, event):
        event.setAccepted(self.given(event) >= 0)

    def dropEvent(self, event):
        number = self.given(event)
        event.setDropAction(Qt.IgnoreAction)    # a move would take the row out of the source
        event.accept()
        if number >= 0 and number != self.currentIndex():
            self.setCurrentIndex(number)
            self.activated.emit(number)         # as if it was chosen in the list


class NodeField(DropField):
    """The scene's nodes, to give one to a script; the source is the tree."""
    def number(self, item):
        names = []
        while item.parent():
            names.insert(0, item.text(0))
            item = item.parent()
        return self.findData("/".join(names) or ".")
