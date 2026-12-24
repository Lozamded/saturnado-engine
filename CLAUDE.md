# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Saturnado is a Godot-inspired 2D engine for the Sega Saturn: a C runtime on Janus's libgame2d, a Python scene compiler,
and a PySide6 desktop editor. `README.md` has the setup, the project format and the scripting API.

## Commands

Run from this folder. Use `.venv/bin/python` if the system Python has no PySide6 or Pillow.

```
python3 saturnado.py                                    # project manager, then the editor
python3 saturnado.py build demo                         # disc in demo/build/moonrun/
python3 saturnado.py run demo                           # builds and plays it; needs a Saturn BIOS
python3 saturnado.py sim demo --frames 90 --png frame.png   # logic on the PC; prints the last frame's draw calls
python3 saturnado.py sim demo --frames 400 --input pads.txt # lines of "<frame> <player> <buttons>": "20 1 RIGHT+A", "44 1 -"

python3 -m unittest discover -s tests                   # everything, about 20 seconds
python3 -m unittest tests.test_saturnado                # compiler, runtime and disc
python3 -m unittest tests.test_editor                   # editor and project manager, with no screen
python3 -m unittest tests.test_saturnado.Scripts.test_helpers   # one test
```

The two test modules don't share build folders, so they can run at the same time. There is no linter; script and runtime
C is built with `-Wall -Wextra`, and tests fail on warnings.

The build needs the Janus 0.1.0 package in `.tools/janus` (or `SATURNADO_JANUS`). `sim` and most tests also need the
Janus sources in `../saturn-fullset` (or `SATURNADO_JANUS_SOURCE`), because the package lacks the PC side of libgame2d.
`SATURNADO_BIOS` names the BIOS.

## Architecture

**From project to program.** `Project` (`project.py`) loads the settings and reads each script with regular expressions
into a `ScriptInfo` (its name, exports, signals, callbacks, functions); `expand()` flattens instanced scenes. `Compiler`
(`compiler.py`) validates against the Saturn's limits and writes C: `project.h` (`ACTION_*`, `SIGNAL_*`, `scene_*`),
`project.c` (const tables of nodes, connections and assets, and `main`), and one `script_<Name>.c` per script. `build.py`
writes a `CMakeLists.txt` and builds one of two targets from the same sources: `saturn` (the disc) or `host` (a PC program
with address and undefined-behaviour sanitizers). All of it goes in `<project>/build/work-files/<target>/`, with the
generated C in `gen/`.

**Scripts are `#include`d by their generated wrapper, not compiled directly.** The wrapper defines `me`, renames
`_ready`/`_process`/`_exit_tree` to `<Name>_ready` and so on, and declares the other scripts' non-static functions. So a
script's syntax is limited to what `ScriptInfo`'s regular expressions can read, and new script features usually need
changes in `project.py`, `compiler.py` and `saturnado.h` together.

**Runtime** (`runtime/saturnado.c`). A static pool of nodes; only script state is allocated. Each frame: a pending
`change_scene`, then `after()` calls, `_process` (parent before children), Area2D overlaps, queued frees, drawing.
`_ready` runs children first. Textures load at first use and are all freed at `change_scene`. Drawing collects the
visible nodes sorted by `z_index`; TileMaps are VDP2 planes, outside that order.

**Testing by trace.** The host program writes every libgame2d call to a trace. Tests assert on its lines, and
`preview.py` draws a frame from it, using the `saturnado ...` lines that the runtime's `NOTE` macro adds on the PC. The
preview is an approximation: the emulator and the console judge the picture.

**Editor.** `document.py` is an open scene with its selection and undo, with no Qt; `editor.py` is the window over it;
`manager.py` holds the project list and the `Session` that owns the one open window. The editor builds and runs through
the `saturnado.py` command line in a `QProcess`. A node stores only the properties that differ from the default or, in an
instance, from its base scene.

## What must be kept in step

- **Node types and properties:** `nodes.py` (`TYPES`, `C_TYPES`) drives both the compiler and the inspector. A new type
  also needs `Compiler._node`, the `NodeType` enum and its `*Def` struct in `saturnado.h`, its behaviour in
  `saturnado.c`, and drawing in the editor's `Viewport`.
- **The compiler writes `*Def` structs positionally**, so changing a struct's fields or their order means changing
  `Compiler._node` too.
- `nodes.SIGNALS` has the order of the `SIGNAL_*` enum, and `SIGNAL_USER` is in both places. `NODES_MAX` in `compiler.py`
  matches `SATURNADO_MAX_NODES`.
- `README.md` and `README.es.md` say the same things.

## Constraints

- No `float` at run time: the SH-2 has no FPU. Use `fx` (16.16); `FX()` is for constants only.
- The `NodeDef` tables are const and shared by every instance of a scene: what changes belongs in `Node`.
- Settled choices: libgame2d rather than Jo Engine, C scripts with Godot-style callbacks, and our own PySide6 editor.
- `../saturn-fullset` and `../joengine` are clones of other projects: keep engine work in this repository.
- The user makes the git commits.
