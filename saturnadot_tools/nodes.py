"""The node types and their properties: one table for the scene compiler and the editor's inspector."""
import math
import random

# kind: int, fixed, bool, str, color ([r, g, b], 0-31 each: the Saturn's), image, wav, enum
def P(kind, default, doc="", **extra):
    return dict(kind=kind, default=default, doc=doc, **extra)


POSITION = {
    "x": P("fixed", 0, "Dots from the parent"),
    "y": P("fixed", 0, "Dots from the parent"),
    "z_index": P("int", 0, "Larger is drawn over", min=-1000, max=1000),
    "visible": P("bool", True, "Hides the children too"),
    "groups": P("str", "", "Tags, with commas between them: enemy, solid. A script asks is_in_group(node, GROUP_ENEMY)"),
}
SPRITE = {
    "texture": P("image", "", "A PNG: frames side by side, up to 15 colours (cheap) or 255"),
    "frame_w": P("int", 16, "One frame's width, a multiple of 8", min=8, max=504),
    "frame_h": P("int", 16, "One frame's height", min=1, max=255),
    "frame": P("int", 0, "The frame shown first", min=0, max=4095),
    "flip_h": P("bool", False, "Turned left to right"),
    "centered": P("bool", True, "The position is its centre, not its top left"),
    "rotation": P("fixed", 0, "Degrees, the way the clock goes, about its position. It turns the picture alone, not what is "
                              "under it nor any box", min=-360, max=360),
    "scale": P("fixed", 1, "1 its own size, 2 twice as large. The picture alone, as the rotation", min=0, max=16, step=0.1),
}
SHAPE = {
    "shape_x": P("int", -8, "The box's left, from the node", min=-512, max=512),
    "shape_y": P("int", -8, "The box's top, from the node", min=-512, max=512),
    "shape_w": P("int", 16, "The box's width", min=1, max=4096),
    "shape_h": P("int", 16, "The box's height", min=1, max=4096),
    "layer": P("int", 1, "Bits: what it is", min=0, max=255),
    "mask": P("int", 1, "Bits: the layers it looks for", min=0, max=255),
}
SCREEN = (320, 224)     # NTSC, as libgame2d has it
AUTOSCROLL = dict(min=-16, max=16, step=0.05)


FILL_MODES = ["right", "left", "down", "up"]      # as saturnadot.h's FillMode

TYPES = {
    "Node": {},
    "Node2D": {},
    "Sprite2D": SPRITE,
    "AnimatedSprite2D": {
        **SPRITE,
        "animations": P("animations", {}, 'name: {first, count, ticks, loop}, or a list of frames in place of first and count'),
        "autoplay": P("str", "", "The animation it starts with"),
    },
    "TileMap": {
        "tileset": P("image", "", "A PNG cut into tiles, numbered from 0, left to right"),
        "tile_size": P("enum", 16, "A tile's side", values=[8, 16]),
        "solid_tiles": P("tiles", [], "The tiles that stop a CharacterBody2D"),
        "cells": P("cells", [], "Rows of tile numbers, -1 for none"),
        "repeat_x": P("bool", False, "The map again and again, to the left and right: for backgrounds"),
        "repeat_y": P("bool", False, "The map again and again, up and down"),
        "parallax_x": P("int", 100, "% of the camera's movement", min=0, max=200),
        "parallax_y": P("int", 100, "% of the camera's movement", min=0, max=200),
        "front": P("bool", False, "Over the sprites (up to two maps)"),
    },
    "Camera2D": {
        "limit_left": P("int", 0, "The view goes no further left", min=-32768, max=32767),
        "limit_top": P("int", 0, "The view goes no higher", min=-32768, max=32767),
        "limit_right": P("int", 320, "The view goes no further right", min=-32768, max=32767),
        "limit_bottom": P("int", 224, "The view goes no lower", min=-32768, max=32767),
        "limit_to_map": P("bool", False, "Stops at the last tiles of the scene's TileMaps, not those of a background (a parallax other "
                          "than 100, or a Parallax2D). The pink box shows it. It stops the view alone, not the player"),
        "smoothing": P("int", 0, "0 none; n moves 1/2^n of the way each frame", min=0, max=6),
    },
    "CanvasLayer": {
        "layer": P("int", 1, "Drawn over the layers with a smaller one, whatever the z_index. The scene is at 0; -1 is behind it",
                   min=-128, max=127),
    },
    "Parallax2D": {
        "texture": P("image", "", "A PNG drawn as a background, behind what is under it. It takes one of the scene's 4 maps",
                     optional=True),
        "repeat_x": P("bool", True, "The picture again and again, to the left and right"),
        "repeat_y": P("bool", False, "The picture again and again, up and down"),
        "scroll_x": P("int", 100, "% of the camera's movement, for all that is under it", min=0, max=200),
        "scroll_y": P("int", 100, "% of the camera's movement, for all that is under it", min=0, max=200),
        "autoscroll_x": P("fixed", 0, "Moves by itself: dots a frame, to the right, or to the left if negative", **AUTOSCROLL),
        "autoscroll_y": P("fixed", 0, "Moves by itself: dots a frame, down, or up if negative", **AUTOSCROLL),
        "bands": P("bands", {}, "Strips of the texture that follow the camera at their own speed, or by themselves: "
                               "{direction, list}"),
    },
    "Label": {
        "text": P("str", "Label", "Up to 39 characters"),
        "color": P("color", [31, 31, 31]),
    },
    "ProgressBar": {
        "min_value": P("int", 0, "The value of an empty bar", min=-32768, max=32767),
        "max_value": P("int", 100, "The value of a full one", min=-32768, max=32767),
        "value": P("int", 0, "What it starts with. A script changes it with progress_set_value(bar, value)", min=-32768, max=32767),
        "width": P("int", 64, "In dots, with the border", min=1, max=320),
        "height": P("int", 8, "In dots, with the border", min=1, max=224),
        "fill_mode": P("enum", "right", "The way it fills up", values=FILL_MODES),
        "color": P("color", [8, 28, 8], "What is full"),
        "background": P("color", [4, 4, 6], "What is empty"),
        "border": P("int", 1, "How thick, in dots; 0 for none", min=0, max=16),
        "border_color": P("color", [31, 31, 31]),
    },
    "ColorRect": {
        "width": P("int", 32, "", min=0, max=1024),
        "height": P("int", 32, "", min=0, max=1024),
        "color": P("color", [31, 31, 31]),
    },
    "CPUParticles2D": {
        "amount": P("int", 32, "How many at once. Each costs the console a line or a square to draw, about 0.1% of a frame", min=1, max=256),
        "lifetime": P("int", 60, "Frames that each one lasts: 60 a second", min=1, max=600),
        "emitting": P("bool", True, "It starts by itself. A script stops it with node->particles.emitting = false"),
        "one_shot": P("bool", False, "Each goes out once. A script has them go again with particles_restart(node)"),
        "explosive": P("bool", False, "All at once, not one after another"),
        "preprocess": P("bool", False, "It begins as if it had been going for long: rain that is already falling"),
        "emission_w": P("int", 0, "They begin anywhere in a box about the node: its width", min=0, max=1024),
        "emission_h": P("int", 0, "The box's height", min=0, max=1024),
        "direction": P("fixed", -90, "Where they go, in degrees, the way the clock goes: 0 the right, 90 down, -90 up", min=-360, max=360),
        "spread": P("fixed", 45, "How many degrees they can be off it, to each side", min=0, max=180),
        "speed_min": P("fixed", 1, "Dots a frame, of the slowest", min=0, max=32, step=0.1),
        "speed_max": P("fixed", 2, "Dots a frame, of the fastest", min=0, max=32, step=0.1),
        "gravity_x": P("fixed", 0, "What the speed gains each frame to the right: a wind", min=-2, max=2, step=0.01),
        "gravity_y": P("fixed", 0.05, "What the speed gains each frame down", min=-2, max=2, step=0.01),
        "shape": P("enum", "square", "A line goes along its way, as a drop of rain", values=["square", "line"]),
        "size": P("int", 2, "The square's side, or the line's length, in dots", min=1, max=64),
        "color": P("color", [31, 31, 31]),
    },
    "CharacterBody2D": SHAPE,
    "StaticBody2D": SHAPE,
    "Area2D": SHAPE,
    "Timer": {
        "frames": P("int", 60, "60 a second on NTSC, 50 on PAL", min=1, max=65535),
        "one_shot": P("bool", False),
        "autostart": P("bool", False),
    },
    "AudioPlayer": {
        "sound": P("wav", "", "A mono WAV is a sound. An OGG, or a stereo one of 44100 Hz, is music: a track of the disc, and one plays at a time"),
        "volume": P("int", 255, "Music has 8 steps: 128 and up is full, and each half is a step less", min=0, max=255),
        "loop": P("bool", False),
        "autoplay": P("bool", False),
    },
}

C_TYPES = {
    "Node": "NODE", "Node2D": "NODE_2D", "Sprite2D": "SPRITE_2D", "AnimatedSprite2D": "ANIMATED_SPRITE_2D",
    "TileMap": "TILE_MAP", "Camera2D": "CAMERA_2D", "CanvasLayer": "CANVAS_LAYER", "Label": "LABEL",
    "ColorRect": "COLOR_RECT", "CharacterBody2D": "CHARACTER_BODY_2D", "StaticBody2D": "STATIC_BODY_2D",
    "Area2D": "AREA_2D", "Timer": "TIMER", "AudioPlayer": "AUDIO_PLAYER",
    "Parallax2D": "PARALLAX_2D", "ProgressBar": "PROGRESS_BAR",
    "CPUParticles2D": "CPU_PARTICLES_2D",
}

SIGNALS = ["body_entered", "body_exited", "area_entered", "area_exited", "timeout", "animation_finished"]
SIGNAL_USER = 16
SPRITE_LONGEST = 680    # as saturnadot.c's: the diagonal of the largest sprite the VDP1 can draw anywhere
BAND_WAYS = ["horizontal", "vertical"]
BUTTONS = ["UP", "DOWN", "LEFT", "RIGHT", "A", "B", "C", "X", "Y", "Z", "L", "R", "START"]


def used_cells(cells):
    """The columns and rows up to a map's last tiles."""
    return (max((x + 1 for row in cells for x, tile in enumerate(row) if tile >= 0), default=0),
            max((y + 1 for y, row in enumerate(cells) if any(tile >= 0 for tile in row)), default=0))


def map_size(cells, size, repeat_x, repeat_y):
    """The columns and rows that a map takes in the game: one that doesn't repeat has a screen of nothing at its end."""
    columns, rows = used_cells(cells)
    return (len(cells[0]) if repeat_x else max(len(cells[0]), columns + SCREEN[0] // size),
            len(cells) if repeat_y else max(len(cells), rows + SCREEN[1] // size))


def animation_frames(animation):
    """The frames of an animation, in the order they play."""
    if "frames" in animation:
        return list(animation["frames"])
    return list(range(animation["first"], animation["first"] + animation["count"]))


def animation(frames, ticks, loop):
    """The other way: first and count if they are in a row, or their list."""
    if frames and frames == list(range(frames[0], frames[0] + len(frames))):
        return {"first": frames[0], "count": len(frames), "ticks": ticks, "loop": loop}
    return {"frames": list(frames), "ticks": ticks, "loop": loop}


def bands(node):
    """A Parallax2D's bands: [start, speed, autoscroll] each, the start in dots of its picture. None if it moves as one."""
    return [[*band, 0][:3] for band in value(node, "bands").get("list", [])]


def bands_value(way, rows):
    """The other way; an autoscroll of 0 isn't written."""
    return {"direction": way, "list": [row if row[2] else row[:2] for row in rows]} if rows else {}


def band_speed(way):
    """The properties that the bands' own speeds and autoscrolls take the place of."""
    return ("scroll_x", "autoscroll_x") if way == "horizontal" else ("scroll_y", "autoscroll_y")


def band_room(node, i, extent):
    """The first and last dot where a band can start, in a picture of that many: each keeps a dot at least."""
    rows = bands(node)
    if i == 0:
        return 0, 0
    end = rows[i + 1][0] if i + 1 < len(rows) else extent
    return rows[i - 1][0] + 1, end - 1


NO_REPEAT = 512     # dots left empty beside a picture that doesn't repeat: more than the screen, so it isn't seen twice


PAGE = 512          # a VDP2 page's side, which a map with line scroll has to fill


def bands_apart(node, width, height):
    """Why each band of a picture of that size takes a map of its own; None if they all go in one, by line scroll."""
    if value(node, "bands")["direction"] != "horizontal":
        return "only horizontal bands can share one"
    if not value(node, "repeat_x"):
        return "without repeat_x they can't share one"
    if PAGE % width or width < 8:
        return f"to share one, the texture's width has to be 512, 256, 128 or 64 dots, and it is {width}"
    if value(node, "repeat_y"):
        if PAGE % height or height < 8:
            return f"to share one with repeat_y, the texture's height has to be 512, 256, 128 or 64 dots, and it is {height}"
    elif height > PAGE - 224:       # the page goes again under the screen
        return f"to share one, the texture's height has to be {PAGE - 224} dots at most, and it is {height}"
    return None


def picture_maps(node, width, height, line_scroll=True):
    """A Parallax2D's picture, of that size, as the TileMaps to go under it: one, or one for each band.

    Its tileset is filled up to whole tiles. line_scroll: whether the map can have it, to hold all the bands.
    """
    size = 16 if width % 16 == 0 and height % 16 == 0 else 8
    columns, rows = -(-width // size), -(-height // size)
    right = 0 if value(node, "repeat_x") else NO_REPEAT // size
    below = 0 if value(node, "repeat_y") else NO_REPEAT // size
    cells = [[row * columns + column for column in range(columns)] + [-1] * right for row in range(rows)]
    cells += [[-1] * (columns + right) for _ in range(below)]
    strips = bands(node)
    one = strips and line_scroll and not bands_apart(node, width, height)
    if one and below:
        cells = cells[:PAGE // size]
    whole = {"name": "(texture)", "type": "TileMap", "whole": True,
             "props": {"tileset": value(node, "texture"), "tile_size": size, "cells": cells,
                       "repeat_x": value(node, "repeat_x"), "repeat_y": value(node, "repeat_y")}}
    if not strips:
        return [whole]
    if one:
        return [{**whole, "bands": strips}]
    way = value(node, "bands")["direction"]
    across = way == "horizontal"
    ends = [start for start, _, _ in strips[1:]] + [(len(cells) if across else len(cells[0])) * size]
    return [{**whole, "name": f"(band {i + 1})", "band": [way, start, end], "own": (across, not across),
             "autoscroll": (gone, 0) if across else (0, gone),
             "props": {**whole["props"], "parallax_x" if across else "parallax_y": speed}}
            for i, ((start, speed, gone), end) in enumerate(zip(strips, ends))]


def bar_parts(node):
    """[(x, y, width, height, colour)] that a ProgressBar draws, from its corner: as _bar_draw() in saturnadot.c."""
    get = lambda name: value(node, name)
    border, width, height, way = get("border"), get("width"), get("height"), get("fill_mode")
    parts = [(0, 0, width, height, get("border_color"))] if border else []
    width, height = width - 2 * border, height - 2 * border
    if width <= 0 or height <= 0:
        return parts
    parts.append((border, border, width, height, get("background")))
    low, high = get("min_value"), get("max_value")
    part = min(max(get("value"), low), high) - low
    if part <= 0:
        return parts
    across = way in ("right", "left")
    full = max(1, (width if across else height) * part // (high - low))
    parts.append((border + (width - full if way == "left" else 0), border + (height - full if way == "up" else 0),
                  full if across else width, height if across else full, get("color")))
    return parts


def particle_marks(node):
    """[(x0, y0, x1, y1)] of its particles at some moment, from the node, for the editor: a line, or a square's two corners."""
    get = lambda name: float(value(node, name))
    chance, amount, life, size, marks = random.Random(1), int(get("amount")), int(get("lifetime")), int(get("size")), []
    for i in range(amount):
        way = math.radians(get("direction") + chance.uniform(-1, 1) * get("spread"))
        speed, age = chance.uniform(get("speed_min"), get("speed_max")), i * life // amount
        moves = []
        for v, gravity, side in ((math.cos(way) * speed, get("gravity_x"), get("emission_w")),
                                 (math.sin(way) * speed, get("gravity_y"), get("emission_h"))):
            moves.append((chance.uniform(-.5, .5) * side + v * age + gravity * age * (age + 1) / 2, v + gravity * age))
        (x, vx), (y, vy) = moves
        if value(node, "shape") == "line":
            most = max(abs(vx), abs(vy)) or 1
            marks.append((x - vx * (size - 1) / most, y - vy * (size - 1) / most, x, y))
        else:
            marks.append((x - size // 2, y - size // 2, x - size // 2 + size, y - size // 2 + size))
    return marks


def properties(type_name):
    """Every property of a type, the shared ones first."""
    return {**POSITION, **TYPES[type_name]}


def groups(node):
    """The names of a node's groups, small or capital letters being the same."""
    return [name.strip().lower() for name in value(node, "groups").split(",") if name.strip()]


def value(node, name):
    """A node's property, or its default."""
    return node.get("props", {}).get(name, properties(node["type"])[name]["default"])
