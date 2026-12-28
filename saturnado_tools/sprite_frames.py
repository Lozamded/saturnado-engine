"""The Sprite frames panel: the animations of the AnimatedSprite2D chosen, their frames, and a preview that plays."""
import re

from PySide6.QtCore import QElapsedTimer, QEvent, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from . import nodes

TICKS_A_SECOND = 60     # NTSC
NEW_TICKS = 8
REST_MS = 700           # how long the preview stays on the last frame of one that doesn't loop
BACKGROUND = QColor("#303440")
MISSING = QColor(255, 60, 60, 110)


def frame_picture(picture, w, h, frame):
    """A frame cut from the texture as the engine counts them, or None past its end."""
    columns, rows = picture.width() // w, picture.height() // h
    if not 0 <= frame < columns * rows:
        return None
    return picture.copy(frame % columns * w, frame // columns * h, w, h)


class Frames(QWidget):
    """Frames in boxes, each with its number under it. As a strip, dragging one changes its place."""
    chosen = Signal(int, bool)      # a place in the list, and whether Shift was held
    removed = Signal(int)
    dropped = Signal(int, int)      # from a place to another

    GAP, TEXT = 6, 13

    def __init__(self, strip):
        super().__init__()
        self.strip = strip
        self.frames, self.w, self.h, self.picture = [], 16, 16, QPixmap()
        self.current = -1           # the place marked
        self.used = set()           # frames marked as in the animation
        self.playing = -1
        self.pressed = self.over = None
        if strip:
            self.setFocusPolicy(Qt.StrongFocus)

    def show_frames(self, frames, picture, w, h):
        self.frames, self.picture, self.w, self.h = frames, picture, w, h
        self.fit()
        self.update()

    @property
    def scale(self):
        return max(1, min(64 // self.h, 96 // self.w))

    def cell(self):
        return max(24, self.w * self.scale) + self.GAP, self.h * self.scale + self.TEXT + self.GAP

    def columns(self):
        return max(1, len(self.frames)) if self.strip else max(1, self.width() // self.cell()[0])

    def fit(self):
        w, h = self.cell()
        rows = 1 if self.strip else -(-len(self.frames) // self.columns())
        size = QSize(w * self.columns() if self.strip else w, h * max(1, rows))
        if size != self.minimumSize():
            self.setMinimumSize(size)

    def resizeEvent(self, _):
        self.fit()

    def box(self, place):
        w, h = self.cell()
        columns = self.columns()
        return QRect(place % columns * w, place // columns * h, w, h)

    def place_at(self, point):
        w, h = self.cell()
        column, row = int(point.x() // w), int(point.y() // h)
        place = row * self.columns() + column
        return place if 0 <= column < self.columns() and 0 <= place < len(self.frames) else None

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), BACKGROUND)
        for place, frame in enumerate(self.frames):
            box = self.box(place)
            inside = box.adjusted(2, 2, -2, -2)
            if place == self.current:
                painter.fillRect(inside, QColor("#3c6ea8"))
            elif place == self.playing or frame in self.used:
                painter.fillRect(inside, QColor("#46506a"))
            w, h = self.w * self.scale, self.h * self.scale
            picture = QRect(box.x() + (box.width() - w) // 2, box.y() + self.GAP // 2, w, h)
            part = frame_picture(self.picture, self.w, self.h, frame)
            if part is None:
                painter.fillRect(picture, MISSING)
            else:
                painter.drawPixmap(picture, part)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(QRect(box.x(), box.bottom() - self.TEXT - 1, box.width(), self.TEXT), Qt.AlignCenter, str(frame))
        if self.pressed is not None and self.over not in (None, self.pressed):
            box = self.box(self.over)
            x = box.right() if self.over > self.pressed else box.left()
            painter.setPen(QPen(QColor("#ffd040"), 3))
            painter.drawLine(x, box.top(), x, box.bottom())

    def mousePressEvent(self, event):
        place = self.place_at(event.position())
        if place is None:
            return
        if event.button() == Qt.RightButton and self.strip:
            self.removed.emit(place)
        elif event.button() == Qt.LeftButton:
            self.pressed = place if self.strip else None
            self.chosen.emit(place, bool(event.modifiers() & Qt.ShiftModifier))

    def mouseMoveEvent(self, event):
        if self.pressed is not None:
            self.over = self.place_at(event.position())
            self.update()

    def mouseReleaseEvent(self, event):
        start, self.pressed, self.over = self.pressed, None, None
        end = self.place_at(event.position())
        self.update()
        if start is not None and end is not None and end != start:
            self.dropped.emit(start, end)

    def event(self, event):
        # Del is also the window's Delete, which would take the node away.
        if self.strip and event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if self.strip and event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            if 0 <= self.current < len(self.frames):
                self.removed.emit(self.current)
        elif self.strip and self.frames and event.key() in (Qt.Key_Left, Qt.Key_Right):
            step = 1 if event.key() == Qt.Key_Right else -1
            self.chosen.emit(max(0, min(len(self.frames) - 1, self.current + step)), False)
        else:
            super().keyPressEvent(event)


class AnimationList(QListWidget):
    """The names. Del and F2 are for them while the list has the keyboard, and not for the scene's node."""
    remove = Signal()

    def event(self, event):
        if event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Delete, Qt.Key_F2):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.remove.emit()
        elif event.key() == Qt.Key_F2 and self.currentItem():
            self.editItem(self.currentItem())
        else:
            super().keyPressEvent(event)


class Preview(QWidget):
    """Plays the animation at the Saturn's speed."""
    stepped = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(110, 80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.pictures, self.ticks, self.loop = [], 1, True
        self.step, self.playing = 0, True
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self.tick)

    def set(self, pictures, ticks, loop, restart):
        self.pictures, self.ticks, self.loop = pictures, ticks, loop
        if restart or self.step >= len(pictures):
            self.step = 0
            self.clock.start()
        self.run()
        self.update()

    def run(self):
        """The timer is on only while there is something to see move."""
        on = self.playing and self.isVisible() and len(self.pictures) > 1
        if on and not self.timer.isActive():
            self.clock.start()
            self.timer.start()
        elif not on:
            self.timer.stop()

    def showEvent(self, _):
        self.run()

    def hideEvent(self, _):
        self.run()

    def play(self, on):
        self.playing = on
        self.run()

    def show_step(self, step):
        if 0 <= step < len(self.pictures):
            self.step = step
            self.clock.start()
            self.update()

    def tick(self):
        self.advance(self.clock.elapsed())

    def advance(self, elapsed):
        """elapsed: ms since the step shown began."""
        last = self.step == len(self.pictures) - 1
        length = self.ticks * 1000 / TICKS_A_SECOND
        if elapsed < length + (REST_MS if last and not self.loop else 0):
            return
        self.step = 0 if last else self.step + 1
        self.clock.start()
        self.stepped.emit(self.step)
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), BACKGROUND)
        part = self.pictures[self.step] if self.step < len(self.pictures) else None
        if part is None:
            return
        fits = min(self.width() / part.width(), self.height() / part.height())
        scale = int(fits) if fits >= 1 else fits
        w, h = int(part.width() * scale), int(part.height() * scale)
        painter.drawPixmap(QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h), part)


class SpriteFrames(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window_ = window
        self.node = None
        self.name = None            # the animation shown
        self.place = -1             # the frame chosen in it
        self.anchor = None          # the sheet's frame clicked last, for Shift
        self.where = None
        self.filling = False

        self.names = AnimationList()
        self.names.setToolTip("Double click or F2: another name. Del: takes it away. ▶ plays when the scene starts.")
        self.names.currentRowChanged.connect(self.name_chosen)
        self.names.itemChanged.connect(self.name_typed)
        self.names.remove.connect(self.animation_remove)
        left = QVBoxLayout()
        row = QHBoxLayout()
        for text, tip, slot in (("New", "A new animation, with no frames yet", self.animation_new),
                                ("Copy", "Another one with the same frames", self.animation_copy),
                                ("Delete", "Takes the animation away", self.animation_remove)):
            row.addWidget(self.button(text, tip, slot))
        left.addLayout(row)
        left.addWidget(self.names)

        self.strip = Frames(strip=True)
        self.strip.setToolTip("The animation. Drag a frame to move it; Del or a right click takes it away.")
        self.strip.chosen.connect(lambda place, _: self.frame_choose(place))
        self.strip.removed.connect(self.frame_remove)
        self.strip.dropped.connect(self.frame_move)
        self.sheet = Frames(strip=False)
        self.sheet.setToolTip("The picture's frames. Click one to add it to the animation; Shift+click adds all up to it.")
        self.sheet.chosen.connect(self.sheet_clicked)
        self.columns, self.rows = QComboBox(), QComboBox()
        self.columns.setToolTip("How many frames the picture has across. Only the widths the Saturn can draw are here.")
        self.rows.setToolTip("How many frames the picture has down")
        self.columns.activated.connect(lambda _: self.cut("frame_w", self.columns.currentData()))
        self.rows.activated.connect(lambda _: self.cut("frame_h", self.rows.currentData()))
        self.note = QLabel(wordWrap=True)
        middle = QVBoxLayout()
        self.strip_area = self.scrolled(self.strip)
        middle.addWidget(self.strip_area)
        row = QHBoxLayout()
        for widget in (QLabel("Picture: across"), self.columns, QLabel("down"), self.rows):
            row.addWidget(widget)
        row.addWidget(self.note, 1)
        middle.addLayout(row)
        middle.addWidget(self.scrolled(self.sheet), 1)

        self.preview = Preview()
        self.preview.stepped.connect(self.stepped)
        self.play = QPushButton("Pause", checkable=True, checked=True)
        self.play.toggled.connect(self.play_toggled)
        self.ticks = QSpinBox(minimum=1, maximum=999)
        self.ticks.setToolTip("How long each frame is seen, in 1/60 of a second")
        self.ticks.valueChanged.connect(self.ticks_changed)
        self.speed = QLabel()
        self.loop = QCheckBox("Loop")
        self.loop.setToolTip("Starts again when it ends")
        self.loop.toggled.connect(lambda on: self.change(loop=on))
        self.autoplay = QCheckBox("Autoplay")
        self.autoplay.setToolTip("Plays when the scene starts")
        self.autoplay.toggled.connect(self.autoplay_toggled)
        right = QVBoxLayout()
        right.addWidget(self.preview, 1)
        for widgets in ((self.play, self.loop, self.autoplay), (QLabel("Ticks a frame"), self.ticks, self.speed)):
            row = QHBoxLayout()
            for widget in widgets:
                row.addWidget(widget)
            right.addLayout(row)

        panel = QWidget()
        whole = QHBoxLayout(panel)
        whole.setContentsMargins(4, 4, 4, 4)
        for layout, stretch in ((left, 2), (middle, 6), (right, 3)):
            whole.addLayout(layout, stretch)
        self.pages = QStackedWidget()
        self.empty = QLabel("Choose an AnimatedSprite2D in the scene tree", alignment=Qt.AlignCenter, wordWrap=True)
        self.pages.addWidget(self.empty)
        self.pages.addWidget(panel)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)

    def button(self, text, tip, slot):
        button = QPushButton(text)
        button.setToolTip(tip)
        button.clicked.connect(lambda: self.window_.guard(slot))
        return button

    @staticmethod
    def scrolled(widget):
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(widget)
        return area

    # What is shown

    def animations(self):
        return nodes.value(self.node, "animations") if self.node else {}

    def frames(self):
        return nodes.animation_frames(self.animations()[self.name]) if self.name in self.animations() else []

    def show_node(self, node, where):
        """The node chosen, resolved; any other type shows how to use the panel."""
        self.node = node if node["type"] == "AnimatedSprite2D" else None
        if self.node is None:
            self.pages.setCurrentIndex(0)
            self.preview.set([], 1, True, True)
            self.where = None
            return
        self.pages.setCurrentIndex(1)
        if where != self.where:
            self.where, self.name, self.place, self.anchor = where, None, -1, None
        names = list(self.animations())
        if self.name not in names:
            auto = nodes.value(node, "autoplay")
            self.name, self.place = auto if auto in names else names[0] if names else None, -1
        self.fill()

    def fill(self, restart=False):
        self.filling = True
        animations, auto = self.animations(), nodes.value(self.node, "autoplay")
        self.names.clear()
        for name in animations:
            item = QListWidgetItem(f"▶ {name}" if name == auto else name)
            item.setData(Qt.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            self.names.addItem(item)
            if name == self.name:
                self.names.setCurrentItem(item)

        w, h = nodes.value(self.node, "frame_w"), nodes.value(self.node, "frame_h")
        picture = self.window_.viewport.pixmap(nodes.value(self.node, "texture"))
        count = (picture.width() // w) * (picture.height() // h)
        frames = self.frames()
        self.place = min(self.place, len(frames) - 1)
        self.strip.current, self.strip.playing = self.place, -1
        self.strip.show_frames(frames, picture, w, h)
        bar = self.strip_area.horizontalScrollBar().sizeHint().height()
        self.strip_area.setFixedHeight(self.strip.cell()[1] + bar + 4)
        self.sheet.used = set(frames)
        self.sheet.show_frames(list(range(count)), picture, w, h)
        self.cuts_fill(picture, w, h)
        self.note.setText(self.problem(picture, w, h, count))

        animation = animations.get(self.name)
        for widget in (self.ticks, self.loop, self.autoplay, self.play, self.sheet):
            widget.setEnabled(animation is not None)
        ticks, loop = (animation["ticks"], animation.get("loop", True)) if animation else (NEW_TICKS, True)
        self.ticks.setValue(ticks)
        self.speed.setText(f"= {TICKS_A_SECOND / max(1, ticks):.1f} a second")
        self.loop.setChecked(loop)
        self.autoplay.setChecked(self.name is not None and self.name == auto)
        self.preview.set([frame_picture(picture, w, h, f) for f in frames], max(1, ticks), loop, restart)
        self.filling = False

    def cuts_fill(self, picture, w, h):
        """Only cuts into whole frames that the VDP1 can draw, and the one in use whatever it is."""
        for box, side, now, step, most in ((self.columns, picture.width(), w, 8, 504), (self.rows, picture.height(), h, 1, 255)):
            box.clear()
            sizes = [n for n in range(step, min(side, most) + 1, step) if side % n == 0 and (n >= 8 or n == now)]
            for size in sorted(sizes, reverse=True):
                box.addItem(f"{side // size} ({size} dots)", size)
            if now not in sizes:
                box.insertItem(0, f"? ({now} dots)", now)
            box.setCurrentIndex(box.findData(now))
            box.setEnabled(side > 0)

    def problem(self, picture, w, h, count):
        if picture.isNull():
            return "<b>Choose its texture in the inspector</b>"
        if picture.width() % w or picture.height() % h or w % 8:
            return f"<b>{picture.width()}x{picture.height()} isn't whole frames of {w}x{h}: choose how many</b>"
        if self.name is None:
            return "Press New to make its first animation"
        if not self.frames():
            return "<b>Click the frames below, in order, to fill it</b>"
        if max(self.frames()) >= count:
            return "<b>The red frames aren't in the picture</b>"
        return ""

    def stepped(self, step):
        self.strip.playing = step
        self.strip.update()

    # What it changes: each a step of the editor's undo

    def put(self, props, key=None):
        """key: changes in a row with one key undo as one."""
        self.window_.name_commit()
        self.window_.document.set_props(props, key)
        self.window_.sprite_changed()

    def change(self, frames=None, **values):
        if self.filling or self.name not in self.animations():
            return
        old = self.animations()[self.name]
        made = nodes.animation(self.frames() if frames is None else frames,
                               values.get("ticks", old["ticks"]), values.get("loop", old.get("loop", True)))
        self.put({"animations": {**self.animations(), self.name: made}},
                 ("ticks", self.name) if "ticks" in values else None)

    def unique(self, stem):
        names, number = self.animations(), 2
        name = stem
        while name in names:
            name, number = f"{stem}{number}", number + 1
        return name

    def animation_new(self, frames=(), ticks=NEW_TICKS, loop=True, stem="new"):
        name = self.unique(stem)
        first = not self.animations()
        self.name, self.place, self.anchor = name, -1, None
        props = {"animations": {**self.animations(), name: nodes.animation(list(frames), ticks, loop)}}
        if first:
            props["autoplay"] = name        # as nothing else could be
        self.put(props)
        self.names.setFocus()
        self.names.editItem(self.names.currentItem())

    def animation_copy(self):
        if self.name in self.animations():
            old = self.animations()[self.name]
            self.animation_new(self.frames(), old["ticks"], old.get("loop", True), self.name)

    def animation_remove(self):
        names = list(self.animations())
        if self.name not in names:
            return
        gone, at = self.name, names.index(self.name)
        rest = {n: a for n, a in self.animations().items() if n != gone}
        props = {"animations": rest}
        if nodes.value(self.node, "autoplay") == gone:
            props["autoplay"] = ""
        self.name, self.place = (list(rest)[min(at, len(rest) - 1)] if rest else None), -1
        self.put(props)
        self.window_.animation_used(gone, "is gone")

    def name_chosen(self, row):
        if not self.filling and row >= 0:
            self.name, self.place, self.anchor = self.names.item(row).data(Qt.UserRole), -1, None
            # Not inside the list's own signal: it would be made again under its feet.
            QTimer.singleShot(0, lambda: self.node and self.fill(restart=True))

    def name_typed(self, item):
        if self.filling:
            return
        old, new = item.data(Qt.UserRole), item.text().removeprefix("▶").strip()
        QTimer.singleShot(0, lambda: self.window_.guard(lambda: self.rename(old, new)))

    def rename(self, old, new):
        if self.node is None or old not in self.animations():
            return
        if new == old or not re.fullmatch(r"[\w-]+", new) or new in self.animations():
            if new != old:
                self.window_.statusBar().showMessage(
                    f"There is another animation called {new}" if new in self.animations()
                    else "An animation's name is letters, numbers, _ and -", 6000)
            self.fill()
            return
        props = {"animations": {new if n == old else n: a for n, a in self.animations().items()}}
        if nodes.value(self.node, "autoplay") == old:
            props["autoplay"] = new
        self.name = new
        self.put(props)
        self.window_.animation_used(old, f"is now {new}")

    def frame_choose(self, place):
        self.place = self.strip.current = place
        self.strip.update()
        self.preview.show_step(place)

    def frame_remove(self, place):
        frames = self.frames()
        del frames[place]
        self.place = min(place, len(frames) - 1)
        self.change(frames)

    def frame_move(self, start, end):
        frames = self.frames()
        frames.insert(end, frames.pop(start))
        self.place = end
        self.change(frames)

    def sheet_clicked(self, frame, shift):
        """After the frame chosen in the animation, or at its end."""
        if self.name not in self.animations():
            return
        added = [frame]
        if shift and self.anchor is not None and self.anchor != frame:
            step = 1 if frame > self.anchor else -1
            added = list(range(self.anchor + step, frame + step, step))
        self.anchor = frame
        frames = self.frames()
        at = self.place + 1 if self.place >= 0 else len(frames)
        self.place = at + len(added) - 1
        self.change(frames[:at] + added + frames[at:])

    def cut(self, name, size):
        if size != nodes.value(self.node, name):
            self.put({name: size})

    def ticks_changed(self, ticks):
        self.change(ticks=ticks)

    def autoplay_toggled(self, on):
        if not self.filling and self.name:
            self.put({"autoplay": self.name if on else ""})

    def play_toggled(self, on):
        self.play.setText("Pause" if on else "Play")
        self.preview.play(on)
