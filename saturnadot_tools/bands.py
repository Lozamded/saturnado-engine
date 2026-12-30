"""The inspector's part for a Parallax2D's bands: strips of its texture that move at their own speed."""
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QGridLayout, QLabel, QPushButton, QSpinBox, QWidget

from . import fit, nodes
from .project import ProjectError

BANDS_MAX = {"horizontal": 16, "vertical": 4}       # a vertical one is a map of its own, and a scene has 4


class Bands(QWidget):
    """The way they go, and a row for each: where it starts, its speed, and its autoscroll."""
    def __init__(self, window, node):
        super().__init__()
        self.window_, self.filling = window, True
        value = nodes.value(node, "bands")
        self.list = nodes.bands(node)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        self.way = QComboBox()
        self.way.addItems(["none", *nodes.BAND_WAYS])
        self.way.setCurrentText(value["direction"] if self.list else "none")
        self.way.setToolTip("horizontal: strips one over another, each with its own speed across.\n"
                            "vertical: strips side by side, each with its own speed up and down.")
        self.way.currentTextChanged.connect(lambda way: self.later(lambda: self.way_choose(way)))
        grid.addWidget(self.way, 0, 0, 1, 4)
        self.rows = []
        if self.list:
            grid.addWidget(QLabel("starts at"), 1, 0)
            grid.addWidget(QLabel("speed"), 1, 1)
            grid.addWidget(QLabel("autoscroll"), 1, 2)
        for i, (start, speed, own) in enumerate(self.list):
            at, pace, drift = QSpinBox(), QSpinBox(), QDoubleSpinBox(decimals=2)
            at.setToolTip("Dots from the picture's " + ("top" if value["direction"] == "horizontal" else "left")
                          + ". Its line in the view can be dragged too")
            at.setEnabled(i > 0)
            pace.setRange(0, 200)
            pace.setSuffix(" %")
            pace.setValue(speed)
            pace.setToolTip("% of the camera's movement: 0 stays still on the screen, 100 moves with the level")
            drift.setRange(nodes.AUTOSCROLL["min"], nodes.AUTOSCROLL["max"])
            drift.setSingleStep(nodes.AUTOSCROLL["step"])
            drift.setValue(own)
            drift.setToolTip("Moves by itself, dots a frame: " + (
                "to the right, or to the left" if value["direction"] == "horizontal" else "down, or up") + " if negative")
            drift.valueChanged.connect(lambda v, i=i: self.put(i, 2, int(v) if v == int(v) else round(v, 2)))
            at.valueChanged.connect(lambda v, i=i: self.put(i, 0, v))
            pace.valueChanged.connect(lambda v, i=i: self.put(i, 1, v))
            remove = QPushButton("X")
            remove.setToolTip("Remove this band")
            remove.setFixedWidth(28)
            remove.clicked.connect(lambda _=False, i=i: self.later(lambda: self.remove(i)))
            for column, widget in enumerate((at, pace, drift, remove)):
                grid.addWidget(widget, i + 2, column)
            self.rows.append((at, pace, drift))
        if self.list:
            self.add_button = QPushButton("Add band")
            self.add_button.setEnabled(len(self.list) < BANDS_MAX[value["direction"]])
            self.add_button.setToolTip("Cuts the last band in two")
            self.add_button.clicked.connect(lambda: self.later(self.add))
            grid.addWidget(self.add_button, len(self.list) + 2, 0, 1, 4)
            width, height = (window.viewport.band_extent(node, way) for way in ("vertical", "horizontal"))
            apart = nodes.bands_apart(node, width, height) if width else "its texture isn't found"
            self.maps = QLabel("They take one of the scene's 4 maps in all." if not apart else
                               f"Each takes one of the scene's 4 maps: {apart}.")
            self.maps.setWordWrap(True)
            grid.addWidget(self.maps, len(self.list) + 3, 0, 1, 4)
            self.fit_button = QPushButton("Make it fit")
            self.fit_button.setToolTip("Makes a copy of the texture at a width that lets the bands share one map, and uses it")
            self.fit_button.clicked.connect(lambda: self.later(self.fit))
            self.fit_button.setVisible(bool(width and apart and not nodes.bands_apart(node, fit.width_for(width), height)))
            grid.addWidget(self.fit_button, len(self.list) + 4, 0, 1, 4)
        self.show_places()

    def later(self, change):
        """These make the inspector again, which can't happen in the middle of a signal of its own widgets."""
        if not self.filling:
            QTimer.singleShot(0, self.window_, lambda: self.window_.guard(change))

    def node(self):
        return self.window_.document.resolved(self.window_.document.node())

    def show_places(self):
        """The numbers, as they may have changed in the view; a band can't pass the ones beside it."""
        self.filling = True
        self.list = nodes.bands(self.node())
        for i, (at, _, _) in enumerate(self.rows):
            low, high = nodes.band_room(self.node(), i, self.window_.viewport.band_extent(self.node()))
            at.setRange(low, max(low, high, self.list[i][0]))
            at.setValue(self.list[i][0])
        self.filling = False

    def put(self, i, part, v):
        if self.filling:
            return
        self.window_.band_put(i, part, v, ("band", i, part))
        self.show_places()

    def change(self, way, rows):
        self.window_.edit(lambda: self.window_.document.set_prop("bands", nodes.bands_value(way, rows)))

    def way_choose(self, way):
        if way == "none":
            return self.change(way, [])
        node = self.node()
        extent = self.window_.viewport.band_extent(node, way)
        if extent < 2:
            self.window_.edit(lambda: None)         # the list goes back to none
            raise ProjectError("Choose its texture first: the bands are strips of it")
        whole = [nodes.value(node, name) for name in nodes.band_speed(way)]     # they start as it moved whole
        # The other way has another length: the bands share it out again.
        count = min(len(self.list) or 2, extent, BANDS_MAX[way])
        moves = [b[1:] for b in self.list] or [whole] * 2
        self.change(way, [[extent * i // count, *moves[i]] for i in range(count)])

    def add(self):
        way = self.way.currentText()
        start, *moves = self.list[-1]
        middle = (start + self.window_.viewport.band_extent(self.node(), way)) // 2
        if middle <= start:
            raise ProjectError("The last band is too thin to cut in two")
        self.change(way, [*map(list, self.list), [middle, *moves]])

    def fit(self):
        """The copy goes beside the texture, which stays as it is; one made before is used again."""
        folder, path = self.window_.project.folder, Path(nodes.value(self.node(), "texture"))
        with Image.open(folder / path) as image:
            size = fit.width_for(image.width), image.height
            copy = path.with_name(f"{path.stem}_{size[0]}.png")
            there = (folder / copy).exists()
            if there:
                with Image.open(folder / copy) as other:
                    if other.size != size:
                        raise ProjectError(f"{copy.as_posix()} is there already, and it is {other.width}x{other.height}: "
                                           "rename it first")
            else:
                fit.fitted(image, [band[0] for band in self.list]).save(folder / copy)
        self.window_.edit(lambda: self.window_.document.set_prop("texture", copy.as_posix()))
        self.window_.statusBar().showMessage(
            f"{copy.as_posix()} was there already, and is the texture now" if there else
            f"Made {copy.as_posix()}, {size[0]} dots wide: look at how it joins", 15000)

    def remove(self, i):
        rows = [list(b) for b in self.list]
        del rows[i]
        if len(rows) < 2:
            return self.change("none", [])          # one band is the whole picture, which has its own speed
        rows[0][0] = 0
        self.change(self.way.currentText(), rows)
