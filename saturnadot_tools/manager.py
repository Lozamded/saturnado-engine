"""The project manager: the projects this computer knows, and the one window that is open."""
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .project import PROJECT_FILE, ProjectError, new_project, plain_name, read_json

ROOT = Path(__file__).resolve().parent.parent


class ProjectList:
    """The projects known, the last opened first. It holds only their folders: taking one out deletes nothing."""

    def __init__(self, path=None):
        if path is None:
            config = os.environ.get("SATURNADOT_CONFIG") or Path(
                QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation)) / "saturnadot"
            path = Path(config) / "projects.json"
        self.path = Path(path)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.folders = [Path(f) for f in data["projects"]]
            self.location = Path(data["location"])
        except (OSError, ValueError, KeyError, TypeError):    # the first time, or a damaged file: begin again
            self.folders = [ROOT / "demos/moonrun"] if (ROOT / "demos/moonrun" / PROJECT_FILE).is_file() else []
            self.location = Path.home() / "Saturnadot"

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps({"projects": [str(f) for f in self.folders], "location": str(self.location)},
                                   indent=2) + "\n", encoding="utf-8")
        part.replace(self.path)

    def add(self, folder):
        folder = Path(folder).resolve()
        self.folders = [folder, *(f for f in self.folders if f != folder)]
        self.save()

    def remove(self, folder):
        self.folders = [f for f in self.folders if f != Path(folder)]
        self.save()


def project_title(folder):
    """The project's title, or None if there is no project there that can be read."""
    try:
        settings = read_json(Path(folder) / PROJECT_FILE)
        return str(settings.get("title") or settings["name"])
    except (ProjectError, OSError, ValueError, KeyError, AttributeError):
        return None


class NewProject(QDialog):
    def __init__(self, location, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New project")
        self.setMinimumWidth(520)
        self.title = QLineEdit(placeholderText="My Game")
        self.location = QLineEdit(str(location))
        browse = QPushButton("Browse...")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.location)
        row.addWidget(browse)
        self.note = QLabel(wordWrap=True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        self.create = self.buttons.addButton("Create", QDialogButtonBox.AcceptRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        form.addRow("Name", self.title)
        form.addRow("Location", row)
        form.addRow(self.note)
        form.addRow(self.buttons)
        self.title.textChanged.connect(self.check)
        self.location.textChanged.connect(self.check)
        self.check()

    @property
    def folder(self):
        return Path(self.location.text().strip()).expanduser() / plain_name(self.title.text())

    def browse(self):
        folder = QFileDialog.getExistingDirectory(self, "Where to make it", self.location.text())
        if folder:
            self.location.setText(folder)

    def problem(self):
        if not self.title.text().strip():
            return "Give the game a name."
        if not Path(self.location.text().strip()).expanduser().is_absolute():
            return "Choose the folder to make it in."
        try:
            if self.folder.exists() and (not self.folder.is_dir() or any(self.folder.iterdir())):
                return f"{self.folder} exists already and is not empty."
        except OSError as e:
            return str(e)
        return None

    def check(self):
        problem = self.problem()
        self.note.setText(problem or f"It will be made in {self.folder}")
        self.create.setEnabled(problem is None)


class Manager(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.setWindowTitle("Saturnadot - Projects")
        self.resize(760, 460)
        self.list = QListWidget()
        self.list.setSpacing(3)
        self.list.itemDoubleClicked.connect(lambda _: self.open())
        self.list.currentItemChanged.connect(lambda *_: self.enable())
        for key in (Qt.Key_Return, Qt.Key_Enter):
            QShortcut(QKeySequence(key), self.list, self.open, context=Qt.WidgetShortcut)

        side = QVBoxLayout()

        def button(text, slot, tip):
            made = QPushButton(text, toolTip=tip)
            made.clicked.connect(lambda _=False: slot())
            side.addWidget(made)
            return made

        self.open_button = button("Open", self.open, "Opens the project chosen in the editor")
        button("New project...", lambda: session.new(self), "Makes an empty project and opens it")
        button("Add existing...", lambda: session.browse(self), "Opens a project's folder that isn't in the list")
        side.addStretch()
        self.remove_button = button("Remove from list", self.remove, "Its files stay where they are")
        across = QHBoxLayout()
        across.addWidget(self.list, 1)
        across.addLayout(side)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>Saturnadot Engine</h2>"))
        layout.addLayout(across)
        self.fill()

    def fill(self):
        self.list.clear()
        for folder in self.session.projects.folders:
            title = project_title(folder)
            item = QListWidgetItem(f"{title or folder.name + ' (not found)'}\n{folder}", self.list)
            item.setData(Qt.UserRole, str(folder))
            if title is None:
                item.setForeground(QColor("#909090"))
        self.list.setCurrentRow(0)
        self.enable()

    def chosen(self):
        item = self.list.currentItem()
        return Path(item.data(Qt.UserRole)) if item else None

    def enable(self):
        folder = self.chosen()
        self.open_button.setEnabled(folder is not None and project_title(folder) is not None)
        self.remove_button.setEnabled(folder is not None)

    def open(self):
        if self.chosen():
            self.session.guard(lambda: self.session.open(self.chosen()), self)

    def remove(self):
        def change():
            self.session.projects.remove(self.chosen())
            self.fill()
        self.session.guard(change, self)


class Session:
    """One window at a time: the manager's, or the editor's with a project."""

    def __init__(self, projects=None):
        self.projects = projects or ProjectList()
        self.window = None

    def guard(self, slot, parent=None):
        try:
            slot()
        except (ProjectError, OSError) as e:
            QMessageBox.warning(parent, "Saturnadot", str(e))

    def may_leave(self):
        return self.window is None or isinstance(self.window, Manager) or self.window.may_leave_project()

    def show(self, window):
        """The new window is shown before the old one goes: with none open the program would end."""
        old, self.window = self.window, window
        window.show()
        if old is not None:
            old.leaving = True
            old.close()
            old.deleteLater()

    def manage(self):
        if self.may_leave():
            self.show(Manager(self))

    def open(self, folder):
        """If it can't be opened, what was open stays."""
        from .editor import Window
        folder = Path(folder).resolve()
        if not (folder / PROJECT_FILE).is_file():
            raise ProjectError(f"{folder}: no {PROJECT_FILE} there")
        if self.may_leave():
            self.show(Window(folder, self))
            self.projects.add(folder)

    def new(self, parent=None):
        dialog = NewProject(self.projects.location, parent)
        if dialog.exec() == QDialog.Accepted:
            self.guard(lambda: self.create(dialog.folder, dialog.title.text().strip()), parent)

    def create(self, folder, title):
        if self.may_leave():
            new_project(folder, title)
            self.projects.location = folder.parent
            self.open(folder)

    def browse(self, parent=None):
        folder = QFileDialog.getExistingDirectory(parent, f"A project's folder, with its {PROJECT_FILE}",
                                                  str(self.projects.location))
        if folder:
            self.guard(lambda: self.open(folder), parent)


def main(folder=None):
    """With no folder, the manager."""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    session = Session()
    if folder is None:
        session.manage()
    else:
        session.open(folder)
    return app.exec()
