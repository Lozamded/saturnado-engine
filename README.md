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

If your system has no PySide6 package, use a [virtual environment](#other-systems-or-a-virtual-environment).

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

## Other systems, or a virtual environment

A virtual environment keeps the Python packages of this project apart from the system's. It is optional on Linux, where it
replaces the packages of step 1 but `git`, `curl`, `xz-utils`, `gcc` and `python3`; step 2 is the same. On macOS and Windows
it is the way to install them. Inside one, use its Python in every command of this page, in place of `python3`.

**Linux**

```
sudo apt install python3-venv
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python saturnado.py
```

**macOS** (not tried yet)

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-macos-universal.tar.xz
echo "b7b660d6653fb291ed34ff8658450a8df6fbadb5a0c16b853660a5573e3dbfe6  .tools/janus.tar.xz" | shasum -a 256 -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-macos-universal .tools/janus
.venv/bin/python saturnado.py
```

**Windows** (not tried yet; in PowerShell)

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
mkdir .tools
curl.exe -L -o .tools\janus.zip https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-windows-x64.zip
Get-FileHash .tools\janus.zip
Expand-Archive .tools\janus.zip .tools
Rename-Item .tools\janus-0.1.0-windows-x64 janus
.venv\Scripts\python saturnado.py
```

`Get-FileHash` must show `2b1982cbd16d84ea8f746860a23c4865da630488489f33d060d821b3dc391e81`. `sim` and the engine's tests are for Linux only.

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
python3 saturnado.py
```

This opens the project manager: make a new project, or choose one to open it in the editor. There, **F7** builds the disc
and **F5** builds and plays it. The editor's **Project** menu makes new projects and changes to another one.
"Remove from list" never deletes a project's files.

The same from the command line:

```
python3 saturnado.py new mygame       # an empty project
python3 saturnado.py edit mygame      # opens it in the editor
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

## Draw levels in the editor

Choose a TileMap in the scene tree, then a tile in the inspector and a tool:

| Tool | Key | |
|---|---|---|
| Paint | T | left paints, right erases |
| Rectangle | R | drag to fill a rectangle; with the right button, to empty it |
| Fill | G | changes the tile clicked and all like it that touch it |
| Pick | I | takes the tile clicked, to paint with it; Ctrl+click does the same with any other tool |

Escape leaves the tool. A map grows by itself to the right and down as you draw; the inspector's **Resize...** button
changes any side. A right click on a tile in the inspector makes it solid, or not.

To place coins, enemies and the like, drag their scene from the **Scenes** list onto the view; hold Ctrl to snap to 8
dots. It goes beside the others of its kind, or in the plain node chosen.

## A project

| | |
|---|---|
| `project.saturnado` | name, main scene, background colour, input actions |
| `scenes/*.scene` | JSON: a tree of nodes and its signal connections. A node can be an `instance` of another scene |
| `scripts/*.c` | each with one `SCRIPT(Name)`; all are built |
| `assets/` | PNG and WAV |

Nodes: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer. Their properties are in `saturnado_tools/nodes.py`.

## A script

```c
#include "project.h"            /* the engine, your ACTION_*, SIGNAL_* and scene_*, and the other scripts' functions */

SIGNAL(died);                   /* a signal of its own: SIGNAL_DIED */

SCRIPT(Player)                  /* the data that each node with this script has: me */
{
	EXPORT(fx, speed, 2);   /* in the inspector; an int or an fx */
	int lives;              /* starts at 0 */
	Node *sprite;
};

void _ready(Node *self)
{
	me->sprite = $("Sprite");
}

void _process(Node *self)       /* every frame */
{
	self->body.velocity_x = get_axis(ACTION_LEFT, ACTION_RIGHT) * me->speed;
	move_and_slide(self);
	if (is_action_just_pressed(ACTION_JUMP)) {
		play("JumpSound");
	}
}
```

| Godot | Here |
|---|---|
| `_ready`, `_process`, `_exit_tree` | the same names, with `(Node *self)` |
| `@export var speed = 2.0` | `EXPORT(fx, speed, 2);` |
| `speed` | `me->speed` |
| `$Sprite`, `get_node_or_null("../X")` | `$("Sprite")`, `get_node(self, "../X")` |
| `$JumpSound.play()` | `play("JumpSound")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(self)`, `change_scene(&scene_level)` |
| `died.emit()`, `connect` | `emit(SIGNAL_DIED)`, `signal_connect(...)` |
| `await get_tree().create_timer(2).timeout` | `after(self, 120, function)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |
| `clamp`, `lerp`, `move_toward`, `sign` | the same names |

`me` works in any function that has a `Node *self`. A script's functions can be called from the others, as
`player_die(node)`, unless they are `static`. A signal calls a `void name(Node *self, Node *other)` of the script of the
node it is connected to; connecting one in the editor adds the function if it isn't there.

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
