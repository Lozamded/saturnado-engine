"""Builds a project: a disc for the Saturn, or its logic for the PC."""
import array
import os
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

from .audio import TRACK_RATE, ffmpeg, is_ogg
from .compiler import Compiler, write_if_changed
from .project import ProjectError, plain_text

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
JANUS = Path(os.environ.get("SATURNADOT_JANUS", ROOT / ".tools/janus"))
# The PC's side of libgame2d isn't in the 0.1.0 package: it is taken from saturn-fullset's sources.
JANUS_SOURCE = Path(os.environ.get("SATURNADOT_JANUS_SOURCE", ROOT.parent / "saturn-fullset"))

SATURN = """cmake_minimum_required(VERSION 3.21)
project({name} LANGUAGES C CXX ASM)
find_package(Janus 0.1 REQUIRED)
saturn_add_disc({name} SOURCES {sources} LIBRARIES game2d IP_TITLE "{title}"{tracks}{low})
"""
HOST = """cmake_minimum_required(VERSION 3.21)
project({name} LANGUAGES C)
set(SATURN_HOST_DIR "{janus}/sdk/host")
set(SATURN_HOST_JANUS_DIR "{janus}/sdk/janus")
include("{janus}/sdk/cmake/saturn_host.cmake")
saturn_add_host({name} SOURCES {sources} LIBRARIES game2d)
target_compile_options({name} PRIVATE -g -fsanitize=address,undefined -fno-sanitize-recover=undefined)
target_link_options({name} PRIVATE -fsanitize=address,undefined)
"""


def work_folder(project, target):
    """The build's own files. No project's name has a hyphen, so this is never a disc's folder."""
    return project.folder / "build/work-files" / target


def disc_folder(project):
    """The finished disc alone, to be copied whole to a SAROO's card."""
    return project.folder / "build" / project.name


def copy_disc(project, cue):
    """All in one folder: the cue names the tracks of music with no folder, as some emulators want."""
    folder = disc_folder(project)
    folder.mkdir(parents=True, exist_ok=True)
    text, names = cue.read_text(), set()
    for path in re.findall(r'^\s*FILE "([^"]+)"', text, re.M):
        name = Path(path).name if path.endswith(".iso") else f"{project.name}-{Path(path).name}"
        shutil.copyfile(cue.parent / path, folder / name)
        text = text.replace(f'"{path}"', f'"{name}"')
        names.add(name)
    for old in folder.glob(f"{project.name}-[0-9][0-9].bin"):       # the tracks of a build that had more
        if old.name not in names:
            old.unlink()
    (folder / cue.name).write_text(text)
    return folder / cue.name


def track_write(path, raw):
    """A track's samples alone, for satdisc. Written once: they are large."""
    if raw.exists() and raw.stat().st_mtime_ns == path.stat().st_mtime_ns:
        return raw
    if is_ogg(path):
        data = ffmpeg("-i", path, "-vn", "-ac", 2, "-ar", TRACK_RATE, "-f", "s16le", "-")
    else:
        with wave.open(str(path)) as sound:
            samples = array.array("h", sound.readframes(sound.getnframes()))
        if sys.byteorder == "big":
            samples.byteswap()
        data = samples.tobytes()
    raw.write_bytes(data)
    os.utime(raw, ns=(path.stat().st_mtime_ns,) * 2)
    return raw


def moved(output):
    """CMake refuses a build folder made at another path: one from before the project was moved or renamed."""
    cache = output / "CMakeCache.txt"
    if not cache.exists():
        return False
    made = re.search(r"^CMAKE_HOME_DIRECTORY:INTERNAL=(.*)$", cache.read_text(errors="replace"), re.M)
    tools = re.search(r"^SATURN_HOST_TOOLS:\w+=(.*)$", cache.read_text(errors="replace"), re.M)
    return (not made or Path(made[1]) != output.parent.resolve()
            or bool(tools) and Path(tools[1]) != JANUS / "bin")


def disc_title(project):
    """The title for the disc's header: ASCII, and nothing that CMake or the assembler would read as its own."""
    text = re.sub(r"[^A-Za-z0-9 .,:!?&'()+*/_-]", "", plain_text(str(project.settings.get("title") or project.name)))
    return text.strip()[:112] or project.name


def environment():
    env = dict(os.environ)
    # Beside Python: where pip puts cmake and ninja in a virtual environment.
    env["PATH"] = os.pathsep.join([str(ROOT / ".tools/bin"), str(JANUS / "bin"), str(Path(sys.executable).parent),
                                   env.get("PATH", "")])
    return env


MAIN_RAM_END = 0x06100000
# What a game takes of main RAM as it runs, besides its scene's tile maps: libgame2d's 108 KB (game2d.h), and a little for
# the scripts' and the particles' own.
RUNNING_RAM = 116 * 1024


class NoRoom(Exception):
    """The linker's. sounds: what didn't fit is low work RAM's, where only the sounds are."""

    def __init__(self, sounds):
        super().__init__()
        self.sounds = sounds


def largest(sizes):
    """ "340 KB: a 200, b 140": (bytes, name) pairs, the largest first."""
    sizes = sorted(((size // 1024, name) for size, name in sizes), reverse=True)
    return f"{sum(size for size, _ in sizes)} KB: " + ", ".join(f"{name} {size}" for size, name in sizes[:6])


def sounds_no_room(project, compiler):
    sizes = [((project.folder / path).stat().st_size, Path(path).name) for path in compiler.sounds]
    return ("The game's sounds don't fit in the 1 MB the Saturn has for them. They take " + largest(sizes)
            + ". Choose the largest in Assets, and with Import > Convert the sound chosen make it Music, which is played from "
            "the disc and takes none (4 seconds or more, one at a time), cut it, or give it a smaller quality.")


def main_no_room(compiler):
    text = "The game doesn't fit in the Saturn's main memory, 1 MB for the program, its pictures and its tile maps."
    if compiler.texture_info:
        text += (" The pictures take " + largest([(t["bytes"], Path(t["path"]).name) for t in compiler.texture_info])
                 + ". Fewer frames, smaller pictures or 16 colours instead of 256 make room.")
    return text


def room_check(compiler, linker_map):
    """Linked isn't enough: a scene whose tile maps don't fit in what the program leaves stops the game as it loads."""
    end = int(re.search(r"^\s*0x([0-9a-f]+)\s+___end = ", linker_map, re.M)[1], 16)
    path, cells = max(compiler.map_cells.items(), key=lambda item: item[1])
    short = RUNNING_RAM + 4 * cells - (MAIN_RAM_END - end)
    if short > 0:
        raise ProjectError(f"{main_no_room(compiler)} {path} needs {short // 1024 + 1} KB more to load.")


def run(command, log):
    done = subprocess.run([str(c) for c in command], env=environment(), text=True, errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = done.stdout.splitlines()
    if done.returncode != 0:
        for line in lines:
            log(line)
        if any("runs past high work RAM" in line for line in lines):
            raise NoRoom(sounds=False)
        if any("region `lwram' overflowed" in line for line in lines):
            raise NoRoom(sounds=True)
        raise ProjectError(f"{Path(str(command[0])).name} failed")
    for line in lines:
        if "warning:" in line and "lto-wrapper" not in line:
            log(line)


def build(project, target, log=print):
    """target: "saturn", whose disc's .cue it returns, or "host", whose program it returns."""
    name = project.name
    folder = work_folder(project, target)
    generated = folder / "gen"
    compiler = Compiler(project, generated)
    compiler.compile()
    for line in compiler.report():
        log(line)

    def quote(path):
        return '"' + Path(path).as_posix() + '"'

    sources = [RUNTIME / "saturnadot.c", *compiler.sources]
    tracks = ""
    if target == "saturn" and compiler.music:
        tracks = " AUDIO_TRACKS " + " ".join(quote(track_write(project.folder / path, generated / f"track{track}_{Path(path).stem}.raw"))
                                             for path, track in compiler.music.items())
    # The sounds go in low work RAM, the Saturn's other MB: slower, but they are only copied from it to the sound memory.
    low = " LOW_WORK_RAM LOW_WORK_RAM_SECTIONS .rodata.snd[0-9]*" if target == "saturn" and compiler.sounds else ""
    text = (SATURN if target == "saturn" else HOST).format(
        name=name, title=disc_title(project), janus=JANUS_SOURCE.as_posix(),
        sources=" ".join(map(quote, sources)), tracks=tracks, low=low)
    text += f"target_include_directories({name} PRIVATE {quote(RUNTIME)} {quote(generated)})\n"
    text += f"target_compile_options({name} PRIVATE -Wall -Wextra)\n"
    if compiler.music:
        text += f"target_compile_definitions({name} PRIVATE SATURNADOT_MUSIC)\n"
    if compiler.sounds or compiler.music:
        text += f"target_compile_definitions({name} PRIVATE SATURNADOT_SOUND)\n"
        if target == "saturn":
            text += f"saturn_add_sound_driver({name})\n"
    for path, options, symbol in compiler.assets:
        text += f"saturn_add_asset({name} {quote(path)} {options} NAME {symbol})\n"

    folder.mkdir(parents=True, exist_ok=True)
    write_if_changed(folder / "CMakeLists.txt", text)
    output = folder / "build"
    if moved(output):
        shutil.rmtree(output)
    if not (output / "build.ninja").exists():
        configure = ["cmake", "-S", folder, "-B", output, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                     f"-DSATURN_HOST_TOOLS={JANUS / 'bin'}"]
        if target == "saturn":
            configure += [f"--toolchain={JANUS / 'share/janus/cmake/sh2eb-elf.cmake'}",
                          f"-DJanus_DIR={JANUS / 'share/janus/cmake'}"]
        run([shutil.which("cmake", path=environment()["PATH"]) or "cmake", *configure[1:]], log)
    try:
        run([shutil.which("cmake", path=environment()["PATH"]) or "cmake", "--build", output], log)
    except NoRoom as what:
        raise ProjectError(sounds_no_room(project, compiler) if what.sounds else main_no_room(compiler)) from None
    if target == "saturn":
        room_check(compiler, (output / f"{name}.map").read_text(errors="replace"))
    result = output / (f"{name}.cue" if target == "saturn" else name)
    if not result.exists():
        raise ProjectError(f"the build left no {result}")
    return copy_disc(project, result) if target == "saturn" else result


def simulate(program, frames, inputs="", trace=None):
    """Plays the PC build with no window; returns the trace's lines: every draw call of every frame."""
    folder = Path(program).parent
    trace = Path(trace or folder / "trace.txt")
    pads = folder / "input.txt"
    pads.write_text(inputs)
    done = subprocess.run([program, "--frames", str(frames), "--input", pads, "--trace", trace],
                          text=True, capture_output=True)
    if done.returncode != 0:
        raise ProjectError(f"the game stopped ({done.returncode}): {done.stderr.strip()[-3000:]}")
    return trace.read_text().splitlines()


def play(project, cue):
    """Opens the disc in chevoz's window. It needs a BIOS of the user's."""
    bios = os.environ.get("SATURNADOT_BIOS") or project.settings.get("bios") or default_bios()
    if not bios or not Path(bios).expanduser().is_file():
        raise ProjectError("the emulator needs a Saturn BIOS dumped from your console: put it at "
                           f"{ROOT / 'bios/saturn_bios.bin'}, or name it in SATURNADOT_BIOS")
    config = project.folder / "build/work-files/emulator.ini"
    config.write_text(f"[bios]\ndefault = {Path(bios).expanduser().resolve()}\n")
    return subprocess.Popen([JANUS / "bin/janus", "run", "--window", "--config", config, "--disc", cue],
                            env=environment(), cwd=project.folder)


def default_bios():
    path = ROOT / "bios/saturn_bios.bin"
    return path if path.is_file() else None
