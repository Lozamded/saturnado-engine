#!/usr/bin/env python3
"""Saturnado: a Godot-inspired 2D engine for the Sega Saturn."""
import argparse
import json
import sys
from pathlib import Path

from saturnado_tools import build
from saturnado_tools.project import PROJECT_FILE, Project, ProjectError


def new(folder):
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise ProjectError(f"{folder}: not empty")
    name = "".join(c if c.isalnum() and c.isascii() else "_" for c in folder.name).lower() or "game"
    name = "_" + name if name[0].isdigit() else name
    for sub in ("scenes", "scripts", "assets"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    (folder / PROJECT_FILE).write_text(json.dumps({
        "name": name, "title": folder.name, "main_scene": "scenes/main.scene", "background": [2, 3, 12],
        "input": {"left": ["LEFT"], "right": ["RIGHT"], "up": ["UP"], "down": ["DOWN"], "jump": ["A", "B", "C"]},
    }, indent=2) + "\n")
    (folder / ".gitignore").write_text("build/\n")
    (folder / "scenes/main.scene").write_text(json.dumps({"root": {
        "name": "Main", "type": "Node2D", "children": [
            {"name": "Hello", "type": "Label", "props": {"x": 100, "y": 104, "text": "HELLO, SATURN"}}]}},
        indent=2) + "\n")
    print(f"{folder}: a new project")


def main():
    parser = argparse.ArgumentParser(prog="saturnado", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("new", "makes a project"), ("build", "builds the Saturn disc"),
                       ("run", "builds the disc and plays it in the emulator"),
                       ("sim", "plays the logic on the PC and prints the last frame's draw calls"),
                       ("edit", "opens the editor")):
        command = commands.add_parser(name, help=text)
        command.add_argument("project", nargs="?" if name != "new" else None, default=".")
        if name == "sim":
            command.add_argument("--frames", type=int, default=60)
            command.add_argument("--input", type=Path, help="lines of <frame> <player> <buttons>")
            command.add_argument("--png", type=Path, help="draws the last frame there")
    args = parser.parse_args()
    if args.command == "new":
        new(args.project)
    elif args.command == "edit":
        from saturnado_tools import editor
        return editor.main(args.project)
    else:
        project = Project(args.project)
        if args.command == "sim":
            program = build.build(project, "host")
            lines = build.simulate(program, args.frames, args.input.read_text() if args.input else "")
            ends = [i for i, line in enumerate(lines) if line.startswith("endFrame")]
            if args.png:
                from saturnado_tools import preview
                preview.frame_image(project, lines, args.frames).resize((960, 672), 0).save(args.png)
            print("\n".join(lines[ends[-2] + 1 if len(ends) > 1 else 0:]))
        else:
            cue = build.build(project, "saturn")
            print(cue)
            if args.command == "run":
                return build.play(project, cue).wait()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ProjectError as e:
        sys.exit(f"error: {e}")
