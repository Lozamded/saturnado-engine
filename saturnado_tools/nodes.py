"""The node types and their properties: one table for the scene compiler and the editor's inspector."""

# kind: int, fixed, bool, str, color ([r, g, b], 0-31 each: the Saturn's), image, wav, enum
def P(kind, default, doc="", **extra):
    return dict(kind=kind, default=default, doc=doc, **extra)


POSITION = {
    "x": P("fixed", 0, "Dots from the parent"),
    "y": P("fixed", 0, "Dots from the parent"),
    "z_index": P("int", 0, "Larger is drawn over", min=-1000, max=1000),
    "visible": P("bool", True, "Hides the children too"),
}
SPRITE = {
    "texture": P("image", "", "A PNG: frames side by side, up to 15 colours (cheap) or 255"),
    "frame_w": P("int", 16, "One frame's width, a multiple of 8", min=8, max=504),
    "frame_h": P("int", 16, "One frame's height", min=1, max=255),
    "frame": P("int", 0, "The frame shown first", min=0, max=4095),
    "flip_h": P("bool", False, "Turned left to right"),
    "centered": P("bool", True, "The position is its centre, not its top left"),
}
SHAPE = {
    "shape_x": P("int", -8, "The box's left, from the node", min=-512, max=512),
    "shape_y": P("int", -8, "The box's top, from the node", min=-512, max=512),
    "shape_w": P("int", 16, "The box's width", min=1, max=4096),
    "shape_h": P("int", 16, "The box's height", min=1, max=4096),
    "layer": P("int", 1, "Bits: what it is", min=0, max=255),
    "mask": P("int", 1, "Bits: the layers it looks for", min=0, max=255),
}

TYPES = {
    "Node": {},
    "Node2D": {},
    "Sprite2D": SPRITE,
    "AnimatedSprite2D": {
        **SPRITE,
        "animations": P("animations", {}, 'name: {first, count, ticks, loop}'),
        "autoplay": P("str", "", "The animation it starts with"),
    },
    "TileMap": {
        "tileset": P("image", "", "A PNG cut into tiles, numbered from 0, left to right"),
        "tile_size": P("enum", 16, "A tile's side", values=[8, 16]),
        "solid_tiles": P("tiles", [], "The tiles that stop a CharacterBody2D"),
        "cells": P("cells", [], "Rows of tile numbers, -1 for none"),
        "parallax_x": P("int", 100, "% of the camera's movement", min=0, max=200),
        "parallax_y": P("int", 100, "% of the camera's movement", min=0, max=200),
        "front": P("bool", False, "Over the sprites (up to two maps)"),
    },
    "Camera2D": {
        "limit_left": P("int", 0, "", min=-32768, max=32767),
        "limit_top": P("int", 0, "", min=-32768, max=32767),
        "limit_right": P("int", 320, "", min=-32768, max=32767),
        "limit_bottom": P("int", 224, "", min=-32768, max=32767),
        "smoothing": P("int", 0, "0 none; n moves 1/2^n of the way each frame", min=0, max=6),
    },
    "CanvasLayer": {},
    "Label": {
        "text": P("str", "Label", "Up to 39 characters"),
        "color": P("color", [31, 31, 31]),
    },
    "ColorRect": {
        "width": P("int", 32, "", min=0, max=1024),
        "height": P("int", 32, "", min=0, max=1024),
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
        "sound": P("wav", "", "A mono WAV, 8 or 16 bits"),
        "volume": P("int", 255, "", min=0, max=255),
        "loop": P("bool", False),
        "autoplay": P("bool", False),
    },
}

C_TYPES = {
    "Node": "NODE", "Node2D": "NODE_2D", "Sprite2D": "SPRITE_2D", "AnimatedSprite2D": "ANIMATED_SPRITE_2D",
    "TileMap": "TILE_MAP", "Camera2D": "CAMERA_2D", "CanvasLayer": "CANVAS_LAYER", "Label": "LABEL",
    "ColorRect": "COLOR_RECT", "CharacterBody2D": "CHARACTER_BODY_2D", "StaticBody2D": "STATIC_BODY_2D",
    "Area2D": "AREA_2D", "Timer": "TIMER", "AudioPlayer": "AUDIO_PLAYER",
}

SIGNALS = ["body_entered", "body_exited", "area_entered", "area_exited", "timeout", "animation_finished"]
SIGNAL_USER = 16
BUTTONS = ["UP", "DOWN", "LEFT", "RIGHT", "A", "B", "C", "X", "Y", "Z", "L", "R", "START"]


def properties(type_name):
    """Every property of a type, the shared ones first."""
    return {**POSITION, **TYPES[type_name]}


def value(node, name):
    """A node's property, or its default."""
    return node.get("props", {}).get(name, properties(node["type"])[name]["default"])
