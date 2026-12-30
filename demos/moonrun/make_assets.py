"""Draws the demo's pictures, makes its sounds and lays out its level. Run it from anywhere; the results are committed."""
import array, json, math, random, sys, wave
from pathlib import Path
from PIL import Image, ImageDraw
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from saturnadot_tools.project import scene_text

def sheet(name, frames, w, h):
    image = Image.new("RGBA", (w * len(frames), h))
    for i, f in enumerate(frames):
        cell = Image.new("RGBA", (w, h)); f(ImageDraw.Draw(cell)); image.paste(cell, (i * w, 0))
    image.save(HERE / "assets" / name)

# Player, 16x24: idle, run x4, jump
SUIT, DARK, SKIN, VISOR, BOOT = "#e8b030", "#a86818", "#f8d0a0", "#40c8f0", "#604030"
def player(leg_a, leg_b, arm, lift=0):
    def draw(d):
        y = -lift
        d.rectangle((4, 2 + y, 12, 10 + y), fill=SUIT); d.rectangle((5, 1 + y, 11, 1 + y), fill=SUIT)
        d.rectangle((8, 4 + y, 13, 8 + y), fill=VISOR); d.line((9, 5 + y, 10, 5 + y), fill="#ffffff")
        d.rectangle((5, 11 + y, 11, 17 + y), fill=SUIT); d.rectangle((3, 11 + y, 4, 16 + y), fill=DARK)
        d.rectangle((7 + arm, 12 + y, 9 + arm, 15 + y), fill=DARK)
        for x, up in ((5 + leg_a, max(0, -leg_a)), (9 + leg_b, max(0, -leg_b))):
            d.rectangle((x, 18 + y, x + 2, 21 - up), fill=DARK); d.rectangle((x, 21 - up, x + 3, 23 - up), fill=BOOT)
    return draw
sheet("player.png", [player(0, 0, 0), player(-2, 2, 2), player(0, 0, 0, 1), player(2, -2, -2), player(0, 0, 0, 1),
                     player(-2, 1, 3, 1)], 16, 24)
# Coin, 16x16
sheet("coin.png", [lambda d, w=w: (d.ellipse((8 - w, 2, 7 + w, 13), fill="#f8c820", outline="#a86808"),
                   d.line((8 - w // 2, 5, 8 - w // 2, 10), fill="#fff8b0")) for w in (6, 4, 1, 4)], 16, 16)
# Crab, 16x16
def crab(s):
    def draw(d):
        d.ellipse((2, 5, 13, 13), fill="#d84040", outline="#801818")
        d.rectangle((4, 3, 5, 6), fill="#ffffff"); d.rectangle((10, 3, 11, 6), fill="#ffffff")
        d.point(((5, 4), (10, 4)), fill="#000000")
        for x in (3, 6, 9, 12): d.line((x, 13, x + (s if x < 8 else -s), 15), fill="#801818")
        d.rectangle((0, 6 - s, 2, 8 - s), fill="#d84040"); d.rectangle((13, 6 + s, 15, 8 + s), fill="#d84040")
    return draw
sheet("crab.png", [crab(1), crab(-1)], 16, 16)
# Flag, 16x32
sheet("flag.png", [lambda d, o=o: (d.rectangle((2, 0, 3, 31), fill="#d0d0d8"),
                   d.polygon(((4, 2), (14, 6 + o), (4, 11)), fill="#30d070")) for o in (0, 2)], 16, 32)

# Tiles, 16x16: 0 grass, 1 dirt, 2 brick, 3 plank | 4 star, 5 stars, 6 hill top, 7 hill
random.seed(7)
tiles = Image.new("RGBA", (128, 16))
def tile(i, f):
    cell = Image.new("RGBA", (16, 16)); f(ImageDraw.Draw(cell)); tiles.paste(cell, (i * 16, 0))
def dirt(d):
    d.rectangle((0, 0, 15, 15), fill="#885030")
    for _ in range(9): x, y = random.randrange(15), random.randrange(15); d.rectangle((x, y, x + 1, y), fill=random.choice(("#683818", "#a06840")))
def grass(d):
    dirt(d); d.rectangle((0, 0, 15, 4), fill="#38a840"); d.line((0, 0, 15, 0), fill="#80e060")
    for x in range(0, 16, 3): d.line((x, 5, x, 5 + x % 2 + 1), fill="#38a840")
def brick(d):
    d.rectangle((0, 0, 15, 15), fill="#7080a0")
    for y in (0, 8): d.line((0, y, 15, y), fill="#a8b8d0"); d.line((0, y + 7, 15, y + 7), fill="#404860")
    d.line((7, 0, 7, 7), fill="#404860"); d.line((15, 8, 15, 15), fill="#404860")
def plank(d):
    d.rectangle((0, 0, 15, 7), fill="#c08840"); d.line((0, 0, 15, 0), fill="#f0c070"); d.line((0, 7, 15, 7), fill="#704818")
tile(0, grass); tile(1, dirt); tile(2, brick); tile(3, plank)
tile(4, lambda d: d.point(((4, 5), (12, 11)), fill="#c0c8f0"))
tile(5, lambda d: (d.point(((8, 3), (2, 12)), fill="#8088c0"), d.line((11, 8, 13, 8), fill="#ffffff"), d.line((12, 7, 12, 9), fill="#ffffff")))
tile(6, lambda d: d.polygon(((0, 15), (4, 7), (8, 4), (12, 7), (15, 15)), fill="#303870"))
tile(7, lambda d: d.rectangle((0, 0, 15, 15), fill="#303870"))
tiles.save(HERE / "assets/tiles.png")

# Sounds: mono, 16 bits. Each part is (seconds, hertz at its start, hertz at its end, share of noise).
RATE = 22050
def sound(name, parts, volume=0.5):
    noise, samples, phase = random.Random(1), array.array("h"), 0.0
    for seconds, start, end, noisy in parts:
        count, held = int(seconds * RATE), 0.0
        for i in range(count):
            at = i / count
            phase += (start + (end - start) * at) / RATE
            if i % 4 == 0: held = noise.uniform(-1, 1)
            # The first three odd harmonics: a soft square wave, with nothing near half the rate to fold back.
            tone = sum(math.sin(2 * math.pi * phase * k) / k for k in (1, 3, 5))
            fade = min(1, i / 60, (count - i) / 60) * (1 - 0.8 * at)
            samples.append(int(32767 * volume * fade * (tone * (1 - noisy) + held * noisy)))
    if sys.byteorder == "big": samples.byteswap()
    with wave.open(str(HERE / "assets" / name), "wb") as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(RATE); f.writeframes(samples.tobytes())
sound("jump.wav", [(0.16, 240, 620, 0)])
sound("coin.wav", [(0.07, 988, 988, 0), (0.24, 1319, 1319, 0)])
sound("hurt.wav", [(0.1, 500, 300, 0.4), (0.3, 300, 70, 0.3)], 0.6)
sound("stomp.wav", [(0.12, 260, 70, 0.35)], 0.7)
sound("clear.wav", [(0.12, 523, 523, 0), (0.12, 659, 659, 0), (0.12, 784, 784, 0), (0.6, 1047, 1047, 0)])
def player_of(name, wav): return {"name": name, "type": "AudioPlayer", "props": {"sound": f"assets/{wav}.wav"}}

W, H = 64, 14
ground = [[-1] * W for _ in range(H)]
for x in range(W):
    if x in (15, 16, 34, 35, 36): continue
    ground[12][x], ground[13][x] = 0, 1
for x0, x1, y, t in ((8, 11, 9, 3), (18, 21, 9, 3), (23, 26, 6, 3), (30, 32, 9, 2), (38, 41, 8, 3), (47, 47, 11, 2),
                     (48, 48, 10, 2), (48, 48, 11, 2), (49, 49, 9, 2), (49, 49, 10, 2), (49, 49, 11, 2)):
    for x in range(x0, x1 + 1): ground[y][x] = t
SW = 32
sky = [[random.choice((4, 5)) if y < 9 and random.random() < .16 else -1 for x in range(SW)] for y in range(16)]
heights = [10, 9, 10, 11] * 8
for x in range(SW):
    for y in range(heights[x], 16): sky[y][x] = 6 if y == heights[x] else 7

def coin(i, x, y): return {"name": f"Coin{i}", "instance": "scenes/coin.scene", "props": {"x": x * 16 + 8, "y": y * 16 + 8}}
coins = [(9, 8), (10, 8), (13, 11), (19, 8), (20, 8), (24, 5), (25, 5), (31, 8), (39, 7), (40, 7), (52, 11), (54, 11)]
crabs = [(20, 11), (42, 11), (55, 11)]
animation = lambda first, count, ticks: {"first": first, "count": count, "ticks": ticks, "loop": True}
scenes = {
 "coin": {"root": {"name": "Coin", "type": "Area2D", "script": "scripts/coin.c",
   "props": {"shape_x": -6, "shape_y": -6, "shape_w": 12, "shape_h": 12, "layer": 0}, "children": [
   {"name": "Sprite", "type": "AnimatedSprite2D", "props": {"texture": "assets/coin.png", "animations": {"spin": animation(0, 4, 7)}, "autoplay": "spin"}},
   player_of("Sound", "coin")]},
  "connections": [{"from": ".", "signal": "body_entered", "to": ".", "method": "coin_on_body_entered"}]},
 "crab": {"root": {"name": "Crab", "type": "CharacterBody2D", "script": "scripts/crab.c", "props": {"shape_x": -7, "shape_y": -8, "shape_w": 14, "shape_h": 16, "layer": 2}, "children": [
   {"name": "Sprite", "type": "AnimatedSprite2D", "props": {"texture": "assets/crab.png", "animations": {"walk": animation(0, 2, 10)}, "autoplay": "walk"}},
   {"name": "Hitbox", "type": "Area2D", "props": {"shape_x": -6, "shape_y": -4, "shape_w": 12, "shape_h": 12, "layer": 0}},
   player_of("Stomp", "stomp")]},
  "connections": [{"from": "Hitbox", "signal": "body_entered", "to": ".", "method": "crab_on_body_entered"}]},
 "player": {"root": {"name": "Player", "type": "CharacterBody2D", "script": "scripts/player.c",
   "props": {"shape_x": -5, "shape_y": -12, "shape_w": 10, "shape_h": 24, "z_index": 10}, "children": [
   {"name": "Sprite", "type": "AnimatedSprite2D", "props": {"texture": "assets/player.png", "frame_h": 24, "autoplay": "idle",
     "animations": {"idle": animation(0, 1, 1), "run": animation(1, 4, 5), "jump": animation(5, 1, 1)}}},
   {"name": "Camera", "type": "Camera2D", "props": {"limit_right": W * 16, "smoothing": 3}},
   player_of("JumpSound", "jump"), player_of("HurtSound", "hurt")]}},
 "spark": {"root": {"name": "Spark", "type": "ColorRect", "script": "scripts/spark.c", "props": {"width": 3, "height": 3, "color": [31, 28, 8], "z_index": 20}}},
 "title": {"root": {"name": "Title", "type": "Node2D", "script": "scripts/title.c", "children": [
   {"name": "Name", "type": "Label", "props": {"x": 124, "y": 70, "text": "MOON RUN", "color": [31, 28, 8]}},
   {"name": "Runner", "type": "AnimatedSprite2D", "props": {"x": 160, "y": 112, "texture": "assets/player.png", "frame_h": 24, "animations": {"run": animation(1, 4, 6)}, "autoplay": "run"}},
   {"name": "Press", "type": "Label", "props": {"x": 116, "y": 150, "text": "PRESS START"}},
   {"name": "Blink", "type": "Timer", "props": {"frames": 30, "autostart": True}}]},
  "connections": [{"from": "Blink", "signal": "timeout", "to": ".", "method": "title_on_blink"}]},
 "level": {"root": {"name": "Level", "type": "Node2D", "script": "scripts/level.c", "children": [
   {"name": "Sky", "type": "TileMap", "props": {"tileset": "assets/tiles.png", "cells": sky, "parallax_x": 25,
                                                    "repeat_x": True, "repeat_y": True}},
   {"name": "Ground", "type": "TileMap", "props": {"tileset": "assets/tiles.png", "cells": ground, "solid_tiles": [0, 1, 2, 3]}},
   {"name": "Walls", "type": "Node2D", "children": [
     {"name": "Left", "type": "StaticBody2D", "props": {"shape_x": -16, "shape_y": -256, "shape_h": 512}},
     {"name": "Right", "type": "StaticBody2D", "props": {"x": W * 16, "shape_x": 0, "shape_y": -256, "shape_h": 512}}]},
   {"name": "Coins", "type": "Node2D", "children": [coin(i + 1, *c) for i, c in enumerate(coins)]},
   {"name": "Crabs", "type": "Node2D", "children": [
     {"name": f"Crab{i + 1}", "instance": "scenes/crab.scene", "props": {"x": x * 16 + 8, "y": y * 16 + 8}, **({"exports": {"speed": 0.75}} if i == 2 else {})} for i, (x, y) in enumerate(crabs)]},
   {"name": "Goal", "type": "Area2D", "props": {"x": 60 * 16 + 8, "y": 11 * 16, "shape_y": -16, "shape_h": 32, "layer": 0}, "children": [
     {"name": "Sprite", "type": "AnimatedSprite2D", "props": {"texture": "assets/flag.png", "frame_h": 32, "animations": {"wave": animation(0, 2, 12)}, "autoplay": "wave"}}]},
   {"name": "Player", "instance": "scenes/player.scene", "props": {"x": 40, "y": 180}},
   {"name": "Hud", "type": "CanvasLayer", "children": [
     {"name": "Coins", "type": "Label", "props": {"x": 12, "y": 10, "text": "COINS 0", "color": [31, 31, 0]}},
     {"name": "Message", "type": "Label", "props": {"x": 108, "y": 90, "visible": False, "text": "LEVEL CLEAR!"}}]},
   player_of("ClearSound", "clear")]},
  "connections": [{"from": "Goal", "signal": "body_entered", "to": ".", "method": "level_on_goal"},
                  {"from": "Player", "signal": "died", "to": ".", "method": "level_on_player_died"}]},
}
for name, scene in scenes.items():
    (HERE / "scenes" / f"{name}.scene").write_text(scene_text(scene))
