# Saturnadot Engine

**English** | [Español](README.es.md)

A 2D game engine for the Sega Saturn, inspired by Godot: scenes are trees of nodes, scripts are attached to nodes, and
nodes talk by signals. It has its own desktop editor, and scripts are written in C. It runs on libgame2d, from
[Janus](https://github.com/cheviman/saturn-fullset). The demo is *Turtlo*, a platformer with a
turtle and his spiked mace. A smaller one, *Moon Run*, has been played on an emulator and on a real Saturn with a SAROO.

## Start the engine

These steps are for Linux on a 64-bit PC, the only system Saturnadot has been tried on. Run every command from this
folder, the one with `saturnadot.py`. For the others, see
[macOS and Windows](#macos-and-windows).

**1. Install the programs it needs** (Debian, Ubuntu and similar):

```
sudo apt install git curl xz-utils gcc python3 python3-venv
```

**2. Make a virtual environment**, which keeps the Python packages of this project apart from the system's:

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

> **Note:** some systems don't need it. Debian, Ubuntu and similar have these packages of their own, so there you can skip
> this step and run `sudo apt install cmake ninja-build python3-pil python3-pyside6.qtwidgets` instead.

To import MP3, OGG and other sounds, install FFmpeg too: `sudo apt install ffmpeg`. The rest works without it, but for a
game whose music is compressed.

**3. Start it:**

```
python3 saturnadot.py
```

This opens the project manager. The first time, the demo is already in its list: choose it and press **Open** to see it in
the editor, or make a project of your own with **New project...**. To build and play games, get the Saturn compiler too, in
the next section.

In each new terminal, run `source .venv/bin/activate` again before the commands of this page.

## Build the demo game

**1. Get the Saturn compiler**, the Janus 0.1.0 package (a 102 MB download). This is done only once:

```
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-linux-x64.tar.xz
echo "f161b44c1440e24b0797d9e95aff38a70b372f071e0e31b175106d3fc7bf1ad9  .tools/janus.tar.xz" | sha256sum -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-linux-x64 .tools/janus
```

**2. Build the disc:** press **F7** in the editor with the demo open, or run:

```
python3 saturnadot.py build demos/turtlo
```

The finished disc is in `demos/turtlo/build/turtlo/`: `turtlo.cue` and `turtlo.iso`. Keep the two files together.
`demos/turtlo/build/` can be deleted at any time: the next build makes it again.

## macOS and Windows

These steps make the virtual environment, get the Saturn compiler and start the engine. In the other commands of this page,
use the environment's Python as here, in place of `python3`.

**macOS** (not tried yet)

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p .tools
curl -L -o .tools/janus.tar.xz https://github.com/cheviman/saturn-fullset/releases/download/v0.1.0/janus-0.1.0-macos-universal.tar.xz
echo "b7b660d6653fb291ed34ff8658450a8df6fbadb5a0c16b853660a5573e3dbfe6  .tools/janus.tar.xz" | shasum -a 256 -c
tar -xf .tools/janus.tar.xz -C .tools
mv .tools/janus-0.1.0-macos-universal .tools/janus
.venv/bin/python saturnadot.py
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
.venv\Scripts\python saturnadot.py
```

`Get-FileHash` must show `2b1982cbd16d84ea8f746860a23c4865da630488489f33d060d821b3dc391e81`. `sim` and the engine's tests are for Linux only.

## Play it

**On a real Saturn with a SAROO.** Copy the whole `demos/turtlo/build/turtlo` folder into the `ISO` folder of the SD card, so
that the card has `ISO/turtlo/turtlo.cue` and `ISO/turtlo/turtlo.iso`.

**On your own emulator.** Open `demos/turtlo/build/turtlo/turtlo.cue`.

**On the emulator that comes with Janus.** Put a BIOS dumped from your own Saturn at `bios/saturn_bios.bin`, or name its
file in `SATURNADOT_BIOS`, then:

```
python3 saturnadot.py run demos/turtlo
```

**Controls in Turtlo:**

| Buttons | What he does |
|---|---|
| Left, right | Walks |
| A or C | Jumps; a short press is a short jump |
| B | Attacks with the mace; in the air, spins with it to both sides |
| Up + B | Attacks upwards, on the floor or in the air |
| Down + B in the air | Falls on the mace, and bounces off what it hits |
| Down | Goes into his shell, where nothing hurts him |

**The other demo**, `demos/moonrun`, is built and played the same way. Its controls: left and right to walk, A, B or C to jump,
Start to begin.

## Make your own game

In the project manager, **New project...** makes an empty project and opens it in the editor. There, **Build** (F7) builds the disc
and **Run** (F5) builds and plays it, both at the top right. The editor's **Project** menu makes new projects and changes to another one.
"Remove from list" never deletes a project's files.

The same from the command line:

```
python3 saturnadot.py new mygame       # an empty project
python3 saturnadot.py edit mygame      # opens it in the editor
python3 saturnadot.py build mygame     # the disc, in mygame/build/mygame/
```

## Test the logic on the PC (optional)

`sim` plays a game's logic with no emulator or BIOS, and can draw its last frame. It needs the Janus sources beside this
folder, or their path in `SATURNADOT_JANUS_SOURCE`:

```
git clone https://github.com/cheviman/saturn-fullset ../saturn-fullset
python3 saturnadot.py sim demos/turtlo --frames 90 --png frame.png
python3 -m unittest discover -s tests       # the engine's own tests
```

## Project settings

**Project > Project settings...** has the game's title, the scene it starts with, the background colour and the **input
actions**: add one, give it a name and tick its buttons. In a script, `jump` is `ACTION_JUMP`. If you rename or remove an action, the
scripts that still use it are listed in the Output panel. **Save** writes `project.saturnadot` at once; Ctrl+Z doesn't undo it.

## Choose the text editor

**Edit > Editor settings...** has the program that opens the scripts: with **Open script** in the inspector, or from the **Scripts**
tab. To give a script to a node, drag it from that tab onto the node, in the **Scene
tree**, or onto **script**, in the inspector. Choose one of the list, look for it with **Browse...**, or write its command, with options if it needs them: `code -r`. One that
runs in a terminal needs the terminal too: `konsole -e vim`. It is for every project in this computer.

## Name the nodes

A new node is called as its type. To give it a name of its own, choose it and write it in **name**, at the top of the
inspector, or press **F2**. Signals follow the new name; scripts that look for the old one, as `$("Sprite")`, are listed in
the Output panel for you to change.

## Move nodes in the scene tree

Drag a node onto another to put it inside, or between two to change its order: a line shows where it goes. It stays at the same
place on the screen, its children and signals go with it, and Ctrl+Z puts it back. Scripts that name it, as `$("../Door")`, are
listed in the Output panel, for you to change its path.

**Ctrl+Up** and **Ctrl+Down** move it one place among those beside it.

## Copy nodes to another scene

Choose a node, press **Ctrl+C**, open the other scene and press **Ctrl+V**. All under the node goes with it, and so do the signals
between its nodes. It is pasted beside the node chosen, at the same place on the screen; right click a node and choose **Paste
inside** to put it under that one. What doesn't come, as a signal to a node that wasn't copied, is listed in the Output panel.

It is a copy: later changes to one don't reach the other. For that, use **Save as scene...** and add that scene to both.

## Manage the assets

The **Assets** tab has the project's pictures (PNG) and sounds (WAV, or OGG for music; [others are converted](#import-sounds-and-music)). Choose one to see its size, its colours and which nodes use it.

- **Add files**: press **Import > Pictures and sounds...**, here or in the top bar, or drop them on the list from the file manager. They are copied into the project.
- **Folders**: **New folder** makes one. Drag a file to it, or right click the file and choose **Move to**.
- **Right click** a file to open, duplicate, rename, move or delete it. **F2**, **Ctrl+D** and **Del** work too, for the file if this
  list was clicked last, and for the node if not.
- **Delete** says first who uses it, and moves it to the system's trash.

What is renamed or moved here, folders too, the scenes follow. If you move files with the file manager instead, the scenes
lose them, and the tab says which: **Find them** looks for them by name in the other folders, and the scenes use those.

## Import sounds and music

**Import > Sounds and music...**, in the top bar or the **Assets** tab, takes MP3, OGG, WAV, FLAC and other files from the PC and
makes them into what the Saturn plays. Your files stay as they are. It needs FFmpeg.

1. Choose one or more files. The window shows each one's shape, and in grey what is left out.
2. Set where it starts and ends, its fade out and its quality. **Listen** plays it as it will be.
3. Look at its size: all the sounds of a scene share about 500 KB. That is 11 seconds at 22,050 Hz and 16 bits, or 45 at the
   smallest quality. A longer one starts as **Music**.
4. Press **Import**, and choose it in an AudioPlayer's **sound**, or drag it there from the **Assets** tab.
   Dropped on a node of the **Scene tree**, an AudioPlayer takes it, and any other node gets a new AudioPlayer with it. **Play**, below it, plays it there.

**Music** is a track of the disc, as in a CD: it can be long, in stereo, and takes none of the sound memory. An AudioPlayer plays it
as any sound, with these differences:

- One plays at a time, and it stops when the scene changes.
- With **loop**, there is a short silence before it starts again.
- It has to last 4 seconds or more, and takes about 10 MB of the disc a minute. A CD has room for some 70 minutes.
- The disc has more files, so copy its whole folder.

**Compression** keeps the music's file small in the project, and in git: a 2:20 song goes from 24 MB to about 3. It is then an OGG,
which the build takes back to what the disc needs, so whoever builds the game needs FFmpeg. The disc takes the same and the
game runs the same. To compress a song that is in the project, right click it and choose **Convert...**: the scenes follow.

A mono WAV is a sound. An OGG, or a stereo WAV of 44,100 Hz and 16 bits, is music.

The same window opens when you drop such a file on the **Assets** tab. A WAV that the Saturn plays as it is gets copied with no
question. To cut or shrink a sound of the project, right click it there and choose **Convert...**

## Rename files

The **Scenes**, **Scripts** and **Assets** tabs list the project's files. To rename one, right click it and choose
**Rename...**, or click it and press **F2**. The scenes that use it follow the new name, and so do the main scene and each
`scene_name` in the scripts. Rename them here and not in the file manager, which leaves the scenes with the old name. There is
no undo for it: rename it back.

## Drop files on the nodes

Drag a picture or a sound from the **Assets** tab to a node of the **Scene tree**. If the node has one of its own, as a Sprite2D or an
AudioPlayer, it takes it. Any other gets a new Sprite2D or AudioPlayer with it. A picture is shown whole if a sprite can be that
large: if it has several frames, set **frame_w** and **frame_h**.

Drop a picture on the scene itself, and a new Sprite2D is made there. **Ctrl** snaps it to 8 dots. It goes inside the node chosen, if
that is a Node, a Node2D or a Parallax2D, or else in the scene's first node.

## Animate sprites

Choose an AnimatedSprite2D: its animations open in the **Sprite frames** panel, at the bottom.

1. Choose its **texture** in the inspector, and in the panel how many frames the picture has across and down.
2. Press **New** and type a name.
3. Click the picture's frames in the order they play; Shift+click adds all up to one. A frame can be used more than once.

In the strip above, drag a frame to move it; **Del** or a right click takes it away. The preview plays at the Saturn's speed
(NTSC): **Ticks a frame** is how long each one is seen, in 1/60 of a second. **Autoplay** (▶) is the one that plays when the
scene starts; a script plays any with `sprite_play(me->sprite, "walk")`. If you rename one, the Output panel says which scripts have
the old name.

## Draw levels in the editor

Choose a TileMap in the scene tree, then a tile in the inspector and a tool:

| Tool | Key | |
|---|---|---|
| Paint | T | left paints, right erases |
| Rectangle | R | drag to fill a rectangle; with the right button, to empty it |
| Fill | G | changes the tile clicked and all like it that touch it |
| Pick | I | takes the tile clicked, or the block of the map you drag over, to paint with; holding Ctrl does the same with any other tool |

Escape leaves the tool. A map grows by itself to the right and down as you draw; the inspector's **Resize...** button
changes any side. A right click on a tile in the inspector makes it solid, or not.

To paint with **several tiles at once**, drag over them in the tileset, or click one corner and Shift+click the other. Ctrl+click
adds or takes off a single tile; the gaps between them leave the map as it is. Paint puts the whole block down, and Rectangle and
Fill repeat it. A right click on one of them makes them all solid, or not.

The **-** and **+** buttons under the tileset, or Ctrl+wheel over it, change its zoom.

**Expand...**, under the tileset in the inspector, opens the tileset and the map side by side in a big window, with the same tools and
keys. The wheel zooms the map, Ctrl+wheel the tileset, and dragging with the middle button moves the map. What you draw is in the scene
at once; Escape or **Close** goes back.

To place coins, enemies and the like, drag their scene from the **Scenes** list onto the view; hold Ctrl to snap to 8
dots. It goes beside the others of its kind, or in the plain node chosen.

## Add a background

1. Add a TileMap and move it up with **Ctrl+Up**, before the level's: what comes first is drawn behind.
2. Choose the picture as its **tileset**, with sides that are multiples of 16, and press **Fill with the whole picture**.
3. Set **parallax_x** to 25: it moves at a quarter of the camera's speed, and looks far away. **parallax_y** 0 keeps it still up and
   down.

A map ends at its last tiles. For a background, turn on **repeat_x** (and **repeat_y**, up and down): a picture whose left and right ends
match then covers a level of any length. **Fill with the whole picture** turns both on. The editor shows it once.

### Things far away

A **Parallax2D** is a background with its own speed. Choose its picture in **texture**: it repeats to the left and right, and up and
down too with **repeat_y**. **scroll_x** and **scroll_y** are the % of the camera's movement, and **autoscroll_x** and
**autoscroll_y** its movement by itself, in dots a frame. Move it with **Ctrl+Up** before the level's TileMap, to be behind it, and don't
put it in a CanvasLayer, which stays still on the screen.

It gives its speed to all the nodes under it, sprites too: a ship or a bird in the distance. Drag nodes into it in the scene tree; or,
with it chosen, add them with **+ Node** or drop a scene on the view. The texture can be left empty.

It is for scenery: areas and bodies under it still touch where they are in the level, not where they are seen. A sprite
passes once. The texture takes one of the scene's 4 TileMaps, and so does each TileMap under it.

### Bands

Parts of one picture can move at their own speed, like a sky and a sea. Choose the Parallax2D that has it as its
texture, and in **bands**:

1. Choose **horizontal** (strips one over another, each with its own speed across) or **vertical** (side by side, each with its
   own speed up and down).
2. Drag the red lines in the view to where each band starts, or write the dot.
3. Give each its **speed**: 0 stays still on the screen, 100 moves with the level. **Add band** cuts the last one in two.
4. For a band that moves by itself, like clouds, set its **autoscroll**, in dots a frame: -0.25 is a slow drift to the left.

Up to 16 horizontal bands share **one** of the scene's 4 TileMaps, if the picture fits the Saturn's line scroll: **512, 256, 128 or
64 dots wide**, up to 288 tall, with **repeat_x**, and among the scene's first two maps. If not, each band takes a TileMap of its own:
the inspector and the build say why. **Make it fit** makes a copy of the picture at a width that does, and uses it: look at how
it joins, above all if it has houses or trees. Each vertical band always takes one. With those turn on **repeat_y**, or they leave a gap as they
go up and down.

**scroll_x** and **autoscroll_x** (or **scroll_y** and **autoscroll_y**, if the bands are vertical) are then only for the nodes under it:
each band moves by its own numbers alone.

## Follow the player with a camera

Open the player's scene and add a Camera2D under its first node: the view follows it. Turn on **limit_to_map** and it stops at
the last tiles of the scene's TileMaps, however long you draw the level (backgrounds don't count: a parallax other than 100, or a
Parallax2D); without it, it stops at the four limits. With the camera chosen, a pink box shows where that is. It stops the view alone:
to keep the player inside too, put a StaticBody2D at the end. **smoothing** 3 is a
soft start and stop, and 0 none.

**Or make it a node of the level**, with a script that is given the player: each level then has its own camera. Add a Camera2D to the
level, last in the tree, and in its script:

```c
#include "project.h"

SCRIPT(PlayerCamera)
{
	EXPORT(Node *, target, NULL);   /* chosen in the inspector, among the scene's nodes */
	EXPORT(bool, follow_x, true);
	EXPORT(bool, follow_y, true);   /* off: it stays at the height where you put it */
};

void _process(Node *self)
{
	if (me->target == NULL) return;
	if (me->follow_x) self->x = global_x(me->target);
	if (me->follow_y) self->y = global_y(me->target);
}
```

Choose the player in **target**. The limits still count: a camera at y 112 shows the first 224 dots of the level.

## Show lives and health

What goes on the screen and not in the level, such as lives, goes under a **CanvasLayer**: the camera doesn't move it, and it is
drawn over the scene whatever the **z_index** of the sprites. With several, the one with the larger **layer** is on top; -1 is behind
the scene's sprites. Only a TileMap with **front** is over them all.

A **ProgressBar** is a bar that fills up from **min_value** to **max_value**. In a script, `progress_set_value($("Hud/Bar"), me->hp)`.

`demos/turtlo/scenes/hud.scene` is an example with pictures: a shell for each health point, and the lives. Turtlo sends the signal
`health_changed`, and the level connects it to the HUD, so neither has to know where the other is.

## Rain, dust and sparks

A **CPUParticles2D** throws many small squares or lines: rain, snow, dust, sparks. They are one node, so 60 drops take no more nodes
than one, and each costs about a line's drawing. The view shows them still, and the dotted box is where they begin.

- **Rain**: an **emission_w** as wide as the screen, placed over its top, **direction** 90 (down), **shape** line, and **preprocess**
  so that it is already falling. Two nodes, one with smaller and darker drops and a lower **z_index**, look deeper.
- **A burst**: **one_shot** and **explosive** on, **emitting** off, and in a script `particles_restart($("Sparks"))`.

`demos/turtlo/scenes/rain.scene` is an example, which the game over uses. They move with their node, and touch nothing.

## A project

| | |
|---|---|
| `project.saturnadot` | name, main scene, background colour, input actions |
| `scenes/*.scene` | JSON: a tree of nodes and its signal connections. A node can be an `instance` of another scene |
| `scripts/*.c` | each with one `SCRIPT(Name)`; all are built |
| `assets/` | PNG and WAV |

Nodes: Node, Node2D, Sprite2D, AnimatedSprite2D, TileMap, Camera2D, CanvasLayer, Label, ColorRect, CharacterBody2D,
StaticBody2D, Area2D, Timer, AudioPlayer, Parallax2D, ProgressBar, CPUParticles2D. Their properties are in `saturnadot_tools/nodes.py`.

A CharacterBody2D, a StaticBody2D and an Area2D each have their box in them: there is no CollisionShape2D to add.

**Groups** are tags: write them in a node's **groups** in the inspector, with commas between them (`enemy, boss`).
An Area2D in a group is a way to mark a place that only some scripts look for, such as where enemies turn around.

A sprite's **rotation** (degrees, the way the clock goes) and **scale** (1 is its own size) are about the node's position, and change
the picture alone: not the nodes under it, nor any box. The VDP1 turns it, so it takes one picture in memory for every angle, and
two or three times the processor's time of a sprite as it is, which is little. Small pixel art looks rough at some angles: for a few turns, frames
drawn by hand look better.

To use a part of a scene again, right-click its node in the **Scene tree** and choose **Save as scene...**: it goes to a scene
file of its own with all that is under it, and an instance of it takes its place. To change that scene, click the
clapperboard beside the instance in the tree, or **Open scene** in the inspector or the right-click menu.

## A script

```c
#include "project.h"            /* the engine, your ACTION_*, SIGNAL_* and scene_*, and the other scripts' functions */

SIGNAL(died);                   /* a signal of its own: SIGNAL_DIED */

SCRIPT(Player)                  /* the data that each node with this script has: me */
{
	EXPORT(fx, speed, 2);   /* in the inspector; an int, an fx, a bool, a float or a String */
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
| `@export var n: int`, `b: bool` | `EXPORT(int, n, 3);`, `EXPORT(bool, b, true);` |
| `@export var title = "HELLO"` | `EXPORT(String, title, "HELLO");` A text to read: `label_set_text($("Title"), "%s", me->title)` |
| `@export var waves: Array[int] = [5, 8]` | `EXPORT(int, waves[3], {5, 8});` Of any type, with a fixed size, up to 64. What has no value is 0. `me->waves[i]` |
| `@export var target: Node2D` | `EXPORT(Node *, target, NULL);` Choose it in the inspector, or drag it there from the **Scene tree**. It is NULL if none is chosen, and once it is freed |
| `@export_file var next_scene` | `EXPORT(ScenePath, next_scene, "scenes/level.scene");` Its path, chosen in the inspector from the project's scenes, or dragged there from the **Scenes** tab |
| `speed` | `me->speed` |
| `$Sprite`, `get_node_or_null("../X")` | `$("Sprite")`, `get_node(self, "../X")` |
| `$JumpSound.play()` | `play("JumpSound")` |
| `scene.instantiate()` + `add_child` | `spawn(parent, &scene_coin, x, y)` |
| `queue_free()`, `change_scene_to_packed` | `queue_free(self)`, `change_scene(&scene_level)` |
| `change_scene_to_file(next_scene)` | `change_scene_to_file(me->next_scene)`, or with the path: `change_scene_to_file("scenes/level.scene")` |
| `died.emit()`, `connect` | `emit(SIGNAL_DIED)`, `signal_connect(...)` |
| `await get_tree().create_timer(2).timeout` | `after(self, 120, function)` |
| `move_and_slide()`, `is_on_floor()` | `move_and_slide(self)`, `self->body.on_floor` |
| `test_move(transform, motion)` | `test_move(self, x, y)` |
| `$CollisionShape2D.shape.size.y = 18` | `self->body.shape.height = 18` (and `x`, `y`, `width`; CharacterBody2D only) |
| `is_in_group("enemy")` | `is_in_group(node, GROUP_ENEMY)`, and `add_to_group`, `remove_from_group` |
| `area.get_overlapping_areas()` | `area->area.overlaps[i]` and `area->area.count`, or `area_touching(area, GROUP_ENEMY)`: the first of a group, or NULL |
| `$Sprite.rotation_degrees += 3` | `$("Sprite")->sprite.rotation += FX(3);` It is kept under a turn |
| `$Sprite.scale = Vector2(2, 2)` | `$("Sprite")->sprite.scale = FX(2);` One number, both ways |
| `$Bar.value = 5` | `progress_set_value($("Bar"), 5)` |
| `clamp`, `lerp`, `move_toward`, `sign` | the same names |

`me` works in any function that has a `Node *self`. A script's functions can be called from the others, as
`player_die(node)`, unless they are `static`. A signal calls a `void name(Node *self, Node *other)` of the script of the
node it is connected to; connecting one in the editor adds the function if it isn't there.

Numbers with a fraction are `fx`, 16.16 fixed point: `FX(1.5)`, `fx_mul(a, b)`. The SH-2 has no FPU, so `float` works but is slow:
prefer `fx`. To use an `EXPORT(float, ...)` with the engine, turn it into an `fx` once, in `_ready`: `fx_from_float(me->speed)`.
Velocities are in dots a frame, not a second.

## The Saturn's limits, checked by the build where it can

- 256 nodes alive, 4 TileMaps in a scene (a VDP2 plane each).
- TileMaps are always under the sprites, or over all of them with `front`; `z_index` orders the rest.
- A sprite's frame is a multiple of 8 wide. 15 colours or fewer is cheapest; 4 textures of 16-255 at once.
- 1 MB of main memory for the program, every scene's pictures and the tile maps, and another for every scene's sounds.
  The build says so when a game doesn't fit, and what is the largest.
- 428 KB of sprites loaded at once. They load at first use and are freed at `change_scene`.
- An Area2D tracks 8 things at once.

## License

[MIT](LICENSE). Turtlo's tiles and backgrounds have authors and licenses of their own, in its
[CREDITS.md](demos/turtlo/CREDITS.md). Janus is a separate download with its own licenses, listed in its `LICENSES.md`.
