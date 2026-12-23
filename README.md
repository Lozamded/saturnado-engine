# Saturnado Engine

**English** | [Español](README.es.md)

A 2D game engine for the Sega Saturn, inspired by Godot: scenes are trees of nodes, scripts are attached to nodes, and
nodes talk by signals. It has its own desktop editor, and scripts are written in C. It runs on libgame2d, from
[Janus](https://github.com/cheviman/saturn-fullset). The demo, *Moon Run*, has been played on an emulator and on a real
Saturn with a SAROO.

## Build the demo game

These steps are for Linux on a 64-bit PC, the only system Saturnado has been tried on. Run every command from this
folder, the one with `saturnado.py`.

**1. Install the programs it needs** (Debian, Ubuntu and similar):

```
sudo apt install git curl xz-utils gcc cmake ninja-build python3 python3-pil python3-pyside6.qtwidgets
```

If your system has no PySide6 package, install it with `pip install PySide6` in a virtual environment. Only the editor
needs it.

**2. Get the Saturn compiler**, the Janus 0.1.0 package (a 102 MB download):

```
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-linux-x64.tar.xz
echo "f161b44c1440e24b0797d9e95aff38a70b372f071e0e31b175106d3fc7bf1ad9  .tools/janus.tar.xz" | sha256sum -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-linux-x64 .tools/janus
```

**3. Build the disc:**

```
python3 saturnado.py build demo
```

The finished disc is in `demo/build/moonrun/`: `moonrun.cue` and `moonrun.iso`. Keep the two files together.
`demo/build/` can be deleted at any time: the next build makes it again.

## Play it

**On a real Saturn with a SAROO.** Copy the whole `demo/build/moonrun` folder into the `ISO` folder of the SD card, so
that the card has `ISO/moonrun/moonrun.cue` and `ISO/moonrun/moonrun.iso`.

**On your own emulator.** Open `demo/build/moonrun/moonrun.cue`.

**On the emulator that comes with Janus.** Put a BIOS dumped from your own Saturn at `bios/saturn_bios.bin`, or name its
file in `SATURNADO_BIOS`, then:

```
python3 saturnado.py run demo
```

**Controls in Moon Run:** left and right to walk, A, B or C to jump, Start to begin.

## Make your own game

```
python3 saturnado.py new mygame       # an empty project
python3 saturnado.py edit mygame      # the editor: F7 builds the disc, F5 builds and plays it
python3 saturnado.py build mygame     # the disc, in mygame/build/mygame/
```

## Test the logic on the PC (optional)

`sim` plays a game's logic with no emulator or BIOS, and can draw its last frame. It needs the Janus sources beside this
folder, or their path in `SATURNADO_JANUS_SOURCE`:

```
git clone https://github.com/cheviman/saturn-fullset ../saturn-fullset
python3 saturnado.py sim demo --frames 90 --png frame.png
python3 -m unittest discover -s tests       # the engine's own tests
```

## A project

| | |
|---|---|
| `project.saturnado` | name, main scene, background colour, input actions |
| `scenes/*.scene` | JSON: a tree of nodes and its signal connections. A node can be an `instance` of another scene |
| `scripts/*.c` | each with one `SCRIPT(...)`; all are built |
| `assets/` | PNG and WAV |

Nodes: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer. Their properties are in `saturnado_tools/nodes.py`.

## A script

```c
#include "project.h"            /* the engine, and this project's ACTION_*, SIGNAL_* and scene_* */

SIGNAL(died);                   /* a signal of its own: SIGNAL_DIED */

typedef struct Player { fx speed; Node *sprite; } Player;       /* one for each node */

static void player_ready(Node *self) { STATE(self, Player)->sprite = get_node(self, "Sprite"); }

static void player_process(Node *self)          /* every frame */
{
	self->body.velocity_x = get_axis(ACTION_LEFT, ACTION_RIGHT) * STATE(self, Player)->speed;
	move_and_slide(self);
}

SCRIPT(Player, .ready = player_ready, .process = player_process,
	.exports = EXPORTS(EXPORT_FIXED(Player, speed, 2)));    /* in the inspector */
```

| Godot | Here |
|---|---|
| `_ready`, `_process`, `@export` | `.ready`, `.process`, `EXPORT_INT` / `EXPORT_FIXED` |
| `$Sprite`, `get_node("../X")` | `get_node(self, "Sprite")`, `get_node(self, "../X")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(node)`, `change_scene(&scene_level)` |
| `died.emit()`, `connect` | `signal_emit(self, SIGNAL_DIED, self)`, `signal_connect(...)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |

Numbers with a fraction are `fx`, 16.16 fixed point: `FX(1.5)`, `fx_mul(a, b)`. No `float`: the SH-2 has no FPU.
Velocities are in dots a frame, not a second.

## The Saturn's limits, checked by the build where it can

- 256 nodes alive, 4 TileMaps in a scene (a VDP2 plane each).
- TileMaps are always under the sprites, or over all of them with `front`; `z_index` orders the rest.
- A sprite's frame is a multiple of 8 wide. 15 colours or fewer is cheapest; 4 textures of 16-255 at once.
- 428 KB of sprites loaded at once. They load at first use and are freed at `change_scene`.
- An Area2D tracks 8 things at once.

## License

[MIT](LICENSE). Janus is a separate download with its own licenses, listed in its `LICENSES.md`.
