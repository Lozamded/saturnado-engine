"""The scene tree's widget: a QTreeWidget whose nodes are dragged to another place in it."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractItemView, QTreeWidget


def path(item):
    """The children's numbers from the root, as Document.selected has them."""
    return tuple(item.data(0, Qt.UserRole))


class SceneTree(QTreeWidget):
    """It only says what was dropped where: the document moves the node, and the tree is made again from it."""
    dropped = Signal(tuple, tuple, int)         # the node, its new parent, and its number among the children there

    def __init__(self):
        super().__init__()
        self.setHeaderHidden(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)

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
