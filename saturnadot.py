#!/usr/bin/env python3
"""Saturnadot: a Godot-inspired 2D engine for the Sega Saturn."""
import argparse
import sys
from pathlib import Path

from saturnadot_tools import build
from saturnadot_tools.project import PROJECT_FILE, Project, ProjectError, new_project


def main():
    parser = argparse.ArgumentParser(prog="saturnadot", description=__doc__)
    commands = parser.add_subparsers(dest="command")
    for name, text in (("new", "makes a project"), ("build", "builds the Saturn disc"),
                       ("run", "builds the disc and plays it in the emulator"),
                       ("sim", "plays the logic on the PC and prints the last frame's draw calls"),
                       ("edit", "opens the editor; with no project, the project manager")):
        command = commands.add_parser(name, help=text)
        command.add_argument("project", nargs="?" if name != "new" else None, default=None if name == "edit" else ".")
        if name == "sim":
            command.add_argument("--frames", type=int, default=60)
            command.add_argument("--input", type=Path, help="lines of <frame> <player> <buttons>")
            command.add_argument("--png", type=Path, help="draws the last frame there")
    args = parser.parse_args()
    if args.command == "new":
        new_project(args.project)
        print(f"{args.project}: a new project")
    elif args.command in ("edit", None):    # with no command, the project manager
        from saturnadot_tools import manager
        folder = getattr(args, "project", None)
        if folder is None and args.command == "edit" and Path(PROJECT_FILE).is_file():
            folder = "."
        return manager.main(folder)
    else:
        project = Project(args.project)
        if args.command == "sim":
            program = build.build(project, "host")
            lines = build.simulate(program, args.frames, args.input.read_text() if args.input else "")
            ends = [i for i, line in enumerate(lines) if line.startswith("endFrame")]
            if args.png:
                from saturnadot_tools import preview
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
