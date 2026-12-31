"""Draws a frame of a PC run from its trace. An approximation for looking at the game: the emulator and the console
are the judges of the picture, and the text's font here isn't theirs."""
import json
import re
import shlex
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 320, 224


def color(word):
    v = int(word, 16)
    return tuple((v >> s & 31) * 255 // 31 for s in (0, 5, 10))


def frame_image(project, lines, frame):
    """The picture of the frame that ends at "endFrame <frame>"."""
    generated = project.folder / "build/work-files/host/gen"
    assets = json.loads((generated / "assets.json").read_text())
    background = tuple(v * 255 // 31 for v in project.settings.get("background", [0, 0, 0]))
    sprites, maps, front, lines_of, pending, calls = {}, {}, set(), {}, None, []
    for line in lines:
        word = line.split(" ", 1)[0]
        if word == "saturnadot":
            pending = int(line.split()[2])
        elif word == "loadSprite":
            sprites[re.match(r"loadSprite (\d+)", line)[1]] = assets["textures"][pending]
        elif word == "loadTileMap":
            maps[re.match(r"loadTileMap (\d+)", line)[1]] = assets["maps"][pending]
        elif word == "unloadTileMaps":
            maps, front, lines_of = {}, set(), {}
        elif word == "setTileMapFront":
            _, index, on = line.split()
            (front.add if on == "1" else front.discard)(index)
        elif word == "setTileMapLineScroll":
            _, index, *offsets = line.split()
            lines_of[index] = [] if offsets == ["off"] else list(map(int, offsets))
        elif word == "endFrame":
            if int(line.split()[1]) == frame:
                break
            calls = []
        elif word.startswith("draw"):
            calls.append(line)
    else:
        raise ValueError(f"the trace has no frame {frame}")

    image = Image.new("RGB", (WIDTH, HEIGHT), background)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(10)
    opened = {}

    def picture(path):
        if path not in opened:
            opened[path] = Image.open(path).convert("RGBA")
        return opened[path]

    def tile_map(call):
        _, index, x, y = call.split()
        source = picture(generated / maps[index])
        shown = Image.new("RGBA", (max(WIDTH, source.width), HEIGHT))
        for left in range(int(x) % source.width - source.width, shown.width, source.width):
            for top in range(int(y) % source.height - source.height, HEIGHT, source.height):
                shown.paste(source, (left, top), source)
        if lines_of.get(index):
            whole = shown.copy()
            for row, offset in enumerate(lines_of[index]):
                strip = whole.crop((0, row, whole.width, row + 1))
                offset %= source.width
                shown.paste(strip, (offset, row))
                shown.paste(strip, (offset - source.width, row))
        image.paste(shown, (0, 0), shown)

    map_calls = sorted((c for c in calls if c.startswith("drawTileMap")), key=lambda c: int(c.split()[1]))
    for call in map_calls:
        if call.split()[1] not in front:
            tile_map(call)
    for call in calls:
        words = shlex.split(call)
        if words[0] in ("drawSpriteFrame", "drawSpriteScaled", "drawSpriteRotated"):
            texture = sprites[words[1]]
            number, x, y, *shape, flip = map(int, words[2:])
            source = picture(project.folder / texture["path"])
            w, h = texture["w"], texture["h"]
            columns = source.width // w
            left, top = number % columns * w, number // columns * h
            cell = source.crop((left, top, left + w, top + h))
            if flip & 1:
                cell = cell.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            if words[0] == "drawSpriteScaled":
                if 0 in shape:
                    continue
                cell = cell.resize(shape, Image.Resampling.NEAREST)
            elif words[0] == "drawSpriteRotated":
                # x, y is where the dot (w - 1) // 2, (h - 1) // 2 goes: for each dot of the screen, the cell's that it shows
                turn, scale = shape[0] * 2 * pi / 65536, shape[1] / 256
                c, s = cos(turn) / scale, sin(turn) / scale
                x, y = x + .5, y + .5
                cell = cell.transform(image.size, Image.Transform.AFFINE, (
                    c, s, (w - 1) // 2 + .5 - c * x - s * y, -s, c, (h - 1) // 2 + .5 + s * x - c * y))
                x, y = 0, 0
            image.paste(cell, (x, y), cell)
        elif words[0] == "drawRectangle":
            x, y, w, h = map(int, words[1:5])
            if w and h:
                draw.rectangle((x, y, x + w - 1, y + h - 1), fill=color(words[5]))
        elif words[0] == "drawText":
            for i, c in enumerate(words[1]):
                draw.text((int(words[2]) + 8 * i, int(words[3]) - 2), c, font=font, fill=color(words[4]))
    for call in map_calls:
        if call.split()[1] in front:
            tile_map(call)
    return image
