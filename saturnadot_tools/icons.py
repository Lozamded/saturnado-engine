"""The editor's icons, drawn here: SVG in a square of 16, with lines unless a part says otherwise. INK is the text's colour, so
that the buttons' go with a light or a dark desktop; the nodes' colours are the same in both."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

BLUE, GREEN, PINK, ORANGE, PURPLE = "#4a90e8", "#2fb088", "#e860a8", "#d98a20", "#9a70e0"
CORNERS = '<path d="M2 5V2h3M11 2h3v3M14 11v3h-3M5 14H2v-3"/>'
FACE = ('<rect x="2" y="2" width="12" height="12" rx="3"/><path d="M5 10q3 2.5 6 0"/>'
        '<path d="M5.7 5.5v1.5M10.3 5.5v1.5"/>')

# name: its colour and what it draws; {c} is the colour
NODES = {
    "Node": ("INK", '<circle cx="8" cy="8" r="5"/>'),
    "Node2D": (BLUE, '<circle cx="8" cy="8" r="5"/>'),
    "Sprite2D": (BLUE, FACE),
    "AnimatedSprite2D": (BLUE, '<rect x="1.5" y="4.5" width="10" height="10" rx="2.5"/><path d="M5 1.5h7a2.5 2.5 0 0 1 2.5 2.5v7"/>'
                               '<path d="M5 7.5l4 2-4 2z" fill="{c}"/>'),
    "TileMap": (BLUE, '<path d="M2 2h12v12H2zM6 2v12M10 2v12M2 6h12M2 10h12"/><path d="M2 10h4v4H2zM6 6h4v4H6z" fill="{c}"/>'),
    "Camera2D": (PURPLE, '<rect x="1.5" y="4" width="9" height="8" rx="1.5"/><path d="M10.5 7l4-2.5v7l-4-2.5"/>'),
    "CanvasLayer": (PURPLE, '<path d="M8 2l6 3-6 3-6-3z"/><path d="M2 8l6 3 6-3M2 11l6 3 6-3"/>'),
    "Parallax2D": (BLUE, '<path d="M1.5 13l4-7 3 5 2-3 4 5z"/><circle cx="11.5" cy="4" r="1.5"/>'),
    "Label": (GREEN, '<path d="M3 13L8 3l5 10M4.8 9.5h6.4"/>'),
    "ProgressBar": (GREEN, '<rect x="1.5" y="5" width="13" height="6" rx="1.5"/><path d="M3.5 7h4v2h-4z" fill="{c}"/>'),
    "CPUParticles2D": (BLUE, '<path d="M4 2l-1.5 4M9 1.5L7.5 5.500M13.500 3L12 7M6 7.500L4.500 11.500M11 8.500L9.500 12.500M3.500 12.500L3 14M14 10.500L13 13.500"/>'),
    "ColorRect": (GREEN, '<rect x="2" y="3.5" width="12" height="9" rx="1" fill="{c}"/>'),
    "CharacterBody2D": ("#50a0ff", CORNERS + '<circle cx="8" cy="5.5" r="1.5"/><path d="M8 7v2.5M5.5 8h5M8 9.5l-2 2.5M8 9.5l2 2.5"/>'),
    "StaticBody2D": ("#2fb088", '<rect x="2" y="2" width="12" height="12"/><path d="M2 8l6-6M2 14L14 2M8 14l6-6"/>'),
    "Area2D": ("#e860a8", CORNERS + '<rect x="5.5" y="5.5" width="5" height="5" fill="{c}" fill-opacity=".4"/>'),
    "Timer": ("INK", '<circle cx="8" cy="9" r="5.2"/><path d="M8 9V6M6.5 1.8h3"/>'),
    "AudioPlayer": (ORANGE, '<path d="M2 6h2.5L8 3v10L4.5 10H2z" fill="{c}"/><path d="M10.5 6q1.5 2 0 4M12.7 4q3 4 0 8"/>'),
}
OTHERS = {
    "run": ("#30a050", '<path d="M4 2.5l9 5.5-9 5.5z" fill="{c}"/>'),
    "stop": ("#d04848", '<rect x="3.5" y="3.5" width="9" height="9" rx="1" fill="{c}"/>'),
    "build": ("INK", '<circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="1.7"/><path d="M8 4.3A3.7 3.7 0 0 1 11.7 8"/>'),     # a disc
    "folder": ("INK", '<path d="M1.5 13V3.5h4.5l1.5 2h7V13z"/>'),
    "scene": ("INK", '<path d="M2 6.5h12V14H2zM2 6.5l-.5-2.6 12-2.2.5 2.4zM5 6l1.6-3M9 5.2l1.6-2.9"/>'),     # a clapperboard
    "script": ("INK", '<path d="M3.5 1.5h6l3 3v10h-9zM5.7 7h4.6M5.7 9.5h4.6M5.7 12h2.6"/>'),
    "new": ("INK", '<path d="M8 3v10M3 8h10"/>'),
    "save": ("INK", '<path d="M2 2h9.5L14 4.5V14H2z"/><path d="M5 2v4h5V2M4.5 14V9.5h7V14"/>'),
    "undo": ("INK", '<path d="M5.5 2.5L2.5 5.5l3 3M2.5 5.5H10a3.7 3.7 0 0 1 0 7.5H6"/>'),
    "redo": ("INK", '<path d="M10.5 2.5l3 3-3 3M13.5 5.5H6a3.7 3.7 0 0 0 0 7.5h4"/>'),
    "copy": ("INK", '<rect x="5.5" y="5.5" width="8.5" height="8.5" rx="1"/><path d="M10.5 3V2H2v8.5h1"/>'),
    "paste": ("INK", '<path d="M5 3H2.5v11h11V3H11"/><rect x="5" y="1.5" width="6" height="3"/><path d="M5.5 8h5M5.5 11h5"/>'),
    "duplicate": ("INK", '<rect x="5.5" y="5.5" width="8.5" height="8.5" rx="1"/><path d="M10.5 3V2H2v8.5h1M9.7 7.7v4M7.7 9.7h4"/>'),
    "rename": ("INK", '<path d="M2.5 13.5l.7-3.2 7.8-7.8 2.5 2.5-7.8 7.8zM9.5 4l2.5 2.5"/>'),
    "delete": ("INK", '<path d="M2.5 4h11M6 4V2h4v2M4 4l.7 10h6.6L12 4M6.8 6.5v5M9.2 6.5v5"/>'),
    "up": ("INK", '<path d="M8 13V3.5M4 7.3L8 3.3l4 4"/>'),
    "down": ("INK", '<path d="M8 3v9.5M4 8.7l4 4 4-4"/>'),
    "settings": ("INK", '<circle cx="8" cy="8" r="2"/><circle cx="8" cy="8" r="4.7"/>'
                        '<path d="M8 1.5v1.8M8 12.7v1.8M1.5 8h1.8M12.7 8h1.8M3.4 3.4l1.3 1.3M11.3 11.3l1.3 1.3M3.4 12.6l1.3-1.3M11.3 4.7l1.3-1.3"/>'),
    "paint": ("INK", '<path d="M13.8 2.2L7.5 8.5"/><path d="M7.5 8.5a2.5 2.5 0 0 0-3.7 1.2c-.4 1.3-.8 2.6-2 3.3 2 1 5 .9 6-.7a2.7 2.7 0 0 0-.3-3.8z" fill="{c}"/>'),
    "rect": ("INK", '<rect x="2" y="3" width="12" height="10" stroke-dasharray="2.4 1.8"/>'),
    "fill": ("INK", '<path d="M7.2 2.3l5.6 5.6-5 5a1.4 1.4 0 0 1-2 0L2.2 9.3a1.4 1.4 0 0 1 0-2z"/><path d="M2.3 8.3h10z" />'
                    '<path d="M13.6 10.2q1.6 2.4 0 3.4-1.6-1 0-3.4z" fill="{c}"/>'),
    "pick": ("INK", '<path d="M9 4.2l2.8 2.8M10.3 5.7l-7 7-1.3.9.8-1.4 7-7z"/><path d="M10 3.5l2-1.7a1.5 1.5 0 0 1 2.2 2.2l-1.7 2z" fill="{c}"/>'),
}
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><g fill="none" stroke="{c}" stroke-width="1.3" '
       'stroke-linecap="round" stroke-linejoin="round">')


@lru_cache(maxsize=None)
def _made(name, ink, chosen):
    color, parts = {**NODES, **OTHERS}[name]
    made = QIcon()
    for mode, color in ((QIcon.Normal, ink if color == "INK" else color), (QIcon.Selected, chosen)):
        renderer = QSvgRenderer(QByteArray((SVG + parts + "</g></svg>").replace("{c}", color).encode()))
        for side in (16, 24, 32, 48, 64):       # the last ones for screens with small dots
            picture = QPixmap(side, side)
            picture.fill(Qt.transparent)
            painter = QPainter(picture)
            renderer.render(painter)
            painter.end()
            made.addPixmap(picture, mode)
    return made


def icon(name):
    """By a node type's name, or one of OTHERS."""
    colors = QApplication.palette()
    return _made(name, colors.color(QPalette.WindowText).name(), colors.color(QPalette.HighlightedText).name())
