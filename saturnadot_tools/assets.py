"""The Assets tab: the pictures and sounds of the project, in their folders. What moves here, the scenes follow."""
import shutil
import tempfile
import wave
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QEvent, QFile, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QStyle, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import sounds
from .audio import is_ogg, is_track, ogg_seconds
from .compiler import Compiler
from .icons import icon
from .project import ASSET_KINDS, ProjectError, file_name, scene_files

ICON = 32               # the pictures, to be told apart
SMALL_ICON = 16         # the folders and the sounds
COUNTED = 1 << 20       # the colours of a picture with more dots than this aren't counted: it takes long
USES_SHOWN = 6


def trash(path):
    """To the system's trash: nothing here deletes for good."""
    if not QFile(str(path)).moveToTrash():
        raise ProjectError(f"{path.name} couldn't go to the trash, so it stays where it is")


def about(path):
    """What a file is, in a few words, and in a few more."""
    size = f"{path.stat().st_size / 1024:.1f} KB"
    try:
        if is_ogg(path):
            length = f"{ogg_seconds(path):.2f} s"
            return length, f"{length}, music: a track of the disc, compressed here, {path.stat().st_size / (1 << 20):.1f} MB"
        if path.suffix.lower() == ".wav":
            with wave.open(str(path)) as sound:
                length = f"{sound.getnframes() / sound.getframerate():.2f} s"
                if is_track(sound):
                    return length, f"{length}, music: a track of the disc, {path.stat().st_size / (1 << 20):.1f} MB"
                return length, f"{length}, {sound.getframerate()} Hz, {'stereo' if sound.getnchannels() == 2 else 'mono'}, {size}"
        with Image.open(path) as picture:
            side = f"{picture.width}x{picture.height}"
            if picture.width * picture.height > COUNTED:
                return side, f"{side}, {size}"
            colors = len(Compiler._colors(picture.convert("RGBA")))
            return side, f"{side}, {colors} colour{'' if colors == 1 else 's'}, {size}"
    except (OSError, EOFError, wave.Error, ZeroDivisionError):
        return "?", f"It can't be read, {size}"


class Tree(QTreeWidget):
    """Files dropped from outside are copied in; a file or a folder dragged goes to the folder under the mouse."""
    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setHeaderHidden(True)
        self.setColumnCount(2)
        self.setIconSize(QSize(ICON, ICON))
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDropIndicatorShown(False)

    def folder_at(self, point):
        item = self.itemAt(point)
        if item is None:
            return "assets"
        path = item.data(0, Qt.UserRole)
        return path if self.panel.is_folder(path) else Path(path).parent.as_posix()

    def wanted(self, event):
        """What to do with a drop there, or None."""
        folder = self.folder_at(event.position().toPoint())
        if event.source() is self:
            path = self.panel.current()
            if path and folder != Path(path).parent.as_posix() and not f"{folder}/".startswith(f"{path}/"):
                return folder, lambda: self.panel.move(path, f"{folder}/{Path(path).name}")
        elif event.source() is None:
            files = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
            if files:
                return folder, lambda: self.panel.add(files, folder)
        return None

    def dragEnterEvent(self, event):
        event.setAccepted(event.source() is self or event.source() is None and event.mimeData().hasUrls())

    def dragMoveEvent(self, event):
        wanted = self.wanted(event)
        event.setAccepted(wanted is not None)
        if wanted:
            self.panel.window_.statusBar().showMessage(f"To {wanted[0]}", 2000)

    def dropEvent(self, event):
        wanted = self.wanted(event)
        # The files stay where they come from, and Qt must not take the row away by itself.
        event.setDropAction(Qt.IgnoreAction if event.source() is self else Qt.CopyAction)
        event.accept()
        self.setState(QAbstractItemView.NoState)
        if wanted:          # after the drag has ended: a message box inside it would hold the mouse
            QTimer.singleShot(0, self, lambda: self.panel.window_.guard(wanted[1]))


class FileField(QPushButton):
    """A node's picture or sound, in the inspector: a click looks for another, and one of the Assets list can be dropped on it."""
    def __init__(self, text, assets, kind, give):
        super().__init__(text)
        self.assets, self.give = assets, give
        self.suffixes = (".png",) if kind == "image" else (".wav", ".ogg")
        self.setAcceptDrops(True)

    def given(self, event):
        """The file dragged, or None if it isn't of this kind."""
        path = self.assets.current() if event.source() is self.assets.tree else None
        return path if path and path.lower().endswith(self.suffixes) and not self.assets.is_folder(path) else None

    def dragEnterEvent(self, event):
        path = self.given(event)
        event.setAccepted(path is not None)
        if path:
            self.assets.window_.statusBar().showMessage(f"Gives it {path}", 2000)

    def dragMoveEvent(self, event):
        event.setAccepted(self.given(event) is not None)

    def dropEvent(self, event):
        path = self.given(event)
        event.setDropAction(Qt.IgnoreAction)    # a move would take the row out of the list
        event.accept()
        if path:                                # after the drag has ended: to convert it, a window opens
            QTimer.singleShot(0, self, lambda: self.give(path))


class Assets(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.shown = None           # what the tree was made from
        self.known = {}             # path: (stamp, its icon, its size, all about it)
        self.scenes = {}            # path: (stamp, the files it uses)
        self.closed = set()         # the folders closed by hand
        self.tree = Tree(self)
        self.tree.setToolTip("Drop files here to copy them in. Drag one to a folder to move it, or to a node's sound or "
                             "texture in the inspector, or to a node of the Scene tree, or a picture onto the scene. Right click for the rest.")
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(lambda point: self.menu(point).exec(self.tree.viewport().mapToGlobal(point)))
        self.tree.itemDoubleClicked.connect(lambda item: self.open(item.data(0, Qt.UserRole)))
        self.tree.currentItemChanged.connect(self.details_show)
        self.tree.itemCollapsed.connect(lambda item: self.closed.add(item.data(0, Qt.UserRole)))
        self.tree.itemExpanded.connect(lambda item: self.closed.discard(item.data(0, Qt.UserRole)))
        self.filter = QLineEdit(placeholderText="Find...", clearButtonEnabled=True)
        self.filter.textChanged.connect(self.filter_apply)
        self.import_button, self.folder_button = QPushButton("Import"), QPushButton("New folder")
        self.import_button.setToolTip("Pictures and sounds from the PC, into the project")
        self.import_menu = QMenu(self)
        self.import_menu.aboutToShow.connect(lambda: self.import_menu_fill(self.import_menu))
        self.import_button.setMenu(self.import_menu)
        self.folder_button.clicked.connect(lambda: window.guard(self.folder_new))
        self.details = QLabel(wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        self.details.setTextFormat(Qt.PlainText)
        self.lost = QLabel(wordWrap=True)
        self.lost.setTextFormat(Qt.PlainText)
        self.lost.setStyleSheet("color: #e08030")
        self.find_button = QPushButton("Find them")
        self.find_button.setToolTip("Looks for files of the same name in the folders here, and the scenes use those")
        self.find_button.clicked.connect(lambda: window.guard(self.find_lost))
        top = QHBoxLayout()
        top.addWidget(self.import_button)
        top.addWidget(self.folder_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addLayout(top)
        layout.addWidget(self.lost)
        layout.addWidget(self.find_button)
        layout.addWidget(self.filter)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.details)
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        """Files may have changed in another program."""
        if event.type() == QEvent.WindowActivate:
            QTimer.singleShot(0, self, self.fill)
        return False

    # What is shown

    def full(self, path):
        return self.window_.project.folder / path

    def is_folder(self, path):
        return self.full(path).is_dir()

    def current(self):
        item = self.tree.currentItem()
        return item.data(0, Qt.UserRole) if item else None

    def folder(self):
        """The one chosen, or that of the file chosen."""
        path = self.current()
        if path is None or not self.full(path).exists():
            return "assets"
        return path if self.is_folder(path) else Path(path).parent.as_posix()

    def fill(self):
        project = self.window_.project
        files = {path: self.full(path).stat().st_mtime_ns for path in project.asset_paths()}
        folders = project.asset_folders()
        if (files, folders) != self.shown:
            self.shown = files, folders
            path = self.current()
            closed = set(self.closed)
            self.tree.clear()
            items = {"assets": self.tree.invisibleRootItem()}
            folder_icon = self.small_icon(QStyle.SP_DirIcon)
            for folder in folders[1:]:
                items[folder] = self.row(items, folder, folder_icon, "")
            for file, stamp in files.items():
                if self.known.get(file, (None,))[0] != stamp:
                    self.known[file] = (stamp, self.icon(file), *about(self.full(file)))
                self.row(items, file, *self.known[file][1:3])
            for folder in folders[1:]:
                items[folder].setExpanded(folder not in closed)
            self.closed = closed
            self.tree.resizeColumnToContents(0)
            self.filter_apply()
            self.select(path)
        self.lost_show()
        if self.isVisible():
            self.details_show()

    def row(self, items, path, icon, size):
        item = QTreeWidgetItem(items[Path(path).parent.as_posix()], [Path(path).name, size])
        item.setData(0, Qt.UserRole, path)
        item.setIcon(0, icon)
        item.setForeground(1, self.palette().placeholderText())
        return item

    def small_icon(self, which):
        return QIcon(self.style().standardIcon(which).pixmap(QSize(SMALL_ICON, SMALL_ICON), self.devicePixelRatioF()))

    def icon(self, path):
        if path.lower().endswith((".wav", ".ogg")):
            return self.small_icon(QStyle.SP_MediaVolume)
        picture = QPixmap(str(self.full(path)))
        if picture.isNull():
            return self.style().standardIcon(QStyle.SP_MessageBoxWarning)
        return QIcon(picture.scaled(ICON, ICON, Qt.KeepAspectRatio, Qt.FastTransformation)
                     if max(picture.width(), picture.height()) > ICON else picture)

    def items(self):
        def walk(item):
            for i in range(item.childCount()):
                yield item.child(i)
                yield from walk(item.child(i))
        return list(walk(self.tree.invisibleRootItem()))

    def paths(self):
        return [item.data(0, Qt.UserRole) for item in self.items()]

    def select(self, path):
        for item in self.items():
            if item.data(0, Qt.UserRole) == path:
                self.tree.setCurrentItem(item)

    def filter_apply(self, *_):
        text = self.filter.text().strip().lower()
        for item in reversed(self.items()):         # what is in a folder, before the folder
            inside = any(not item.child(i).isHidden() for i in range(item.childCount()))
            item.setHidden(bool(text) and text not in item.text(0).lower() and not inside)

    def lost_files(self):
        """{file that a scene uses and isn't there: where one of its name is, or None if none or several have it}"""
        lost = {file: None for _, _, file in self.all_uses() if not self.full(file).is_file()}
        for file in lost:
            same = [path for path in self.window_.project.asset_paths() if Path(path).name == Path(file).name]
            lost[file] = same[0] if len(same) == 1 else None
        return lost

    def lost_show(self):
        try:
            lost = self.lost_files()
        except ProjectError:            # a scene that can't be read: who opens or builds it says so
            lost = {}
        found = sum(new is not None for new in lost.values())
        self.lost.setVisible(bool(lost))
        self.find_button.setVisible(bool(found))
        self.lost.setText("Not where the scenes have them: " + ", ".join(
            f"{file} ({self.uses_text([file])})" for file in lost) if lost else "")
        self.find_button.setText(f"Find them ({found} of {len(lost)})")

    def find_lost(self):
        self.window_.files_free()
        self.window_.name_commit()
        lost = self.lost_files()
        moves = [(old, new) for old, new in lost.items() if new]
        changed = self.window_.project.assets_moved(moves)
        for old, new in moves:
            self.window_.file_renamed(old, new)
        self.done("Found: " + ", ".join(f"{old} is {new}" for old, new in moves)
                  + (f"; changed: {', '.join(changed)}" if changed else ""))

    def uses(self, paths):
        """[(scene, node)] with any of these files."""
        return list(dict.fromkeys((scene, node) for scene, node, file in self.all_uses() if file in paths))

    def all_uses(self):
        """[(scene, node, file)]; in the scene that is open, as it is now and as it was saved."""
        project, document, found = self.window_.project, self.window_.document, []
        for scene in project.scene_paths():
            stamp = self.full(scene).stat().st_mtime_ns
            if self.scenes.get(scene, (None,))[0] != stamp:
                self.scenes[scene] = stamp, list(scene_files(project.load_scene(scene)))
            files = self.scenes[scene][1]
            if document is not None and document.path == scene:
                files = files + [use for use in scene_files(document.scene) if use not in files]
            found += [(scene, node, file) for file, node in files]
        return found

    def uses_text(self, paths):
        uses = [f"{node} ({Path(scene).stem})" for scene, node in self.uses(paths)]
        return ", ".join(uses[:USES_SHOWN]) + (f" and {len(uses) - USES_SHOWN} more" if len(uses) > USES_SHOWN else "")

    def inside(self, path):
        """The files that go with it: itself, or all in the folder."""
        return [p for p in self.window_.project.asset_paths() if p == path or p.startswith(f"{path}/")]

    def details_show(self, *_):
        path = self.current()
        if path is None or not self.full(path).exists():
            return self.details.setText("")
        if self.is_folder(path):
            count = len(self.inside(path))
            return self.details.setText(f"{path}: {count} file{'' if count == 1 else 's'}")
        try:
            used = self.uses_text([path])
        except ProjectError as e:           # a scene that can't be read
            return self.details.setText(str(e))
        self.details.setText(f"{path}\n{self.known[path][3]}\n" + (f"Used by {used}" if used else "No scene uses it"))

    # What is done

    def menu(self, point):
        item = self.tree.itemAt(point)
        menu, guard = QMenu(self), self.window_.guard
        if item:
            self.tree.setCurrentItem(item)
        path = self.current() if item else None
        if path:
            if not self.is_folder(path):
                menu.addAction("Open", lambda: self.open(path))
                menu.addAction("Duplicate", lambda: guard(lambda: self.duplicate(path)))
                if path.lower().endswith((".wav", ".ogg")):
                    menu.addAction("Convert...", lambda: guard(self.sound_again))
            menu.addAction("Rename...", lambda: guard(lambda: self.rename(path)))
            places = menu.addMenu("Move to")
            for folder in self.window_.project.asset_folders():
                if folder != Path(path).parent.as_posix() and not f"{folder}/".startswith(f"{path}/"):
                    places.addAction(folder, lambda folder=folder: guard(
                        lambda: self.move(path, f"{folder}/{Path(path).name}")))
            places.setEnabled(not places.isEmpty())
            menu.addAction("Delete...", lambda: guard(lambda: self.delete(path)))
            menu.addSeparator()
        folder = self.folder() if path else "assets"
        self.import_menu_fill(menu.addMenu("Import"), folder)
        menu.addAction("New folder...", lambda: guard(lambda: self.folder_new(folder)))
        menu.addAction("Show in the file manager", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.full(folder)))))
        return menu

    def open(self, path):
        if not self.is_folder(path):
            self.window_.file_open(path)

    def done(self, text, path=None):
        self.window_.log.appendPlainText(text)
        self.window_.statusBar().showMessage(text, 10000)
        self.window_.refresh()
        if path:
            self.select(path)

    def import_menu_fill(self, menu, folder=None):
        menu.clear()
        menu.setToolTipsVisible(True)
        guard, chosen = self.window_.guard, self.current() or ""
        menu.addAction(icon("Sprite2D"), "Pictures and sounds...", lambda: guard(lambda: self.import_choose(folder))).setToolTip(
            "Copies them into the project. The sounds that the Saturn can't play as they are, it converts")
        menu.addAction(icon("AudioPlayer"), "Sounds and music...", lambda: guard(lambda: self.sound_choose(folder))).setToolTip(
            "MP3, OGG, WAV, FLAC and others, from the PC: it makes them into what the Saturn plays. Whole songs too")
        menu.addSeparator()
        again = menu.addAction(icon("settings"), "Convert the sound chosen...", lambda: guard(self.sound_again))
        again.setToolTip("The one chosen in this list: to cut it, compress it, or make it smaller")
        again.setEnabled(chosen.lower().endswith((".wav", ".ogg")))

    def import_choose(self, folder=None):
        self.window_.files.setCurrentWidget(self)
        files, _ = QFileDialog.getOpenFileNames(self, "Import", "", "Pictures and sounds (*.png *.PNG " + sounds.FILTER.split("(")[1])
        if files:
            self.add(files, folder or self.folder())

    def add(self, files, folder, convert=False):
        """Copies of these go in; the paths they have there. The sounds that the Saturn can't play as they are, or with convert
        all of them, are made into others first."""
        self.window_.files_free()
        files = [Path(file) for file in files]
        change = [file for file in files if file.suffix.lower() in sounds.KINDS and file.is_file() and
                  (convert or not sounds.fits(file))]
        if not change:
            return self.put(files, folder)
        again = [file.resolve() for file in change]
        others = [self.full(path) for path in self.window_.project.asset_paths() if path.lower().endswith(".wav")]
        used = sum(sounds.file_memory(file) for file in others if file.resolve() not in again)
        dialog = sounds.SoundImport(change, used, self.window_)
        try:
            if dialog.exec() != QDialog.Accepted:
                return []
            with tempfile.TemporaryDirectory() as made:
                return self.put([file for file in files if file not in change] + dialog.write(made), folder, made)
        finally:
            dialog.deleteLater()

    def sound_choose(self, folder=None):
        self.window_.files.setCurrentWidget(self)
        files, _ = QFileDialog.getOpenFileNames(self, "Import sounds and music", "", sounds.FILTER)
        if files:
            self.add(files, folder or self.folder(), convert=True)

    def sound_again(self):
        path = self.current()
        if path is None or not path.lower().endswith((".wav", ".ogg")):
            raise ProjectError("Choose a sound in this list first")
        added = self.add([self.full(path)], self.folder(), convert=True)
        new = added[0] if added else path
        if new != path and Path(new).with_suffix("") == Path(path).with_suffix(""):     # a WAV that is an OGG now, or back
            self.window_.name_commit()
            changed = self.window_.project.assets_moved([(path, new)])
            self.window_.file_renamed(path, new)
            trash(self.full(path))
            self.done(f"{path} is now {new}" + (f"; changed too: {', '.join(changed)}" if changed else ""), new)

    def put(self, files, folder, made=None):
        """made: the folder of those just converted."""
        added, left = [], []
        for source in files:
            if source.suffix.lower() not in ASSET_KINDS or not source.is_file():
                left.append(source.name)
                continue
            path = f"{folder}/{file_name(source.stem)}{source.suffix.lower()}"
            target = self.full(path)
            if target.exists() and not target.samefile(source):
                if QMessageBox.question(self, "Import", f"{path} exists already. Replace it with "
                                        f"{'the one just converted' if made and source.is_relative_to(made) else source}?\n\n"
                                        "What uses it will have the new one, and the old one goes to the trash."
                                        ) != QMessageBox.Yes:
                    continue
                trash(target)
            if not target.exists():
                shutil.copyfile(source, target)
            added.append(path)
        if added:
            self.done(f"In the project now: {', '.join(added)}", added[-1])
        if left:
            raise ProjectError(f"Left out: {', '.join(left)}. They aren't PNG pictures, nor sounds")
        return added

    def folder_new(self, folder=None):
        folder = folder or self.folder()
        name, ok = QInputDialog.getText(self, "New folder", f"Name, in {folder}:")
        if not ok:
            return
        path = f"{folder}/{file_name(name)}"
        if self.full(path).exists():
            raise ProjectError(f"{path} exists already")
        self.full(path).mkdir()
        self.done(f"Made {path}", path)

    def rename(self, path):
        if not self.is_folder(path):
            return self.window_.file_rename(path)
        name, ok = QInputDialog.getText(self, "Rename", f"New name for {path}:", text=Path(path).name)
        if ok:
            self.move(path, f"{Path(path).parent.as_posix()}/{file_name(name)}")

    def move(self, old, new):
        self.window_.files_free()
        if new == old:
            return
        self.window_.name_commit()
        moves, changed = self.window_.project.asset_move(old, new)
        for a, b in moves:
            self.window_.file_renamed(a, b)
        self.done(f"{old} is now {new}" + (f"; changed too: {', '.join(changed)}" if changed else ""), new)

    def duplicate(self, path):
        self.window_.files_free()
        source = Path(path)
        number = 2
        while self.full(copy := source.with_name(f"{source.stem}_{number}{source.suffix}")).exists():
            number += 1
        shutil.copyfile(self.full(path), self.full(copy))
        self.done(f"Made {copy.as_posix()}", copy.as_posix())

    def delete(self, path):
        self.window_.files_free()
        files = self.inside(path)
        used = self.uses_text(files)
        text = f"Move {path}" + (f" and the {len(files)} files in it" if self.is_folder(path) and files else "") + " to the trash?"
        if used:
            text += f"\n\nIn use: {used}. The game won't build until they have another."
        if QMessageBox.question(self, "Delete", text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            trash(self.full(path))
            self.done(f"{path} is in the trash")
