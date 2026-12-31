"""The project's settings: the game's title, its first scene, its background, and the buttons of its actions."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import nodes
from .project import IDENTIFIER

ACTIONS_MAX = 32


def qcolor(rgb):
    return QColor(*(v * 255 // 31 for v in rgb))


class ProjectSettings(QDialog):
    """It changes nothing by itself: changed() is what to write if it is accepted."""
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Project settings")
        self.resize(760, 520)
        settings = project.settings
        self.old = {"title": str(settings.get("title") or project.name), "main_scene": settings.get("main_scene"),
                    "background": list(settings.get("background", [0, 0, 0])), "input": settings.get("input", {})}
        self.title = QLineEdit(self.old["title"])
        self.title.setToolTip("The game's name, in this window and in the disc's header")
        self.scene = QComboBox()
        self.scene.addItems(project.scene_paths())
        self.scene.setCurrentIndex(self.scene.findText(self.old["main_scene"] or ""))
        self.scene.setToolTip("The one the game starts with")
        self.background = self.old["background"]
        self.color = QPushButton(autoDefault=False)
        self.color.setToolTip("What is seen where the scene draws nothing. The Saturn has 32 steps of each colour")
        self.color.clicked.connect(self.color_choose)
        file = QLabel(f"{project.name}.cue")
        file.setToolTip("The disc's file. It keeps its name if the title changes")

        self.table = QTableWidget(0, 1 + len(nodes.BUTTONS))
        self.table.setHorizontalHeaderLabels(["Action", *nodes.BUTTONS])
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.horizontalHeader().setMinimumSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for name, buttons in self.old["input"].items():
            self.row_add(name, buttons)
        add, remove = QPushButton("Add action", autoDefault=False), QPushButton("Remove action", autoDefault=False)
        add.clicked.connect(self.action_new)
        remove.clicked.connect(self.action_remove)
        below = QHBoxLayout()
        below.addWidget(add)
        below.addWidget(remove)
        below.addStretch(1)

        self.note = QLabel(wordWrap=True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout()
        form.addRow("Title", self.title)
        form.addRow("Main scene", self.scene)
        form.addRow("Background", self.color)
        form.addRow("Disc file", file)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(QLabel("<b>Input actions</b>: double click a name to change it, and tick its buttons"))
        layout.addWidget(self.table, 1)
        layout.addLayout(below)
        layout.addWidget(self.note)
        layout.addWidget(self.buttons)
        self.title.textChanged.connect(self.check)
        self.scene.currentIndexChanged.connect(self.check)
        self.table.itemChanged.connect(self.check)
        self.color_show()
        self.check()

    def color_show(self):
        self.color.setText(", ".join(map(str, self.background)))
        color = qcolor(self.background)
        text = "black" if color.lightness() > 127 else "white"
        self.color.setStyleSheet(f"background-color: {color.name()}; color: {text}")

    def color_choose(self):
        chosen = QColorDialog.getColor(qcolor(self.background), self)
        if chosen.isValid():
            self.background = [chosen.red() >> 3, chosen.green() >> 3, chosen.blue() >> 3]
            self.color_show()

    def row_add(self, name, buttons=()):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        for column, button in enumerate(nodes.BUTTONS, 1):
            item = QTableWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if button in buttons else Qt.Unchecked)
            item.setToolTip(button)
            self.table.setItem(row, column, item)
        return row

    def action_new(self):
        taken, number = {name.lower() for name, _ in self.actions()}, 1
        while f"action{number}" in taken:
            number += 1
        row = self.row_add(f"action{number}")
        self.table.setCurrentCell(row, 0)
        self.table.editItem(self.table.item(row, 0))
        self.check()

    def action_remove(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
            self.check()

    def actions(self):
        """[(name, buttons)] as they are in the table, right or not."""
        found = []
        for row in range(self.table.rowCount()):
            cells = [self.table.item(row, column) for column in range(self.table.columnCount())]
            if None not in cells:       # else it is being made
                found.append((cells[0].text().strip(),
                              [b for b, cell in zip(nodes.BUTTONS, cells[1:]) if cell.checkState() == Qt.Checked]))
        return found

    def problem(self):
        if not self.title.text().strip():
            return "Give the game a title."
        if self.scene.currentIndex() < 0:
            return "Choose the main scene."
        seen = set()
        for name, buttons in self.actions():
            if not IDENTIFIER.match(name):
                return f"The action {name!r}: letters of the English alphabet, numbers and _, and no number first."
            if name.upper() in seen:
                return f"Two actions are ACTION_{name.upper()} in the scripts."
            if not buttons:
                return f"Tick a button for {name}."
            seen.add(name.upper())
        if len(seen) > ACTIONS_MAX:
            return f"{len(seen)} actions, and there is room for {ACTIONS_MAX}."
        return None

    def check(self, *_):
        problem = self.problem()
        self.note.setText(problem or "A script reads an action as ACTION_ and its name in capitals: "
                                     "is_action_pressed(ACTION_JUMP)")
        self.buttons.button(QDialogButtonBox.Save).setEnabled(problem is None)

    def changed(self):
        """The settings that aren't as they were; the others stay in the file as they are written."""
        old = self.old["input"]
        actions = {name: old[name] if set(old.get(name, ())) == set(buttons) else buttons
                   for name, buttons in self.actions()}
        new = {"title": self.title.text().strip(), "main_scene": self.scene.currentText(),
               "background": self.background, "input": actions}
        return {key: value for key, value in new.items()
                if value != self.old[key] or key == "input" and list(value) != list(old)}
