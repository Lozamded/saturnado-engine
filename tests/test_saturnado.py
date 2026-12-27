"""python3 -m unittest discover -s tests   (from this folder; about ten seconds)"""
import json
import re
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from saturnado_tools import build, preview  # noqa: E402
from saturnado_tools.compiler import Compiler  # noqa: E402
from saturnado_tools.project import Project, ProjectError, new_project, scene_text  # noqa: E402


def quiet(_):
    pass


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

    def test_a_pit_sends_the_player_back(self):
        lines = self.play(400, run_right([]))
        self.assertFalse(any("LEVEL CLEAR" in line for line in lines))

    def test_coins_are_counted_and_make_sparks(self):
        lines = self.play(700, run_right([109, 279, 331, 375]))
        self.assertTrue(any('"COINS 1"' in line for line in lines))
        self.assertTrue(any(line.startswith("drawRectangle") for line in lines))

    def sounds(self, lines):
        """The WAVs played, in order: the trace names a sound by its load, and a load by its length."""
        lengths, loaded, played = {}, {}, []
        for path in (ROOT / "demos/moonrun/assets").glob("*.wav"):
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
        self.assertIn("{ 0, 49152 }", self.compile())    # Crab3's speed, 0.75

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
        self.refused("level.scene", more, "5 TileMaps")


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
static void never(Node *self) { saturnado_panic("called after it was freed", NULL); }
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

    def test_a_missing_node_is_named(self):
        with self.assertRaisesRegex(ProjectError, "No node of this name:: Nope"):
            self.play('SCRIPT(Main) { };\nvoid _ready(Node *self) { $("Nope")->visible = false; }')

    def test_mistakes_are_explained(self):
        for text, message in (
                ("SCRIPT(Main) { };\nvoid _proces(Node *self) { }", "_proces: the engine calls"),
                ("SCRIPT(Main) { };\nvoid _process(void) { }", r"_process is void _process\(Node \*self\)"),
                ("SCRIPT(Main) { EXPORT(char, c, 1); };", "an int or an fx"),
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
