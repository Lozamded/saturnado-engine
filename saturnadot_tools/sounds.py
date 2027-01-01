"""Sounds from the PC, made into what the Saturn plays: a mono WAV of 8 or 16 bits for a sound, and for music a stereo one,
which goes on the disc as a CD's track. FFmpeg reads and writes them."""
import array
import shutil
import sys
import tempfile
import wave
from pathlib import Path

from PySide6.QtCore import QProcess, QRectF, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPushButton, QVBoxLayout, QWidget)

from .audio import TRACK_LEAST, ffmpeg, is_track
from .project import ProjectError, file_name

KINDS = (".wav", ".mp3", ".ogg", ".oga", ".opus", ".flac", ".m4a", ".aac", ".wma", ".aif", ".aiff")
FILTER = f"Sounds ({' '.join(f'*{kind} *{kind.upper()}' for kind in KINDS)})"
RATE = 44100            # what is read is kept at the most the Saturn plays
ROOM = 500 * 1024       # its 512 KB of sound memory, less the sound driver
SHORT = 65536           # samples that a slot plays by itself: a longer sound takes a ring of 8,193 more, beside it
LONGEST = 900           # seconds read of a file
LOUD = 29000            # a sample's top, once raised: some room under 32,767, as a new rate can go a bit over
SILENCE = 300           # samples under this, at each end, aren't heard
# rate, bits, what it is for
QUALITIES = [(22050, 16, "Good, for most sounds"), (44100, 16, "The best, twice the size"),
             (22050, 8, "Half the size, with some hiss"), (11025, 8, "The smallest, dull: voices, noises")]
MUSIC = len(QUALITIES)  # the choice after those
# How music is kept in the project: Vorbis's quality, about how many kilobits a second it takes, what it is for
PACKED = [(None, 1411, "None: a WAV, as large as on the disc"), (8, 256, "OGG, light: as good as the original to the ear"),
          (5, 160, "OGG, medium: very good"), (2, 96, "OGG, strong: the smallest, and it can be heard")]


def memory(samples, size):
    """The bytes that a sound takes in the Saturn, with samples of `size` bytes."""
    return (samples + (8193 if samples > SHORT else 0)) * size


def file_memory(path):
    try:
        with wave.open(str(path)) as sound:
            return 0 if is_track(sound) else memory(sound.getnframes(), sound.getsampwidth() * sound.getnchannels())
    except (OSError, EOFError, wave.Error):
        return 0


def fits(path):
    """Whether it is a WAV that the Saturn plays as it is, as a sound."""
    try:
        with wave.open(str(path)) as sound:
            return (sound.getnchannels() == 1 and sound.getsampwidth() in (1, 2) and sound.getframerate() <= RATE and
                    0 < memory(sound.getnframes(), sound.getsampwidth()) <= ROOM)
    except (OSError, EOFError, wave.Error):
        return False


def swapped(samples):
    """FFmpeg's are little endian."""
    if sys.byteorder == "big":
        samples.byteswap()
    return samples


class Sound:
    """A file of the PC, and how to make it."""
    def __init__(self, path):
        self.path = Path(path)
        try:
            self.name = file_name(self.path.stem)
        except ProjectError:
            self.name = "sound"
        raw = ffmpeg("-i", self.path, "-t", LONGEST, "-vn", "-ac", 1, "-ar", RATE, "-f", "s16le", "-")
        self.samples = swapped(array.array("h", raw))
        if not self.samples:
            raise ProjectError(f"{self.path.name} has no sound in it")
        self.quality, self.start, self.end, self.fade = 0, 0.0, self.seconds, 0.0
        self.trim, self.loud, self.packed = True, True, 0
        if self.size() > ROOM:
            self.quality = MUSIC

    @property
    def music(self):
        return self.quality == MUSIC

    @property
    def seconds(self):
        return len(self.samples) / RATE

    def part(self):
        """The first sample that goes in and the one after the last."""
        first, last = int(self.start * RATE), min(len(self.samples), round(self.end * RATE))
        if self.trim:
            heard = lambda i: abs(self.samples[i]) >= SILENCE
            begin = next((i for i in range(first, last) if heard(i)), None)
            if begin is not None:
                end = next(i for i in range(last - 1, begin - 1, -1) if heard(i))
                # 5 ms more at each side, so that neither is cut hard
                first, last = max(first, begin - RATE // 200), min(last, end + 1 + RATE // 200)
        return first, max(first, last)

    def size(self):
        """In the Saturn's sound memory, or on the disc if it is music."""
        first, last = self.part()
        if self.music:
            return (last - first) * 4
        rate, bits, _ = QUALITIES[self.quality]
        return memory(-(-(last - first) * rate // RATE), bits // 8)

    @property
    def suffix(self):
        return ".ogg" if self.music and self.packed else ".wav"

    def kept(self):
        """About what music takes in the project."""
        return self.size() * PACKED[self.packed][1] // PACKED[0][1]

    def problem(self):
        """Why it can't go in, or None."""
        size = self.size()
        if size == 0:
            return "Nothing is left of it: move its start or its end"
        if self.music:
            if size < TRACK_LEAST * RATE * 4:
                return f"A disc's track has {TRACK_LEAST} seconds at least: choose another quality, and it will be a sound"
            return None
        if size > ROOM:
            rate, bits, _ = QUALITIES[self.quality]
            return (f"It takes {size // 1024} KB, and the Saturn's sound memory has {ROOM // 1024} for all: at this quality, "
                    f"{int((ROOM * 8 // bits - 8193) / rate)} seconds at most. Cut it, choose a smaller quality, or "
                    "Music")
        return None

    def write(self, path):
        first, last = self.part()
        if self.music:
            raw = ffmpeg("-i", self.path, "-t", LONGEST, "-vn", "-ac", 2, "-ar", RATE, "-f", "s16le", "-")
            samples = swapped(array.array("h", raw))[first * 2:last * 2]
            channels, rate, bits = 2, RATE, 16
        else:
            samples = self.samples[first:last]
            channels, (rate, bits, _) = 1, QUALITIES[self.quality]
        filters = []
        peak = max(max(samples), -min(samples))
        if self.loud and peak:
            filters.append(f"volume={LOUD / peak:.6f}")
        length = len(samples) / channels / RATE
        filters.append(f"afade=in:d={min(.002, length / 2):.6f}")          # no click as it begins or ends
        fade = min(max(self.fade, .002), length)
        filters.append(f"afade=out:st={length - fade:.6f}:d={fade:.6f}")
        if str(path).endswith(".ogg"):
            codec = ["libvorbis", "-q:a", PACKED[self.packed][0]]
        else:
            codec = ["pcm_s16le" if bits == 16 else "pcm_u8"]
        ffmpeg("-f", "s16le", "-ar", RATE, "-ac", channels, "-i", "-", "-af", ",".join(filters), "-ar", rate, "-c:a",
               *codec, "-map_metadata", -1, "-bitexact", path, data=swapped(samples[:]).tobytes())


class Wave(QWidget):
    """Its shape, with what is left out in grey."""
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 110)
        self.sound, self.tops, self.made = None, [], None

    def show_sound(self, sound):
        self.sound = sound
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#202228"))
        if self.sound is None:
            return
        samples, width = self.sound.samples, max(1, self.width())
        if self.made != (id(self.sound), width):
            edges = [i * len(samples) // width for i in range(width + 1)]
            # Up to 200 samples a column are enough to see it.
            parts = [samples[a:max(b, a + 1):max(1, (b - a) // 200)] for a, b in zip(edges, edges[1:])]
            self.tops = [(max(part), min(part)) for part in parts]
            self.made = (id(self.sound), width)
        first, last = self.sound.part()
        middle, scale = self.height() / 2, (self.height() / 2 - 4) / 32768
        for x, (top, bottom) in enumerate(self.tops):
            inside = first <= x * len(samples) // width < last
            painter.fillRect(QRectF(x, middle - top * scale, 1, max(1, (top - bottom) * scale)),
                             QColor("#40c080" if inside else "#5a5e68"))


class Player(QProcess):
    """Plays a file here with FFmpeg's ffplay, or where it isn't installed, with the desktop's own player."""
    def playing(self):
        return self.state() != QProcess.NotRunning

    def play(self, path, *options):
        self.stop()
        program = shutil.which("ffplay")
        if program is None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self.start(program, ["-nodisp", "-autoexit", "-loglevel", "quiet", *map(str, options), str(path)])

    def stop(self):
        if self.playing():
            self.kill()
            self.waitForFinished(1000)


class SoundImport(QDialog):
    """The files chosen, one by one: each with its own cut and quality. Once accepted, write() makes them."""
    def __init__(self, paths, used=0, parent=None):
        """used: the bytes that the project's other sounds take."""
        super().__init__(parent)
        self.setWindowTitle("Import sounds")
        self.used, self.filling, self.current = used, False, None
        self.temporary = tempfile.TemporaryDirectory()
        self.player = Player(self)
        self.player.finished.connect(lambda *_: self.play_button.setText("Listen"))
        self.sounds, self.failed = [], []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for path in map(Path, paths):
                try:
                    self.sounds.append(Sound(path))
                except ProjectError as e:
                    if shutil.which("ffmpeg") is None:
                        raise
                    self.failed.append(f"{path.name}: {str(e).splitlines()[-1]}")
        finally:
            QApplication.restoreOverrideCursor()
        if not self.sounds:
            raise ProjectError("They can't be read as sounds:\n" + "\n".join(self.failed))

        self.files = QListWidget()
        self.files.addItems([sound.path.name for sound in self.sounds])
        self.files.setMaximumWidth(210)
        self.files.setVisible(len(self.sounds) > 1)
        self.wave = Wave()
        self.name = QLineEdit()
        self.name.setToolTip("The file's name in the project")
        self.quality = QComboBox()
        self.quality.addItems([f"{rate} Hz, {bits} bits: {text}" for rate, bits, text in QUALITIES])
        self.quality.insertSeparator(MUSIC)
        self.quality.addItem("Music: a whole song, from the disc", MUSIC)
        self.quality.setToolTip("Sounds go in the sound memory, and many play at once. Music is a track of the disc, as in a CD: "
                                "it can be long, and one plays at a time")
        self.packed = QComboBox()
        self.packed.addItems([text for *_, text in PACKED])
        self.packed.setToolTip("For music: how its file is kept in the project, and in git. On the disc it takes the same, and the\n"
                               "game runs the same. The build takes it out again, so whoever builds the game needs FFmpeg")
        self.start, self.end, self.fade = (QDoubleSpinBox(decimals=3, singleStep=.05, suffix=" s", maximum=LONGEST) for _ in range(3))
        self.fade.setToolTip("Its last seconds go down to silence")
        self.trim = QCheckBox("Leave out the silence at both ends")
        self.trim.setToolTip("A jump or a hit has to be heard at once, not after a silence")
        self.loud = QCheckBox("Raise it to full volume")
        self.loud.setToolTip("Lower it later with the AudioPlayer's volume, with nothing lost")
        self.play_button = QPushButton("Listen", autoDefault=False)
        self.play_button.setToolTip("As it will be on the Saturn")
        self.play_button.clicked.connect(self.play)
        self.all_button = QPushButton("Same for all", autoDefault=False)
        self.all_button.setToolTip("This quality, fade and options for the other files too; not where it is cut")
        self.all_button.clicked.connect(self.same_for_all)
        self.all_button.setVisible(len(self.sounds) > 1)
        self.note = QLabel(wordWrap=True)
        self.note.setMinimumHeight(self.note.fontMetrics().height() * 4)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Import")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        form = QFormLayout()
        form.addRow("Name", self.name)
        form.addRow("Quality", self.quality)
        form.addRow("Compression", self.packed)
        form.addRow("Start", self.start)
        form.addRow("End", self.end)
        form.addRow("Fade out", self.fade)
        form.addRow("", self.trim)
        form.addRow("", self.loud)
        play = QHBoxLayout()
        play.addWidget(self.play_button)
        play.addWidget(self.all_button)
        play.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(self.wave, 1)
        right.addLayout(play)
        right.addLayout(form)
        right.addWidget(self.note)
        both = QHBoxLayout()
        both.addWidget(self.files)
        both.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.addLayout(both)
        layout.addWidget(self.buttons)

        self.name.textChanged.connect(self.changed)
        self.quality.currentIndexChanged.connect(self.changed)
        self.packed.currentIndexChanged.connect(self.changed)
        for field in (self.start, self.end, self.fade):
            field.valueChanged.connect(self.changed)
        for field in (self.trim, self.loud):
            field.toggled.connect(self.changed)
        self.files.currentRowChanged.connect(self.choose)
        self.files.setCurrentRow(0)
        self.finished.connect(lambda _: self.stop())

    def choose(self, row):
        self.stop()
        sound = self.current = self.sounds[row]
        self.filling = True
        self.name.setText(sound.name)
        self.quality.setCurrentIndex(sound.quality + sound.music)       # past the separator
        self.packed.setCurrentIndex(sound.packed)
        for field in (self.start, self.end, self.fade):
            field.setMaximum(sound.seconds + .001)
        self.start.setValue(sound.start)
        self.end.setValue(sound.end)
        self.fade.setValue(sound.fade)
        self.trim.setChecked(sound.trim)
        self.loud.setChecked(sound.loud)
        self.filling = False
        self.show_size()

    def changed(self, *_):
        if self.filling:
            return
        sound = self.current
        sound.name, sound.quality = self.name.text(), min(self.quality.currentIndex(), MUSIC)
        sound.start, sound.end, sound.fade = self.start.value(), self.end.value(), self.fade.value()
        sound.trim, sound.loud, sound.packed = self.trim.isChecked(), self.loud.isChecked(), self.packed.currentIndex()
        self.show_size()

    def same_for_all(self):
        for sound in self.sounds:
            sound.quality, sound.trim, sound.loud = self.current.quality, self.current.trim, self.current.loud
            sound.packed = self.current.packed
            sound.fade = min(self.current.fade, sound.seconds)
        self.show_size()

    def problem(self, sound):
        try:
            name = file_name(sound.name)
        except ProjectError as e:
            return str(e)
        if any(file_name(other.name).lower() == name.lower() for other in self.sounds
               if other is not sound and other.name.strip("_- ")):
            return f"Two of them are called {name}"
        return sound.problem()

    def show_size(self):
        sound, problem = self.current, self.problem(self.current)
        self.packed.setEnabled(sound.music)
        first, last = sound.part()
        total = self.used + sum(other.size() for other in self.sounds if not other.music)
        text = f"{(last - first) / RATE:.2f} s of {sound.seconds:.2f}, "
        if sound.music:
            if sound.packed:
                text += f"about {sound.kept() / (1 << 20):.1f} MB in the project, "
            text += (f"{sound.size() / (1 << 20):.1f} MB of the disc, and none of the sound memory. One plays at a time, and with loop "
                     "there is a short silence before it starts again")
        else:
            text += (f"{sound.size() / 1024:.1f} KB. With all the project's sounds, {total / 1024:.0f} KB: the Saturn has room for "
                     f"{ROOM // 1024} at once")
        if total > ROOM and not problem and not sound.music:
            text += ", so one scene can't use them all"
        bad = [other.path.name for other in self.sounds if other is not sound and self.problem(other)]
        if bad:
            text += f"\nTo change first: {', '.join(bad)}"
        if self.failed:
            text += "\nIt can't be read: " + "; ".join(self.failed)
        self.note.setText(problem or text)
        self.note.setStyleSheet("color: #e08030" if problem else "")
        self.play_button.setEnabled(last > first)
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(not problem and not bad)
        self.wave.show_sound(sound)

    def play(self):
        if self.player.playing():
            return self.stop()
        path = Path(self.temporary.name) / f"listen{self.current.suffix}"
        try:
            self.current.write(path)
        except ProjectError as e:
            return self.note.setText(str(e))
        self.player.play(path)
        if self.player.playing():
            self.play_button.setText("Stop")

    def stop(self):
        self.player.stop()

    def write(self, folder):
        """Makes them there; their paths."""
        made = []
        for sound in self.sounds:
            made.append(Path(folder) / f"{file_name(sound.name)}{sound.suffix}")
            sound.write(made[-1])
        return made
