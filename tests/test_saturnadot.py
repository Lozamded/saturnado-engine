"""python3 -m unittest discover -s tests   (from this folder; about ten seconds)"""
import json
import math
import re
import shutil
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image

from saturnadot_tools import audio, build, nodes, preview  # noqa: E402
from saturnadot_tools.compiler import Compiler  # noqa: E402
from saturnadot_tools.project import Project, ProjectError, new_project, scene_text  # noqa: E402


def quiet(_):
    pass


def clear_y(folder):
    """Where LEVEL CLEAR stops: the HUD's script says it."""
    return int(re.search(r"clear_y, (\d+)", (folder / "game/scripts/hud.c").read_text())[1])


def title_wait():
    """The frames that Turtlo's title waits after START, for its sound: its script says it."""
    return int(re.search(r"wait_frames, (\d+)", (ROOT / "demos/turtlo/scripts/press_start.c").read_text())[1])


def run_right(jumps):
    """Start at the title, then right all along, with a 24-frame jump at each of these frames."""
    lines = ["5 1 START", "8 1 -", "20 1 RIGHT"]
    for frame in jumps:
        lines += [f"{frame} 1 RIGHT+A", f"{frame + 24} 1 RIGHT"]
    return "\n".join(lines) + "\n"


class Demo(unittest.TestCase):
    """The demo played on the PC, with the address and undefined behaviour sanitizers on."""

    @classmethod
    def setUpClass(cls):
        cls.project = Project(ROOT / "demos/moonrun")
        cls.program = build.build(cls.project, "host", quiet)

    def play(self, frames, inputs=""):
        return build.simulate(self.program, frames, inputs)

    def test_level_can_be_finished_and_returns_to_the_title(self):
        lines = self.play(700, run_right([109, 279, 331, 375]))
        clear = next(i for i, line in enumerate(lines) if "LEVEL CLEAR" in line)
        self.assertTrue(any("MOON RUN" in line for line in lines[clear:]))
        self.assertTrue(any(line.startswith("unloadTileMaps") for line in lines[clear:]))

    def test_turtlo_plays_and_attacks_every_way(self):
        project = Project(ROOT / "demos/turtlo")
        program = build.build(project, "host", quiet)
        # The title: its text blinks, and only START leaves it.
        frames = "\n".join(build.simulate(program, 130, "10 1 A\n12 1 X\n")).split("endFrame")[:130]
        shown = ["Press Start" in frame for frame in frames]
        self.assertEqual((sum(a != b for a, b in zip(shown, shown[1:])), shown[-1]), (4, True))
        title = 3 + title_wait()        # frames, and then the level
        lines = build.simulate(program, 260 + title, "\n".join(("2 1 START", *(f"{frame + title} 1 {keys}" for frame, keys in (
            (0, "X"), (5, "B"), (8, "X"), (40, "UP+B"), (43, "X"), (80, "A"), (95, "B"), (98, "X"), (140, "A"),
            (160, "DOWN+B"), (163, "X"), (210, "DOWN"))), "")))
        self.assertFalse(any("Press Start" in line for line in lines[-200:]))
        played = {int(m[1]) for line in lines if (m := re.match(r"drawSpriteFrame \d+ (\d+)", line))}
        # the thrust, upwards, the spin, downwards and into his shell
        self.assertLessEqual({8, 23, 24, 25, 26, 12, 13, 14, 15, 27, 28, 22}, played)
        # Downwards, the mace sounds as it goes into the floor: once, and as nothing else in this run, which hits no enemy.
        frames = "\n".join(lines).split("endFrame")
        landed = next(i for i, text in enumerate(frames) if re.search(r"drawSpriteFrame \d+ 28 ", text))
        sounds = [(i, m) for i, text in enumerate(frames) for m in re.findall(r"playSound (\d+)", text)]
        hits = [i for i, sound in sounds if sound == next((s for j, s in sounds if abs(j - landed) <= 1), None)]
        self.assertEqual(len(hits), 1, sounds)

    def test_turtlo_loses_shells_and_lives_and_the_game(self):
        """Walking right into every enemy: the HUD tells it, and after the last life, GAME OVER, until START."""
        program = build.build(Project(ROOT / "demos/turtlo"), "host", quiet)
        seen, began, frame, leaving = [], [], [], []
        for line in build.simulate(program, 4500, "2 1 START\n5 1 RIGHT\n"):
            if not line.startswith("endFrame"):
                frame.append(line)
                continue
            title = any("Press Start" in call and "try Again" not in call for call in frame)
            leaving.append(any(re.match(r"drawSpriteFrame \d+ (29|30) ", call) for call in frame))
            shells = [int(m[1]) for call in frame if (m := re.match(r"drawSpriteFrame \d+ (\d+) (?:16|50|84) 12 0$", call))]
            lives = [int(m[1]) for call in frame if (m := re.match(r"drawSpriteFrame \d+ (\d+) 284 15 0$", call))]
            over = any("try Again" in call for call in frame)
            now = "title" if title else "over" if over else (lives[0], shells.count(0)) if lives and len(shells) == 3 else None
            if now and (not seen or seen[-1] != now):
                seen.append(now)
                began.append(int(line.split()[1]))
            frame = []
        # He may fall with shells left, but never skips one, nor a life.
        self.assertEqual((seen[0], seen[1], seen[-2:]), ("title", (4, 3), [(0, 0), "over"]), seen)
        # Each last hit has him leave the view, his eyes out.
        self.assertEqual(sum(b and not a for a, b in zip(leaving, leaving[1:])), sum(now[1] == 0 for now in seen[1:-2]))
        self.assertEqual(sorted({life for life, _ in seen[1:-2]}), [1, 2, 3, 4])
        for before, after in zip(seen[1:-2], seen[2:-2]):
            self.assertIn(after, ((before[0], before[1] - 1), (before[0] - 1, 3)), seen)
        # START leaves it, for the game again, once its sound has played.
        over, wait = began[-1], title_wait()
        lines = build.simulate(program, over + 100 + wait, f"2 1 START\n5 1 RIGHT\n{over + 10} 1 X\n{over + 60} 1 START\n{over + 62} 1 X\n")
        frames = "\n".join(lines).split("endFrame")
        shown = [i + 1 for i, text in enumerate(frames) if "try Again" in text]
        self.assertTrue(over + 50 + wait < shown[-1] <= over + 61 + wait)
        self.assertGreater(frames[over + 30].count("drawLine"), 40)         # it rains
        self.assertEqual(frames[over + 80 + wait].count("drawLine"), 0)

    def test_turtlo_falls_off_the_level_and_only_his_mace_comes_up(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/turtlo", folder / "game", ignore=shutil.ignore_patterns("build", "old"))

        def play(frames):
            program = build.build(Project(folder / "game"), "host", quiet)
            lines = build.simulate(program, frames + title_wait(), "2 1 START\n5 1 LEFT\n")
            return "\n".join(lines).split("endFrame")[title_wait():]

        # The wall at the level's left edge stops him.
        walking = [re.findall(r"drawSpriteFrame \d+ [1-4] (-?\d+) 136 1\n", text) for text in play(150)]
        self.assertTrue(walking[60])
        self.assertEqual(walking[60], walking[140])
        # Without it he falls there.
        path = folder / "game/scenes/level1.scene"
        scene = json.loads(path.read_text())
        scene["root"]["children"] = [c for c in scene["root"]["children"] if c["name"] != "LeftWall"]
        path.write_text(scene_text(scene))
        frames = play(400)
        lost = next(i for i, text in enumerate(frames) if re.search(r"drawSpriteFrame \d+ 3 284 15 0\n", text))
        turtlo = re.search(r"drawSpriteFrame (\d+) [1-4] -?\d+ -?\d+ 1\n", frames[10])[1]
        alone = frames[lost - 90:lost - 1]
        self.assertFalse(any(f"drawSpriteFrame {turtlo} " in text for text in alone))
        self.assertIn(f"drawSpriteFrame {turtlo} ", frames[lost - 92])
        before = set(re.findall(r"drawSpriteFrame (\d+) ", frames[10]))
        mace = [(int(m[2]), int(m[3])) for text in alone
                for m in re.finditer(r"drawSpriteFrame (\d+) [0-7] (-?\d+) (-?\d+) ", text) if m[1] not in before]
        self.assertEqual(len({x for x, _ in mace}), 1)      # straight up, and down again
        self.assertLess(min(y for _, y in mace), 100)
        self.assertGreater(mace[-1][1], 200)

    def test_turtlo_clears_the_level(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/turtlo", folder / "game", ignore=shutil.ignore_patterns("build", "old"))
        path = folder / "game/scenes/level1.scene"
        whole = json.loads(path.read_text())
        clear = json.loads((folder / "game/scenes/hud.scene").read_text())["root"]["children"][-1]["props"]
        left = 160 - clear["frame_w"] // 2

        def play(frames, inputs, turtlo, bear=None):
            """The frames where LEVEL CLEAR is, and then the title; with one enemy at most."""
            scene = json.loads(json.dumps(whole))
            children = scene["root"]["children"]
            goal = next(c for c in children if c["name"] == "Goal")["props"]["x"]
            bears = [c for c in children if c.get("instance", "").endswith(("bear.scene", "wasp.scene", "eagle.scene"))]
            scene["root"]["children"] = [c for c in children if c not in bears[bear is not None:]]
            next(c for c in children if c["name"] == "Turtlo")["props"]["x"] = turtlo(goal)
            if bear:
                bears[0].update(instance="scenes/bear.scene", props={"x": bear(goal), "y": 190})
            path.write_text(scene_text(scene))
            lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), frames + title_wait(), inputs)
            parts = "\n".join(lines).split("endFrame")[title_wait():]
            shown = [bool(re.search(rf"drawSpriteFrame \d+ 0 {left} -?\d+ 0\n", part)) for part in parts]
            return shown, ["Press Start" in part for part in parts], parts

        shown, title, frames = play(500, "2 1 START\n5 1 RIGHT\n", lambda goal: goal - 60)
        first = shown.index(True)
        self.assertLess(first, 60)
        self.assertEqual(sum(shown), 301)       # the one in which it changes the scene too
        self.assertTrue(any(title[first + 301:first + 303]))
        still = [re.findall(r"drawSpriteFrame \d+ 26 (-?\d+ -?\d+) 0\n", frames[first + n]) for n in (200, 290)]
        self.assertTrue(still[0] and still[0] == still[1], still)       # the mace up, though RIGHT is still held
        self.assertIn(f" 0 {left} {clear_y(folder) - 64} 0\n", frames[first + 200])
        # An enemy that walks by the flag doesn't clear the level, even one that is on Turtlo's layer.
        enemy = folder / "game/scenes/bear.scene"
        scene = json.loads(enemy.read_text())
        scene["root"]["props"]["layer"] = 1
        enemy.write_text(scene_text(scene))
        shown, _, _ = play(300, "2 1 START\n5 1 X\n", lambda goal: goal - 100, lambda goal: goal + 20)
        self.assertFalse(any(shown))

    def scene_lines(self, children, frames=2, script=None):
        """What a project with these nodes alone draws."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", "Game")
        root = {"name": "Main", "type": "Node2D", "children": children}
        if script:
            (folder / "game/scripts/main.c").write_text(script)
            root["script"] = "scripts/main.c"
        (folder / "game/scenes/main.scene").write_text(json.dumps({"root": root, "connections": []}))
        lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), frames, "")
        ends = [i for i, line in enumerate(lines) if line.startswith("endFrame")]
        return [line for line in lines[ends[-2] + 1:ends[-1]] if line.startswith("draw")]

    def sprite_boxes(self, *sprites, frames=2, script=None):
        """Those Sprite2D, 16x8 and red on the left, each in the middle of its own 80x56 dots of the screen. The last frame's
        calls that draw them, and what is seen of each from there: its box, and its first and last dots' colours."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", "Game")
        picture = Image.new("RGBA", (16, 8), (248, 0, 0, 255))
        picture.paste((0, 0, 248, 255), (8, 0, 16, 8))
        (folder / "game/assets").mkdir(exist_ok=True)
        picture.save(folder / "game/assets/flag.png")
        places = [(40 + i % 4 * 80, 28 + i // 4 * 56) for i in range(len(sprites))]
        children = [{"name": f"Flag{i}", "type": "Sprite2D", "props": {
            "x": x, "y": y, "texture": "assets/flag.png", "frame_w": 16, "frame_h": 8, **props}}
            for i, ((x, y), props) in enumerate(zip(places, sprites))]
        if script:
            (folder / "game/scripts/main.c").write_text(script)
            children[0]["script"] = "scripts/main.c"
        root = {"name": "Main", "type": "Node2D", "children": children}
        (folder / "game/scenes/main.scene").write_text(json.dumps({"root": root, "connections": []}))
        project = Project(folder / "game")
        project.settings["background"] = [0, 0, 0]
        lines = build.simulate(build.build(project, "host", quiet), frames, "")
        ends = [i for i, line in enumerate(lines) if line.startswith("endFrame")]
        shown = preview.frame_image(project, lines, int(lines[ends[-1]].split()[1]))
        seen = []
        for x, y in places:
            part = shown.crop((x - 40, y - 28, x + 40, y + 28))
            box = part.getbbox()
            name = lambda *dot: {(248, 0, 0): "red", (0, 0, 248): "blue"}.get(part.getpixel(dot))
            seen.append(box and (box[0] - 40, box[1] - 28, box[2] - 40, box[3] - 28, name(*box[:2]), name(box[2] - 1, box[3] - 1)))
        return [line.split()[0][10:] for line in lines[ends[-2]:ends[-1]] if line.startswith("drawSprite")], seen

    def test_a_sprite_turns_and_scales_about_its_node(self):
        calls, seen = self.sprite_boxes(
            {}, {"rotation": 90}, {"rotation": 180}, {"rotation": -90}, {"rotation": 360}, {"centered": False, "rotation": 90},
            {"scale": 2}, {"scale": 0.5}, {"centered": False, "scale": 2}, {"scale": 0}, {"rotation": 90, "flip_h": True},
            {"x": -30, "rotation": 45}, {"rotation": 90, "scale": 2})
        self.assertEqual(calls, ["Frame", "Rotated", "Rotated", "Rotated", "Frame", "Rotated", "Scaled", "Scaled", "Scaled", "Rotated",
                                 "Rotated"])        # neither the one of no size nor the one out of the view
        self.assertEqual(seen[:12], [
            (-8, -4, 8, 4, "red", "blue"), (-4, -8, 4, 8, "red", "blue"), (-8, -4, 8, 4, "blue", "red"),
            (-4, -8, 4, 8, "blue", "red"), (-8, -4, 8, 4, "red", "blue"), (-8, 0, 0, 16, "red", "blue"),
            (-16, -8, 16, 8, "red", "blue"), (-4, -2, 4, 2, "red", "blue"), (0, 0, 32, 16, "red", "blue"), None,
            (-4, -8, 4, 8, "blue", "red"), None])
        # Its middle falls between two dots.
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(seen[12], (-8, -16, 8, 16))), seen[12])

    def test_a_script_turns_a_sprite_for_as_long_as_it_wants(self):
        # 7 degrees a frame go past what fx holds at the 4,681st: 5,040 are 98 turns.
        script = '#include "project.h"\nSCRIPT(Main) { int frames; };\nvoid _process(Node *self)\n{\n'
        self.assertEqual(self.sprite_boxes({}, frames=5040, script=script + "\tself->sprite.rotation += FX(7);\n}\n"),
                         (["Frame"], [(-8, -4, 8, 4, "red", "blue")]))
        # As large as a script asks, it stays within what the VDP1 can draw: past it, Janus stops the game.
        calls, _ = self.sprite_boxes({}, frames=41, script=script + (
            "\tself->sprite.scale = FX(900);\n\tself->sprite.rotation = (++me->frames & 1) * FX(45);\n"
            "\tself->x = me->frames * FX(20) - FX(400);\n}\n"))
        self.assertEqual(calls, ["Rotated"])

    def test_a_canvas_layer_is_over_the_scene_whatever_the_z_index(self):
        box = lambda x, z=0: {"name": f"Box{x}", "type": "ColorRect", "props": {"x": x, "z_index": z}}
        layer = lambda name, number, *inside: {"name": name, "type": "CanvasLayer", "props": {"layer": number}, "children": list(inside)}
        lines = self.scene_lines([layer("Top", 2, box(1, -5)), layer("Hud", 1, box(2, 3), box(3)), layer("Behind", -1, box(4, 900)),
                                  box(5, 1000), box(6)])
        self.assertEqual([int(line.split()[1]) for line in lines], [4, 6, 5, 3, 2, 1])

    def test_a_progress_bar(self):
        bar = lambda name, y, **props: {"name": name, "type": "ProgressBar", "props": {
            "y": y, "width": 52, "height": 12, "max_value": 10, "value": 3, **props}}
        bars = [bar("Right", 0), bar("Left", 20, fill_mode="left"), bar("Up", 40, fill_mode="up", border=0),
                bar("Down", 60, fill_mode="down", border=2), bar("Little", 80, max_value=1000, value=1), bar("Empty", 100, value=-4),
                bar("Thin", 120, height=2), bar("Set", 140)]
        lines = self.scene_lines(bars, script='''#include "project.h"
SCRIPT(Main) { };
void _ready(Node *self) { progress_set_value($("Set"), 99); }
''')
        drawn = [tuple(map(int, line.split()[1:5])) for line in lines]
        bars[-1]["props"]["value"] = 99
        expected = [(x, b["props"]["y"] + y, w, h) for b in bars for x, y, w, h, _ in nodes.bar_parts(b)]    # the editor's
        self.assertEqual(drawn, expected)
        full = [d for d in drawn if d[1] < 20][-1], [d for d in drawn if 20 <= d[1] < 40][-1], [d for d in drawn if 40 <= d[1] < 60][-1]
        self.assertEqual(full, ((1, 1, 15, 10), (36, 21, 15, 10), (0, 49, 52, 3)))
        self.assertIn((1, 81, 1, 10), drawn)
        self.assertIn((1, 141, 50, 10), drawn)
        with self.assertRaisesRegex(ProjectError, "less than its max_value"):
            self.scene_lines([bar("Wrong", 0, min_value=10)])

    def particles(self, script="", frames=20, **props):
        """The particles drawn in each frame: (x0, y0, x1, y1) of a line, (x, y, width, height) of a square."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", "game")
        root = {"name": "Main", "type": "Node2D", "children": [
            {"name": "Rain", "type": "CPUParticles2D", "props": {"x": 160, "y": 100, "gravity_y": 0, **props}}]}
        if script:
            (folder / "game/scripts/main.c").write_text(script)
            root["script"] = "scripts/main.c"
        (folder / "game/scenes/main.scene").write_text(json.dumps({"root": root, "connections": []}))
        drawn = [[]]
        for line in build.simulate(build.build(Project(folder / "game"), "host", quiet), frames):
            if line.startswith("endFrame"):
                drawn.append([])
            elif line.startswith(("drawLine", "drawRectangle")):
                drawn[-1].append(tuple(map(int, line.split()[1:5])))
        return drawn[:-1]

    def test_particles_fall_as_rain(self):
        rain = dict(y=0, amount=10, lifetime=20, direction=90, spread=0, speed_min=5, speed_max=5, emission_w=100, shape="line", size=6)
        frames = self.particles(preprocess=True, frames=60, **rain)
        self.assertEqual({len(frame) for frame in frames[2:]}, {10})       # as many all along, from the start
        for x0, y0, x1, y1 in frames[30]:
            self.assertEqual((x1 - x0, y1 - y0), (0, 5))
            self.assertTrue(110 <= x0 <= 210 and 0 <= y1 <= 100)
        self.assertGreater(len({x for frame in frames for x, *_ in frame}), 20)
        lengths = [len(frame) for frame in self.particles(frames=30, **rain)]
        self.assertEqual(lengths, sorted(lengths))      # one after another
        self.assertEqual((lengths[0], lengths[-1]), (1, 10))
        # The furthest that the inspector allows doesn't go past what the numbers hold.
        self.particles(preprocess=True, frames=700, amount=20, lifetime=600, speed_min=32, speed_max=32, gravity_x=-2, gravity_y=2)
        with self.assertRaisesRegex(ProjectError, "speed_min, 3, is more than its speed_max"):
            self.particles(speed_min=3, speed_max=2)

    def test_particles_burst_when_a_script_says(self):
        script = """#include "project.h"
SCRIPT(Main) { int frames; };
void _process(Node *self)
{
	me->frames++;
	if (me->frames == 5 || me->frames == 30) {
		particles_restart($("Rain"));
	}
}
"""
        frames = self.particles(script, 50, amount=12, lifetime=10, emitting=False, one_shot=True, explosive=True, spread=180)
        seen = [i + 1 for i, frame in enumerate(frames) if frame]
        self.assertEqual({len(frame) for frame in frames}, {0, 12})
        self.assertEqual((seen[0], seen[8], seen[9], len(seen)), (5, 13, 30, 18), seen)
        self.assertGreater(len(set(frames[10])), 8)     # to every side
        stop = script.replace("me->frames == 5 || me->frames == 30", "me->frames == 20").replace(
            'particles_restart($("Rain"))', '$("Rain")->particles.emitting = false')
        lengths = [len(frame) for frame in self.particles(stop, 40, amount=10, lifetime=10)]
        self.assertEqual((lengths[15], lengths[35]), (10, 0))

    def test_an_animation_plays_its_frames_in_any_order(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))
        path = folder / "game/scenes/title.scene"
        scene = json.loads(path.read_text())
        runner = next(c for c in scene["root"]["children"] if c.get("type") == "AnimatedSprite2D")
        runner["props"].update(autoplay="odd", animations={"odd": {"frames": [2, 0, 2, 1], "ticks": 3, "loop": True}})
        path.write_text(json.dumps(scene))
        lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), 24, "")
        played = [int(m[1]) for line in lines if (m := re.match(r"drawSpriteFrame \d+ (\d+)", line))]
        self.assertGreater(len(played), 12, lines[:20])
        self.assertIn("2" * 3 + "0" * 3 + "2" * 3 + "1" * 3, "".join(map(str, played)))
        runner["props"]["animations"]["odd"]["frames"] = []
        path.write_text(json.dumps(scene))
        with self.assertRaisesRegex(ProjectError, "no frames"):
            Compiler(Project(folder / "game"), folder / "out").compile()
        # One still to be filled doesn't stop the build.
        runner["props"].update(autoplay="walk", animations={"new": runner["props"]["animations"]["odd"],
                                                            "walk": {"first": 1, "count": 2, "ticks": 3, "loop": True}})
        path.write_text(json.dumps(scene))
        compiler = Compiler(Project(folder / "game"), folder / "out")
        compiler.compile()
        self.assertTrue(any("'new' has no frames" in w for w in compiler.warnings), compiler.warnings)

    def test_a_camera_can_stop_where_the_map_does(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))
        path = folder / "game/scenes/title.scene"
        # 30 columns with tiles and 4 without; as tall as the screen, and an empty row more.
        cells = [[0] * 30 + [-1] * 4 for _ in range(14)] + [[-1] * 34]
        tiles = json.loads((folder / "game/scenes/level.scene").read_text())["root"]["children"]
        tileset = next(c for c in tiles if c.get("type") == "TileMap")["props"]["tileset"]
        path.write_text(json.dumps({"root": {"name": "Title", "type": "Node2D", "children": [
            {"name": "Map", "type": "TileMap", "props": {"tileset": tileset, "cells": cells}},
            {"name": "Camera", "type": "Camera2D", "props": {"x": 2000, "y": 2000, "limit_to_map": True}}]},
            "connections": []}))
        lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), 3, "")
        drawn = [line.split()[-2:] for line in lines if line.startswith("drawTileMap ")]
        self.assertTrue(drawn, lines)
        self.assertEqual(drawn[-1], [str(320 - 30 * 16), "0"])

    def bands_run(self, bands, **props):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))
        Image.new("RGB", (320, 240), (80, 160, 240)).save(folder / "game/assets/far.png")
        (folder / "game/scenes/title.scene").write_text(json.dumps({"root": {"name": "Title", "type": "Node2D", "children": [
            {"name": "Sky", "type": "Parallax2D", "props": {
                "texture": "assets/far.png", "x": 5, "repeat_y": True, "bands": bands, **props}},
            {"name": "Camera", "type": "Camera2D", "props": {
                "x": 360, "y": 312, "limit_right": 5000, "limit_bottom": 5000}}]}, "connections": []}))
        lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), 3, "")
        pictures = [Image.open(p) for p in sorted((folder / "game/build/work-files/host/gen").glob("map*.png"))]
        return [p.getbbox() for p in pictures if p.size == (320, 240)], [
            tuple(map(int, line.split()[1:])) for line in lines if line.startswith("drawTileMap ")][-len(bands["list"]):]

    def test_bands_move_at_their_own_speed(self):
        # The view is at 200, 200.
        boxes, drawn = self.bands_run({"direction": "horizontal", "list": [[0, 10], [100, 50]]}, scroll_y=0)
        self.assertEqual([y for _, _, y in drawn], [0, 0])
        for (_, x, _), wanted in zip(drawn, (5 - 20, 5 - 100)):
            self.assertAlmostEqual(x, wanted, delta=1)
        self.assertEqual(boxes, [(0, 0, 320, 100), (0, 100, 320, 240)])
        boxes, drawn = self.bands_run({"direction": "vertical", "list": [[0, 0], [37, 50], [200, 100]]}, scroll_x=0)
        self.assertEqual([x for _, x, _ in drawn], [5, 5, 5])
        for (_, _, y), wanted in zip(drawn, (0, -100, -200)):
            self.assertAlmostEqual(y, wanted, delta=1)
        self.assertEqual(boxes,
                         [(0, 0, 37, 240), (37, 0, 200, 240), (200, 0, 320, 240)])

    def scene_run(self, children, frames, camera=(360, 312), script=None, **limits):
        """A title scene of these, with the view at 200, 200 if the camera isn't moved; its trace, and its warnings."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))
        tiles = json.loads((folder / "game/scenes/level.scene").read_text())["root"]["children"]
        tileset = next(c for c in tiles if c.get("type") == "TileMap")["props"]["tileset"]
        Image.new("RGB", (384, 240), (80, 160, 240)).save(folder / "game/assets/far.png")
        for child in children:
            for node in [child, *child.get("children", [])]:
                if node["type"] == "TileMap":
                    node["props"].setdefault("tileset", tileset)
        (folder / "game/scenes/title.scene").write_text(json.dumps({"root": {"name": "Title", "type": "Node2D", "children": [
            *children, {"name": "Camera", "type": "Camera2D", "props": {
                "x": camera[0], "y": camera[1], "limit_right": 5000, "limit_bottom": 5000, "limit_to_map": True, **limits}}]},
            "connections": []}))
        said = []
        return build.simulate(build.build(Project(folder / "game"), "host", said.append), frames, ""), "\n".join(map(str, said))

    def test_a_parallax_moves_what_is_under_it(self):
        cells = [[1] * 60 for _ in range(40)]
        lines, said = self.scene_run([
            {"name": "Level", "type": "TileMap", "props": {"cells": cells}},
            {"name": "Far", "type": "Parallax2D", "props": {"x": 7, "scroll_x": 50, "scroll_y": 0, "autoscroll_x": -0.5},
             "children": [{"name": "Ship", "type": "ColorRect", "props": {"x": 300, "y": 40}},
                          # Longer than the level: the camera must not go by it.
                          {"name": "Sky", "type": "TileMap", "props": {"cells": [[2] * 200], "solid_tiles": [2]}}]}], 41)
        # The view is at 200, 200; after 41 frames it has gone 20.5 dots to the left.
        ship = [line.split()[1:3] for line in lines if line.startswith("drawRectangle ")]
        self.assertEqual(ship[0], ["206", "40"])
        self.assertEqual(ship[-1], ["186", "40"])
        maps = [line.split()[1:] for line in lines if line.startswith("drawTileMap ")]
        self.assertEqual(maps[-2:], [["0", "-200", "-200"], ["1", str(7 - 100 - 21), "0"]])
        self.assertIn("solid tiles stay", said)

    def test_a_parallax_has_a_picture_of_its_own(self):
        def far(**props):
            return {"name": "Far", "type": "Parallax2D", "props": {"texture": "assets/far.png", **props}}

        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))

        last, boxes = [], []

        def run(node, width, height, maps=1):       # one project for all: only the first build is a whole one
            Image.new("RGBA", (width, height), (80, 160, 240, 255)).save(folder / "game/assets/far.png")
            (folder / "game/scenes/title.scene").write_text(json.dumps({"root": {
                "name": "Title", "type": "Node2D", "children": [node, {"name": "Camera", "type": "Camera2D", "props": {
                    "x": 360, "y": 312, "limit_right": 5000, "limit_bottom": 5000}}]}, "connections": []}))
            said = []
            lines = build.simulate(build.build(Project(folder / "game"), "host", said.append), 2, "")
            last[:] = [line for line in lines if line.startswith("drawTileMap ")][-maps:]
            generated = folder / "game/build/work-files/host/gen"
            blue = [p for p in (Image.open(generated / name) for name in json.loads(
                (generated / "assets.json").read_text())["maps"]) if (80, 160, 240, 255) in {c for _, c in p.getcolors(9999)}]
            boxes[:] = [p.getbbox() for p in blue]
            return last[-1], blue[0].size, "\n".join(map(str, said))
        # 544x236, as it comes: no whole tiles down, and empty under it so that it is seen once.
        drawn, size, _ = run(far(scroll_x=50, scroll_y=0, y=20), 544, 236)
        self.assertEqual((drawn, size), ("drawTileMap 0 -100 20", (544, 240 + 512)))
        _, size, _ = run(far(repeat_x=False, repeat_y=True), 32, 48)
        self.assertEqual(size, (32 + 512, 48))
        with self.assertRaisesRegex(ProjectError, "with repeat_y, its height has to be a multiple of 8"):
            run(far(repeat_y=True), 544, 236)
        # Its bands: each its own share of the camera and its own autoscroll, and not scroll_x nor autoscroll_x.
        banded = {"scroll_x": 50, "scroll_y": 0, "autoscroll_x": 2, "bands": {
            "direction": "horizontal", "list": [[0, 25, -1], [112, 100]]}}
        run(far(**banded), 544, 236, 2)
        self.assertEqual(last, ["drawTileMap 0 -52 0", "drawTileMap 1 -200 0"])
        self.assertEqual(boxes, [(0, 0, 544, 112), (0, 112, 544, 236)])
        run(far(**{**banded, "bands": {"direction": "vertical", "list": [[0, 0], [100, 50]]}}), 544, 236, 2)
        self.assertEqual(last, ["drawTileMap 0 -96 0", "drawTileMap 1 -96 -100"])
        self.assertEqual(boxes, [(0, 0, 100, 236), (100, 0, 544, 236)])
        with self.assertRaisesRegex(ProjectError, "past the texture's 236"):
            run(far(bands={"direction": "horizontal", "list": [[0, 10], [236, 50]]}), 544, 236)
        # In a CanvasLayer nothing follows the camera, and the build says so.
        drawn, _, said = run({"name": "Canvas", "type": "CanvasLayer", "children": [far(scroll_x=50)]}, 64, 64)
        self.assertEqual(drawn, "drawTileMap 0 0 0")
        self.assertIn("take it out of there", said)

    def test_the_camera_ignores_the_maps_of_a_parallax(self):
        lines, _ = self.scene_run([
            {"name": "Level", "type": "TileMap", "props": {"cells": [[1] * 30 for _ in range(14)]}},
            {"name": "Far", "type": "Parallax2D", "children": [
                {"name": "Sky", "type": "TileMap", "props": {"cells": [[2] * 200 for _ in range(14)]}}]}], 2, (3000, 100))
        self.assertIn(f"drawTileMap 0 {320 - 30 * 16} 0", lines)

    def test_horizontal_bands_share_a_map(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))

        def run(size, frames=1, before=0, **props):
            """The maps of the last frame, the offset of each line, the warnings and the picture; the view is at 200, 200."""
            picture = Image.new("RGB", size)
            for x in range(size[0]):            # a column's colour says which it is
                picture.paste((x * 8 // size[0] * 32, 0, 128), (x, 0, x + 1, size[1]))
            picture.save(folder / "game/assets/far.png")
            others = [{"name": f"Map{i}", "type": "Parallax2D", "props": {
                "texture": "assets/far.png", "repeat_x": i > 0}} for i in range(before)]
            (folder / "game/scenes/title.scene").write_text(json.dumps({"root": {"name": "Title", "type": "Node2D", "children": [
                *others, {"name": "Far", "type": "Parallax2D", "props": {"texture": "assets/far.png", "scroll_y": 0, **props}},
                {"name": "Camera", "type": "Camera2D", "props": {
                    "x": 360, "y": 312, "limit_right": 5000, "limit_bottom": 5000}}]}, "connections": []}))
            said, project = [], Project(folder / "game")
            lines = build.simulate(build.build(project, "host", said.append), frames, "")
            ends = [i for i, line in enumerate(lines) if line.startswith("endFrame ")]
            last = lines[ends[-2] if len(ends) > 1 else 0:ends[-1]]
            scroll = [line.split()[2:] for line in last if line.startswith("setTileMapLineScroll ")]
            return ([line for line in last if line.startswith("drawTileMap ")], list(map(int, scroll[-1])) if scroll else None,
                    "\n".join(map(str, said)), preview.frame_image(project, lines, int(lines[ends[-1]].split()[1])))

        bands = {"direction": "horizontal", "list": [[0, 25, -1], [100, 50], [110, 100], [120, 0], [130, 200]]}
        # Five bands and one map. The Parallax2D's scroll_x and autoscroll_x go for none.
        maps, offsets, said, image = run((256, 240), 3, x=5, scroll_x=70, autoscroll_x=2, bands=bands)
        self.assertEqual(maps, ["drawTileMap 0 0 0"])
        at = 5
        self.assertEqual(offsets, [at - 50 - 3] * 100 + [at - 100] * 10 + [at - 200] * 10 + [at] * 10 + [(at - 400) + 256] * 94)
        self.assertNotIn("each of its bands", said)
        for line in (0, 105, 115, 125, 200):
            self.assertEqual(image.getpixel((160, line))[0], (160 - offsets[line]) % 256 // 32 * 32)
        # The bands go up and down with the picture; under it, the page's empty lines are the last one's.
        _, offsets, _, _ = run((256, 240), scroll_y=100, bands={"direction": "horizontal", "list": [[0, 0], [210, 50]]})
        self.assertEqual(offsets, [0] * 10 + [-100] * 214)
        # With repeat_y they come again.
        _, offsets, _, _ = run((128, 128), scroll_y=50, repeat_y=True, bands={
            "direction": "horizontal", "list": [[0, 0], [110, 25]]})
        self.assertEqual(offsets, [0] * 10 + [-50] * 18 + [0] * 110 + [-50] * 18 + [0] * 68)
        # What can't share one says why.
        two = {"direction": "horizontal", "list": [[0, 0], [100, 50]]}
        for size, before, props, message in (((384, 240), 0, {}, "width has to be"), ((256, 296), 0, {}, "288 dots at most"),
                                             ((256, 240), 0, {"repeat_y": True}, "height has to be"),
                                             ((256, 240), 0, {"repeat_x": False}, "without repeat_x"),
                                             ((256, 240), 2, {}, "first 2 maps")):
            maps, offsets, said, _ = run(size, before=before, bands=two, **props)
            self.assertEqual((len(maps), offsets), (before + 2, None))
            self.assertIn(message, said)

    def test_a_band_moves_by_itself_for_hours(self):
        frames = 2200
        lines, _ = self.scene_run([{"name": "Sky", "type": "Parallax2D", "props": {
            "texture": "assets/far.png", "scroll_y": 0, "bands": {
                "direction": "horizontal", "list": [[0, 0, 16], [112, 0]]}}}], frames)
        maps = [line.split()[1:] for line in lines if line.startswith("drawTileMap ")]
        places = [int(x) for index, x, _ in maps if index == "0"]
        self.assertEqual(places[:2], [16, 32])
        self.assertEqual({x for index, x, _ in maps if index == "1"}, {"0"})
        self.assertLess(max(places), 32767)
        self.assertLess(places[-1], places[1990])           # it went past the limit, and came back
        for i, x in enumerate(places):
            self.assertEqual((x - 16 * (i + 1)) % 1536, 0)  # 1536: whole maps of 384, and whole pages of 512

    def test_a_map_ends_unless_it_repeats(self):
        def places(x, y, **props):
            lines, _ = self.scene_run([
                {"name": "Level", "type": "TileMap", "props": {"cells": [[1] * 30 + [-1] * 2] * 15, **props}}], 3,
                (x + 160, y + 112), limit_to_map=False, limit_left=-9000, limit_top=-9000, limit_right=9000, limit_bottom=9000)
            return [line.split()[2:] for line in lines if line.startswith("drawTileMap ")][-1]

        width = {}
        for repeat in (False, True):
            self.assertEqual(places(300, 100, repeat_x=repeat, repeat_y=repeat), ["-300", "-100"])
            width[repeat] = places(4000, 3000, repeat_x=repeat, repeat_y=repeat)
        self.assertEqual(width[True], ["-4000", "-3000"])
        # Past its 480 x 240 dots it stays where its screen of nothing is all that is seen; and before them too.
        self.assertEqual(width[False], ["-480", "-240"])
        self.assertEqual(places(-4000, -3000), ["320", "224"])
        cells = [[1] * 30 + [-1] * 2] * 15
        self.assertEqual(nodes.map_size(cells, 16, False, False), (50, 29))
        self.assertEqual(nodes.map_size(cells, 16, True, True), (32, 15))

    def test_wrong_bands_are_named(self):
        for rows, props, message in (([[0, 10], [240, 50]], {}, "past the texture"), ([[8, 10]], {}, "first is at 0"),
                                     ([[0, 10], [9, 10], [9, 10]], {}, "each after"),
                                     ([[0, 10], [9, 201]], {}, "speed is a %"),
                                     ([[0, 10, 17], [9, 20]], {}, "autoscroll"),
                                     ([[i * 9, 10] for i in range(5)], {}, "needs 5 tile maps.*\n.*width has to be 512, 256, 128 or 64 dots, and it is 320")):
            with self.assertRaisesRegex(ProjectError, message):
                self.bands_run({"direction": "horizontal", "list": rows}, **props)
        _, said = self.scene_run([{"name": "Sky", "type": "TileMap", "props": {"cells": [[1]], "bands": {}}}], 1)
        self.assertIn("a TileMap has no 'bands': it is left out", said)

    def test_a_smooth_camera_does_not_make_its_target_tremble(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "game", ignore=shutil.ignore_patterns("build"))
        (folder / "game/scripts/walker.c").write_text(
            '#include "project.h"\nSCRIPT(Walker) { EXPORT(fx, speed, 1.5); };\n'
            "void _process(Node *self) { self->x += me->speed; }\n")
        scene = {"root": {"name": "Title", "type": "Node2D", "script": "scripts/walker.c", "children": [
            {"name": "Box", "type": "ColorRect"},
            {"name": "Camera", "type": "Camera2D", "props": {"smoothing": 3, "limit_right": 5000}}]}, "connections": []}
        (folder / "game/scenes/title.scene").write_text(json.dumps(scene))
        lines = build.simulate(build.build(Project(folder / "game"), "host", quiet), 400, "")
        places = [int(line.split()[1]) for line in lines if line.startswith("drawRectangle ")]
        self.assertEqual(len(places), 400)
        self.assertEqual(len(set(places[300:])), 1, places[300:320])

    def test_a_pit_sends_the_player_back(self):
        lines = self.play(400, run_right([]))
        self.assertFalse(any("LEVEL CLEAR" in line for line in lines))

    def test_coins_are_counted_and_make_sparks(self):
        lines = self.play(700, run_right([109, 279, 331, 375]))
        self.assertTrue(any('"COINS 1"' in line for line in lines))
        self.assertTrue(any(line.startswith("drawRectangle") for line in lines))

    def sounds(self, lines, assets=ROOT / "demos/moonrun/assets"):
        """The WAVs played, in order: the trace names a sound by its load, and a load by its length."""
        lengths, loaded, played = {}, {}, []
        for path in assets.rglob("*.wav"):
            with wave.open(str(path)) as f:
                lengths[f.getnframes()] = path.stem
        for line in lines:
            if found := re.match(r"loadSound (\d+): (\d+) samples", line):
                loaded[found[1]] = lengths[int(found[2])]
            elif found := re.match(r"playSound (\d+) ", line):
                played.append(loaded[found[1]])
        return played

    def test_each_event_has_its_sound(self):
        lines = self.play(700, run_right([109, 279, 331, 375]))
        won = self.sounds(lines)
        self.assertEqual(won.count("jump"), 4)
        self.assertIn("coin", won)
        self.assertIn("stomp", won)
        self.assertEqual(won.count("clear"), 1)
        self.assertIn("hurt", self.sounds(self.play(400, run_right([]))))

    def test_turtlo_has_music_at_the_title(self):
        program = build.build(Project(ROOT / "demos/turtlo"), "host", quiet)
        lines = build.simulate(program, 60 + title_wait(), "30 1 START\n33 1 -\n")
        music = [line for line in lines if "Track" in line]
        self.assertRegex(music[0], r"playTrack \d+ volume \d+ loop")
        self.assertEqual(music[1], "stopTrack")         # what the level plays is its own

    def test_turtlo_is_heard(self):
        """START, a jump, an attack that hits nothing, and one that hits a bear: one sound, though they touch for several frames."""
        program = build.build(Project(ROOT / "demos/turtlo"), "host", quiet)
        keys = [(2, "START"), (5, "RIGHT"), (60, "RIGHT+A"), (70, "RIGHT"), (110, "RIGHT+B"), (113, "RIGHT"), (136, "RIGHT+B"),
                (139, "RIGHT"), (170, "X")]
        wait = title_wait()
        lines = build.simulate(program, 200 + wait, "".join(
            f"{frame + (wait if held != 'START' else 0)} 1 {held}\n" for frame, held in keys))
        self.assertEqual(self.sounds(lines, ROOT / "demos/turtlo/assets/sounds"),
                         ["sfx_-_success", "Jump", "attack", "attack", "attack_hit"])

    def test_signal_from_a_timer_blinks_the_text(self):
        lines = self.play(70)
        shown = "\n".join(lines).split("endFrame")
        self.assertIn("PRESS START", shown[10])
        self.assertNotIn("PRESS START", shown[40])
        self.assertIn("PRESS START", shown[65])

    def test_many_restarts_leak_nothing(self):
        # Finish the level, start it again, three times: every sprite and map loads again each time.
        one = run_right([109, 279, 331, 375])
        lines, shift = [], 0
        for _ in range(3):
            for line in one.splitlines():
                frame, rest = line.split(" ", 1)
                lines.append(f"{int(frame) + shift} {rest}")
            lines.append(f"{640 + shift} 1 -")
            shift += 700
        trace = self.play(2100, "\n".join(lines) + "\n")
        self.assertGreaterEqual(sum(line.startswith("unloadTileMaps") for line in trace), 2)

    def test_preview_draws_the_level(self):
        lines = self.play(90, "5 1 START\n8 1 -\n")
        image = preview.frame_image(self.project, lines, 90)
        self.assertEqual(image.size, (320, 224))
        self.assertGreater(len(image.getcolors(1 << 16)), 15)


class Compile(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        shutil.copytree(ROOT / "demos/moonrun", self.folder / "game", ignore=shutil.ignore_patterns("build"))
        self.folder /= "game"

    def change(self, scene, function):
        path = self.folder / "scenes" / scene
        data = json.loads(path.read_text())
        function(data)
        path.write_text(json.dumps(data))

    def compile(self):
        compiler = Compiler(Project(self.folder), self.folder / "out")
        compiler.compile()
        return (self.folder / "out/project.c").read_text()

    def refused(self, scene, function, message):
        self.change(scene, function)
        with self.assertRaisesRegex(ProjectError, message):
            self.compile()

    def test_exports_override_the_script(self):
        self.assertIn("{ 0, { 49152 } }", self.compile())    # Crab3's speed, 0.75

    def test_a_scene_is_chosen_by_its_path(self):
        script = self.folder / "scripts/title.c"
        text = script.read_text().replace("change_scene(&scene_level)", "change_scene_to_file(me->next)")
        text = re.sub(r"(SCRIPT\(\w+\)\s*\{)", r'\1\n\tEXPORT(ScenePath, next, "scenes/level.scene");', text)
        script.write_text(text)

        def after_start():
            lines = build.simulate(build.build(Project(self.folder), "host", quiet), 40, "5 1 START\n8 1 -\n")
            return any('"COINS 0"' in line for line in lines[-60:])
        self.assertTrue(after_start())
        holder = []

        def choose(scene, path="scenes/title.scene"):
            stack = [scene["root"]]
            while stack:
                node = stack.pop()
                if node.get("script") == "scripts/title.c":
                    node["exports"] = {"next": path}
                    holder.append(node["name"])
                stack += node.get("children", [])
        self.change("title.scene", choose)
        self.assertTrue(holder)
        self.assertFalse(after_start())         # the title again
        # A scene renamed takes the script's string and the node's with it.
        project = Project(self.folder)
        project.rename_file("scenes/title.scene", "intro")
        project.rename_file("scenes/level.scene", "first")
        self.assertIn('"scenes/first.scene"', script.read_text())
        self.assertIn('"next": "scenes/intro.scene"', (self.folder / "scenes/intro.scene").read_text())
        self.compile()
        self.refused("intro.scene", lambda s: choose(s, "scenes/nope.scene"), "next is the scene 'scenes/nope.scene'")
        self.change("intro.scene", lambda s: choose(s, "scenes/first.scene"))
        script.write_text(script.read_text().replace("me->next", '"scenes/gone.scene"'))
        with self.assertRaisesRegex(ProjectError, "title.c: one of its scenes is the scene 'scenes/gone.scene'"):
            self.compile()

    def test_scene_text_round_trips(self):
        for path in (self.folder / "scenes").glob("*.scene"):
            scene = json.loads(path.read_text())
            self.assertEqual(json.loads(scene_text(scene)), scene)

    def test_refuses_what_the_saturn_cannot_do(self):
        self.refused("coin.scene", lambda s: s["root"]["children"][0]["props"].update(frame_w=12), "multiple of 8")

    def test_refuses_an_unknown_signal(self):
        self.refused("coin.scene", lambda s: s["connections"][0].update(signal="nope"), "no signal")

    def test_refuses_a_function_of_another_nodes_script(self):
        self.refused("coin.scene", lambda s: s["connections"][0].update(method="crab_on_body_entered"),
                     "coin.c has no void crab_on_body_entered")

    def test_refuses_a_scene_inside_itself(self):
        self.refused("coin.scene", lambda s: s["root"]["children"].append(
            {"name": "Again", "instance": "scenes/coin.scene"}), "contains itself")

    def test_warns_of_maps_that_take_too_much_memory(self):
        def huge(scene):
            scene["root"]["children"][1]["props"]["cells"] = [[1] * 256 for _ in range(256)]
        self.change("level.scene", huge)
        compiler = Compiler(Project(self.folder), self.folder / "out")
        compiler.compile()
        self.assertIn("main RAM", " ".join(compiler.warnings))

    def test_refuses_a_fifth_tile_map(self):
        def more(scene):
            ground = scene["root"]["children"][1]
            for i in range(3):
                copy = json.loads(json.dumps(ground))
                copy["name"] = f"More{i}"
                copy["props"]["cells"][0][i] = 2
                scene["root"]["children"].append(copy)
        self.refused("level.scene", more, "needs 5 tile maps")


class Scripts(unittest.TestCase):
    """Small scripts on the root of an empty project."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        new_project(self.folder / "game")
        self.folder /= "game"
        path = self.folder / "scenes/main.scene"
        scene = json.loads(path.read_text())
        scene["root"]["script"] = "scripts/main.c"
        path.write_text(json.dumps(scene))
        (self.folder / "scenes/main_child.scene").write_text('{"root": {"name": "Child", "type": "Node2D"}}')

    def play(self, *scripts, frames=10):
        for name, text in zip(("main", "other"), scripts):
            (self.folder / f"scripts/{name}.c").write_text('#include "project.h"\n' + text)
        log = []
        lines = build.simulate(build.build(Project(self.folder), "host", log.append), frames)
        self.assertFalse([line for line in log if "warning" in line])
        return "\n".join(lines).split("endFrame")

    def test_helpers(self):
        shown = self.play("""
SCRIPT(Main) { EXPORT(int, start, -(2 + 1)); EXPORT(fx, half, 0.5); int calls; };
static void never(Node *self) { saturnadot_panic("called after it was freed", NULL); }
static void later(Node *self) { if (++me->calls < 3) after(self, 2, later); label_set_text($("Hello"), "CALLS %d", me->calls); }
void _ready(Node *self)
{
	Node *gone = spawn(self, &scene_main_child, 0, 0);
	after(gone, 3, never);
	queue_free(gone);
	after(self, 2, later);
	label_set_text($("Hello"), "%d %d %d %d %d %d", me->start, (int)me->half, (int)move_toward(5, 0, 2),
		(int)move_toward(-1, 0, 2), (int)clamp(9, 0, 4), sign(-7) + (int)lerp(0, 8, FX(0.5)));
}
void _exit_tree(Node *self) { other_help(self, 1); }
""", "SCRIPT(Other) { };\nvoid other_help(Node *self, int n) { }\n")
        self.assertIn('"-3 32768 3 0 4 3"', shown[0])
        for frame, text in ((1, "CALLS 1"), (2, "CALLS 1"), (3, "CALLS 2"), (5, "CALLS 3"), (9, "CALLS 3")):
            self.assertIn(text, shown[frame])

    BASIC = r"""
SCRIPT(Main) {
	EXPORT(int, n, -3); EXPORT(float, f, 1.5f / 2); EXPORT(float, g, 2); EXPORT(bool, b, true);
	EXPORT(String, s, "a (b); \"c\" // d"); EXPORT(String, t, "");
};
void _ready(Node *self)
{
	label_set_text($("Hello"), "%d %d %d %d %s|%s|", me->n, (int)fx_from_float(me->f), (int)(me->g * 100), me->b, me->s, me->t);
}
"""

    def test_the_basic_types_are_exported(self):
        self.assertIn(json.dumps("-3 49152 200 1 ") [:-1], self.play(self.BASIC)[0])
        self.assertIn("a (b); ", self.play(self.BASIC)[0])
        path = self.folder / "scenes/main.scene"
        scene = json.loads(path.read_text())
        scene["root"]["exports"] = {"n": 7, "f": -0.25, "g": 1e-7, "b": False, "s": {"text": "Hello"}, "t": {"text": "x.scene"}}
        path.write_text(json.dumps(scene))
        self.assertIn('"7 -16384 0 0 Hello|x.scene|"', self.play(self.BASIC)[0])
        log = []                                # and the Saturn's compiler takes them too
        build.build(Project(self.folder), "saturn", log.append)
        self.assertFalse([line for line in log if "warning" in line], log)
        # Inside an instance, a text isn't taken for a node's path, nor a scene's path.
        scene["root"]["exports"]["next"] = "scenes/main.scene"
        path.write_text(json.dumps(scene))
        (self.folder / "scenes/outer.scene").write_text(json.dumps({"root": {"name": "Outer", "type": "Node2D", "children": [
            {"name": "Level", "instance": "scenes/main.scene"}]}}))
        root, _ = Project(self.folder).expand("scenes/outer.scene")
        self.assertEqual(root["children"][0]["exports"], scene["root"]["exports"])
        scene["root"]["exports"] = {"s": "Hello"}
        path.write_text(json.dumps(scene))
        with self.assertRaisesRegex(ProjectError, "another type for it now"):
            self.play(self.BASIC)

    ARRAYS = r"""
#define WAVES 3
SCRIPT(Main) {
	EXPORT(int, n[WAVES], {5, -(2 + 1)}); EXPORT(fx, x[2], {0.5, 2}); EXPORT(float, f[1], {1.5});
	EXPORT(bool, b[2], { true, }); EXPORT(String, s[2], {"a, b", "}"}); EXPORT(Node *, to[2], {NULL});
	EXPORT(ScenePath, next[1], {"scenes/main.scene"}); int after;
};
void _ready(Node *self)
{
	me->after = 9;
	label_set_text($("Hello"), "%d %d %d %d %d %d %d%d %s|%s %d%d %c %d", me->n[0], me->n[1], me->n[2], (int)me->x[0], fx_to_int(me->x[1]),
		(int)(me->f[0] * 2), me->b[0], me->b[1], me->s[0], me->s[1], me->to[0] != NULL, me->to[1] == $("Hello"), me->next[0][7], me->after);
}
"""

    def test_arrays_are_exported(self):
        self.assertIn('"5 -3 0 32768 2 3 10 a, b|} 00 m 9"', self.play(self.ARRAYS)[0])
        path = self.folder / "scenes/main.scene"
        scene = json.loads(path.read_text())
        scene["root"]["exports"] = {"n[2]": 7, "x[0]": 0.25, "b[1]": True, "s[1]": {"text": "c"}, "to[1]": "Hello"}
        path.write_text(json.dumps(scene))
        self.assertIn('"5 -3 7 16384 2 3 11 a, b|c 01 m 9"', self.play(self.ARRAYS)[0])
        log = []
        build.build(Project(self.folder), "saturn", log.append)
        self.assertFalse([line for line in log if "warning" in line], log)
        # Shorter now: what the scene has for the rest is left out, and it says so.
        script = self.folder / "scripts/main.c"
        script.write_text('#include "project.h"\n' + self.ARRAYS.replace("WAVES 3", "WAVES 2").replace("me->n[2]", "0"))
        log = []
        build.build(Project(self.folder), "host", log.append)
        self.assertTrue(any("shorter array now: n[2] is left out" in line for line in log), log)

    def test_a_float_given_to_an_fx_is_warned_of(self):
        (self.folder / "scripts/main.c").write_text(
            '#include "project.h"\nSCRIPT(Main) { EXPORT(float, f, 1.5); };\nvoid _process(Node *self) { self->x += me->f; }\n')
        log = []
        build.build(Project(self.folder), "host", log.append)
        self.assertTrue(any("warning" in line and "float" in line for line in log), log)

    def test_a_body_changes_its_shape(self):
        """It is stuck under a ceiling until it is lower; an area over its head loses it too."""
        box = lambda name, kind, y, h, **more: {"name": name, "type": kind, "props": {
            "shape_x": -20, "shape_y": y, "shape_w": 40, "shape_h": h, **more}}
        body = {"name": "Body", "type": "CharacterBody2D", "script": "scripts/other.c",
                "props": {"shape_x": -5, "shape_y": -10, "shape_w": 10, "shape_h": 20}}
        (self.folder / "scenes/main.scene").write_text(json.dumps({"root": {
            "name": "Main", "type": "Node2D", "script": "scripts/main.c", "children": [
                box("Floor", "StaticBody2D", 10, 10), box("Ceiling", "StaticBody2D", -20, 15), box("Head", "Area2D", -9, 3),
                body, {"name": "Text", "type": "Label"}]}}))
        shown = self.play("""
SCRIPT(Main) { int frames; };
void _process(Node *self)
{
	Node *body = $("Body");
	if (++me->frames == 4) { body->body.shape.y = 0; body->body.shape.height = 10; }
	label_set_text($("Text"), "%d %d %d %d", test_move(body, 0, 0), test_move(body, 0, FX(1)), test_move(body, 0, -FX(6)),
		$("Head")->area.count);
}
""", "SCRIPT(Other) { };\n")
        self.assertIn('"1 1 1 1"', shown[2])
        self.assertIn('"0 1 1 0"', shown[8])

    def test_groups(self):
        box = lambda name, groups: {"name": name, "type": "Area2D", "props": {"groups": groups}}
        (self.folder / "scenes/main.scene").write_text(json.dumps({"root": {
            "name": "Main", "type": "Node2D", "script": "scripts/main.c", "children": [
                box("Area", ""), box("Plain", ""), box("Wall", "Solid, enemyCollider"), {"name": "Text", "type": "Label"}]}}))
        text = """
SCRIPT(Main) { int frames; };
void _process(Node *self)
{
	Node *wall = area_touching($("Area"), GROUP_ENEMYCOLLIDER);
	label_set_text($("Text"), "%d %d %d %d", wall == $("Wall"), is_in_group($("Wall"), GROUP_SOLID),
		is_in_group($("Plain"), GROUP_SOLID), is_in_group(NULL, GROUP_SOLID));
	if (++me->frames == 5) { remove_from_group($("Wall"), GROUP_ENEMYCOLLIDER); add_to_group($("Plain"), GROUP_SOLID); }
}
"""
        shown = self.play(text)
        self.assertIn('"1 1 0 0"', shown[3])
        self.assertIn('"0 1 1 0"', shown[8])
        log = []
        (self.folder / "scripts/main.c").write_text('#include "project.h"\n' + text.replace("GROUP_SOLID", "GROUP_SOLDI"))
        build.build(Project(self.folder), "host", log.append)
        self.assertTrue(any("no node is in the group 'soldi'" in line for line in log), log)
        scene = self.folder / "scenes/main.scene"
        scene.write_text(scene.read_text().replace("Solid, enemy", "not one, "))
        with self.assertRaisesRegex(ProjectError, "the group 'not one'"):
            build.build(Project(self.folder), "host", log.append)

    CAMERA = """
SCRIPT(Main) { EXPORT(Node *, target, NULL); EXPORT(bool, follow_x, true); EXPORT(bool, follow_y, false); };
void _process(Node *self)
{
	if (me->target == NULL) return;
	if (me->follow_x) self->x = global_x(me->target);
	if (me->follow_y) self->y = global_y(me->target);
}
"""

    def followed(self, exports, target="Hero", frames=30):
        """The place on the screen of a box at 0, 0, seen by a camera with these exports; the hero moves 10 a frame."""
        (self.folder / "scenes/hero.scene").write_text(json.dumps({"root": {
            "name": "Hero", "type": "Node2D", "script": "scripts/other.c", "children": [{"name": "Eye", "type": "Node2D"}]}}))
        (self.folder / "scenes/main.scene").write_text(json.dumps({"root": {"name": "Main", "type": "Node2D", "children": [
            {"name": "Box", "type": "ColorRect"},
            {"name": "Hero", "instance": "scenes/hero.scene", "props": {"x": 200, "y": 300}},
            {"name": "Camera", "type": "Camera2D", "script": "scripts/main.c",
             "props": {"y": 112, "limit_right": 9000, "limit_bottom": 9000},
             "exports": {**({"target": target} if target else {}), **exports}}]}}))
        shown = self.play(self.CAMERA, "SCRIPT(Other) { int frames; };\nvoid _process(Node *self) { self->x += FX(10); "
                          "self->y += FX(10); if (++me->frames == 40) queue_free(self); }\n", frames=frames)
        return [line.split()[1:3] for part in shown for line in part.splitlines() if line.startswith("drawRectangle ")]

    def test_a_script_is_given_a_node_of_the_scene(self):
        self.assertEqual(self.followed({})[9], ["-140", "0"])                                   # 200 + 100 - 160
        self.assertEqual(self.followed({"follow_x": False, "follow_y": True})[9], ["0", "-288"])
        self.assertEqual(self.followed({}, "Hero/Eye")[9], ["-140", "0"])                       # inside an instance
        self.assertEqual(self.followed({}, None)[9], ["0", "0"])
        places = self.followed({}, frames=60)                   # freed after 40 frames: NULL, and it stays there
        self.assertEqual(places[45], places[59])
        self.assertLess(int(places[59][0]), -400)
        with self.assertRaisesRegex(ProjectError, "target is 'Nobody', which isn't a node"):
            self.followed({}, "Nobody")
        with self.assertRaisesRegex(ProjectError, "another type for it now"):
            self.followed({"follow_x": "Hero"})

    def test_a_property_that_is_no_more_is_left_out(self):
        self.followed({})
        path = self.folder / "scenes/main.scene"
        scene = json.loads(path.read_text())
        scene["root"]["children"][2]["props"]["follow_y"] = False
        path.write_text(json.dumps(scene))
        log = []
        build.build(Project(self.folder), "host", log.append)
        self.assertTrue(any("a Camera2D has no 'follow_y'" in line for line in log), log)

    def test_a_node_given_inside_an_instance_goes_with_it(self):
        self.followed({})
        (self.folder / "scenes/outer.scene").write_text(json.dumps({"root": {"name": "Outer", "type": "Node2D", "children": [
            {"name": "Level", "instance": "scenes/main.scene"}]}}))
        root, _ = Project(self.folder).expand("scenes/outer.scene")
        self.assertEqual(root["children"][0]["children"][2]["exports"], {"target": "Level/Hero"})

    def test_a_missing_node_is_named(self):
        with self.assertRaisesRegex(ProjectError, "No node of this name:: Nope"):
            self.play('SCRIPT(Main) { };\nvoid _ready(Node *self) { $("Nope")->visible = false; }')

    def test_mistakes_are_explained(self):
        for text, message in (
                ("SCRIPT(Main) { };\nvoid _proces(Node *self) { }", "_proces: the engine calls"),
                ("SCRIPT(Main) { };\nvoid _process(void) { }", r"_process is void _process\(Node \*self\)"),
                ("SCRIPT(Main) { EXPORT(char, c, 1); };", "an int, a float, an fx, a bool, a String, a Node"),
                ("SCRIPT(Main) { EXPORT(String, s, HELLO); };", "a text in quotes"),
                ("SCRIPT(Main) { EXPORT(int, a[2], {1, 2, 3}); };", "up to 2 values"),
                ("SCRIPT(Main) { EXPORT(int, a[2], 1); };", "up to 2 values"),
                ("SCRIPT(Main) { EXPORT(int, a[N], {1}); };", "its size is a number"),
                ("SCRIPT(Main) { EXPORT(bool, a[2], {true, 1}); };", r"a\[1\], 1\): true or false"),
                ("SCRIPT(Main) { EXPORT(ScenePath, a[2], {\"scenes/main.scene\"}); };", "needs its 2 scenes"),
                ("SCRIPT(Main) { EXPORT(Node *, target, self); };", "chosen in the inspector"),
                ("SCRIPT(Main) { EXPORT(bool, on, 1); };", "true or false"),
                ("typedef struct M { int a; } M;\nSCRIPT(M, .ready = x);", "the old way"),
                ("int x;", "needs one SCRIPT")):
            with self.assertRaisesRegex(ProjectError, message):
                self.play(text)
        with self.assertRaisesRegex(ProjectError, "main.c's name too"):
            self.play("SCRIPT(Main) { };", "SCRIPT(Main) { };")


class Disc(unittest.TestCase):
    def test_the_demo_builds_a_disc_without_warnings(self):
        log = []
        cue = build.build(Project(ROOT / "demos/moonrun"), "saturn", log.append)
        self.assertTrue(cue.with_suffix(".iso").stat().st_size > 100000)
        self.assertFalse([line for line in log if "warning" in line])
        self.assertEqual(cue.parent, ROOT / "demos/moonrun/build/moonrun")
        self.assertEqual(sorted(p.name for p in cue.parent.iterdir()), ["moonrun.cue", "moonrun.iso"])

    def test_music_is_a_track_of_the_disc(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        game = folder / "game"
        shutil.copytree(ROOT / "demos/moonrun", game, ignore=shutil.ignore_patterns("build"))
        samples = b"".join(struct.pack("<hh", i % 3000, -(i % 5000)) for i in range(5 * 44100))

        def song(name, data, rate=44100):
            with wave.open(str(game / f"assets/{name}.wav"), "wb") as sound:
                sound.setnchannels(2)
                sound.setsampwidth(2)
                sound.setframerate(rate)
                sound.writeframes(data)

        def players(*names):
            level = json.loads((ROOT / "demos/moonrun/scenes/level.scene").read_text())
            level["root"]["children"] += [{"name": n.title(), "type": "AudioPlayer", "props": {
                "sound": f"assets/{n}.wav", "loop": n == "one", "autoplay": n == "one", "volume": 100}} for n in names]
            (game / "scenes/level.scene").write_text(json.dumps(level))
        song("one", samples)
        song("two", samples[::-1])
        players("one", "two")
        lines = build.simulate(build.build(Project(game), "host", quiet), 60, "5 1 START\n8 1 -\n")
        self.assertEqual([line for line in lines if "Track" in line], ["playTrack 2 volume 100 loop"])
        cue = build.build(Project(game), "saturn", quiet)
        self.assertEqual(re.findall('FILE "(.*)"', cue.read_text()), ["moonrun.iso", "moonrun-01.bin", "moonrun-02.bin"])
        # Two seconds of silence, and the samples alone: a WAV's header would be a click.
        self.assertEqual((cue.parent / "moonrun-01.bin").read_bytes()[2 * 44100 * 4:][:len(samples)], samples)
        # One less: its file goes from the disc's folder.
        players("one")
        cue = build.build(Project(game), "saturn", quiet)
        self.assertEqual(sorted(p.name for p in cue.parent.iterdir()), ["moonrun-01.bin", "moonrun.cue", "moonrun.iso"])
        # Compressed in the project, the disc has the same: its samples, as long and nearly equal.
        wav = game / "assets/one.wav"
        if shutil.which("ffmpeg"):
            tone = b"".join(struct.pack("<hh", *[round(9000 * math.sin(i / d)) for d in (16, 40)]) for i in range(5 * 44100))
            song("one", tone)
            audio.ffmpeg("-i", wav, "-c:a", "libvorbis", "-q:a", 5, game / "assets/one.ogg")
            level = game / "scenes/level.scene"
            level.write_text(level.read_text().replace("one.wav", "one.ogg"))
            cue = build.build(Project(game), "saturn", quiet)
            track = (cue.parent / "moonrun-01.bin").read_bytes()[2 * 44100 * 4:][:len(tone)]
            apart = [abs(a - b) for a, b in zip(*(struct.unpack(f"<{len(t) // 2}h", t) for t in (track, tone)))]
            self.assertLess(sum(apart) / len(apart), 300)
            level.write_text(level.read_text().replace("one.ogg", "one.wav"))
        song("one", samples[:4000])
        with self.assertRaisesRegex(ProjectError, "assets/one.wav: a sound has to be mono, and music an OGG, or stereo"):
            build.build(Project(game), "host", quiet)

    def test_sounds_too_large_for_their_memory_say_so(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", "Game")
        scene = json.loads((folder / "game/scenes/main.scene").read_text())
        for n in range(3):
            with wave.open(str(folder / f"game/assets/long{n}.wav"), "wb") as sound:
                sound.setparams((1, 2, 22050, 0, "NONE", ""))
                sound.writeframes(bytes((i * (n + 3)) % 251 for i in range(420000)))
            scene["root"]["children"].append({"name": f"Long{n}", "type": "AudioPlayer", "props": {"sound": f"assets/long{n}.wav"}})
        (folder / "game/scenes/main.scene").write_text(json.dumps(scene))
        with self.assertRaisesRegex(ProjectError, r"sounds don't fit .* take 1230 KB: long2.wav 410, .*make it Music"):
            build.build(Project(folder / "game"), "saturn", quiet)

    def _with_data(self, kilobytes):
        """Builds a game whose script has that much data."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", "Game")
        (folder / "game/scripts/large.c").write_text(
            '#include "project.h"\n\nSCRIPT(Large) {\n\tint at;\n};\n\n'
            f"static const int data[{kilobytes * 256}] = {{ 1, 2, 3 }};\n\n"
            "void _process(Node *self)\n{\n\tme->at = (me->at + 7) % 100;\n\tself->x = FX(data[me->at]);\n}\n")
        path = folder / "game/scenes/main.scene"
        scene = json.loads(path.read_text())
        scene["root"]["children"].append({"name": "Large", "type": "Node2D", "script": "scripts/large.c"})
        path.write_text(json.dumps(scene))
        return build.build(Project(folder / "game"), "saturn", quiet)

    def test_a_program_too_large_for_the_memory_says_so(self):
        with self.assertRaisesRegex(ProjectError, "doesn't fit in the Saturn's main memory"):
            self._with_data(1000)

    def test_a_program_that_leaves_no_room_to_run_says_so(self):
        with self.assertRaisesRegex(ProjectError, r"main memory.* scenes/main.scene needs \d+ KB more to load"):
            self._with_data(780)

    def test_the_sounds_are_out_of_the_main_memory(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/turtlo", folder / "turtlo", ignore=shutil.ignore_patterns("build"))
        build.build(Project(folder / "turtlo"), "saturn", quiet)
        linked = (folder / "turtlo/build/work-files/saturn/build/turtlo.map").read_text(errors="replace")
        sounds = re.findall(r"^ \.rodata\.snd\d+_\w+\s+0x([0-9a-f]+)\s+0x[1-9a-f]", linked, re.M)
        self.assertGreater(len(sounds), 3)
        self.assertTrue(all(0x200000 <= int(address, 16) < 0x300000 for address in sounds), sounds)

    def test_a_title_with_quotes_and_accents_builds(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        new_project(folder / "game", 'Niño "Ñandú"; $x')
        cue = build.build(Project(folder / "game"), "saturn", quiet)
        self.assertEqual(cue.name, "nino_nandu_x.cue")
        self.assertIn(b"Nino Nandu x", cue.with_suffix(".iso").read_bytes()[:4096])

    def test_a_project_still_builds_after_its_folder_is_renamed(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        shutil.copytree(ROOT / "demos/moonrun", folder / "before", ignore=shutil.ignore_patterns("build"))
        build.build(Project(folder / "before"), "saturn", quiet)
        (folder / "before").rename(folder / "after")
        cue = build.build(Project(folder / "after"), "saturn", quiet)
        self.assertEqual(cue, (folder / "after/build/moonrun/moonrun.cue").resolve())


if __name__ == "__main__":
    unittest.main()
