"""The scene tree's widget: a QTreeWidget whose nodes are dragged to another place in it."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeWidget


def path(item):
    """The children's numbers from the root, as Document.selected has them."""
    return tuple(item.data(0, Qt.UserRole))


OPEN = 1        # the column of the button that opens an instance's scene


class SceneTree(QTreeWidget):
    """It only says what was dropped where: the document moves the node, and the tree is made again from it."""
    dropped = Signal(tuple, tuple, int)         # the node, its new parent, and its number among the children there
    opened = Signal(tuple)                      # the node whose button was clicked

    def __init__(self):
        super().__init__()
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        header = self.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(16)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(OPEN, QHeaderView.Fixed)
        header.resizeSection(OPEN, 26)
        self.itemClicked.connect(self.clicked_at)
        self.setDragDropMode(QAbstractItemView.InternalMove)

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

    def dragMoveEvent(self, event):
        super().dragMoveEvent(event)
        if self.place(self.itemAt(event.position().toPoint()), self.dropIndicatorPosition()) is None:
            event.ignore()

    def dropEvent(self, event):
        place = self.place(self.itemAt(event.position().toPoint()), self.dropIndicatorPosition())
        # Not a move for Qt: it would take the row away by itself.
        event.setDropAction(Qt.IgnoreAction)
        event.accept()
        self.setState(QAbstractItemView.NoState)
        self.viewport().update()
        if place:
            source = path(self.currentItem())
            QTimer.singleShot(0, self, lambda: self.dropped.emit(source, *place))
