"""This editor's own settings: of this computer, for every project, and in no project's files."""
import json
import os
import shlex
import shutil
from pathlib import Path

from PySide6.QtCore import QProcess, QStandardPaths, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton)

from .project import ProjectError

DESKTOP = "The desktop's own"
# Those offered, if this computer has them.
KNOWN = ("code", "codium", "zed", "subl", "kate", "kwrite", "gnome-text-editor", "gedit", "geany", "mousepad", "gvim", "emacs",
         *(("notepad++", "notepad") if os.name == "nt" else ()))        # elsewhere notepad is Wine's


def config_folder():
    return Path(os.environ.get("SATURNADOT_CONFIG") or Path(
        QStandardPaths.writableLocation(QStandardPaths.GenericConfigLocation)) / "saturnadot")


def settings_read():
    try:
        settings = json.loads((config_folder() / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):       # the first time, or a damaged file: begin again
        settings = {}
    return settings if isinstance(settings, dict) else {}


def settings_write(settings):
    path = config_folder() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    part.replace(path)


def command(text):
    """[the program's path, its options]; the text is a program, or one with options, as in a terminal."""
    text = text.strip()
    if Path(text).is_file():            # a path with spaces needs no quotes
        parts = [text]
    else:
        try:
            parts = shlex.split(text, posix=os.name != "nt")
        except ValueError:
            raise ProjectError(f"{text}: a quote is left open") from None
        if os.name == "nt":             # there \ is a path's, and the quotes stay
            parts = [part.strip('"') for part in parts]
    program = shutil.which(parts[0]) if parts else None
    if program is None:
        raise ProjectError(f"There is no program {parts[0] if parts else text!r} in this computer")
    return [program, *parts[1:]]


def script_open(path):
    """In the text editor chosen, or in the desktop's own."""
    text = settings_read().get("text_editor")
    if not text or not isinstance(text, str):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        return
    try:
        program, *options = command(text)
    except ProjectError as e:
        raise ProjectError(f"{e}. Choose another text editor in Edit > Editor settings") from None
    if not QProcess.startDetached(program, [*options, str(path)], str(Path(path).parent))[0]:
        raise ProjectError(f"{program} couldn't be started. Choose another text editor in Edit > Editor settings")


class EditorSettings(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editor settings")
        self.setMinimumWidth(520)
        self.text_editor = QComboBox(editable=True)
        self.text_editor.setToolTip("What opens the scripts. Choose one found here, or write a command: the script goes at its end")
        self.text_editor.addItem(DESKTOP)
        self.text_editor.addItems([program for program in KNOWN if shutil.which(program)])
        self.text_editor.setCurrentText(str(settings_read().get("text_editor") or DESKTOP))
        browse = QPushButton("Browse...", autoDefault=False)
        browse.clicked.connect(self.browse)
        line = QHBoxLayout()
        line.addWidget(self.text_editor, 1)
        line.addWidget(browse)
        self.note = QLabel(wordWrap=True)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form = QFormLayout(self)
        form.addRow("Text editor", line)
        form.addRow(self.note)
        form.addRow(self.buttons)
        self.text_editor.currentTextChanged.connect(self.check)
        self.check()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "The text editor's program", "" if os.name == "nt" else "/usr/bin")
        if path:
            self.text_editor.setCurrentText(path)

    def chosen(self):
        """The command, or nothing for the desktop's own."""
        text = self.text_editor.currentText().strip()
        return "" if text == DESKTOP else text

    def check(self, *_):
        problem = None
        if self.chosen():
            try:
                command(self.chosen())
            except ProjectError as e:
                problem = str(e)
        self.note.setText(problem or "It opens the scripts, in every project. One that runs in a terminal needs the terminal's "
                                     "command too, as in: konsole -e vim")
        self.buttons.button(QDialogButtonBox.Save).setEnabled(problem is None)

    def save(self):
        settings = settings_read()
        settings["text_editor"] = self.chosen()
        settings_write(settings)
