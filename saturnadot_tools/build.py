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
saturn_add_disc({name} SOURCES {sources} LIBRARIES game2d IP_TITLE "{title}"{tracks})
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


def run(command, log):
    done = subprocess.run([str(c) for c in command], env=environment(), text=True, errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines = done.stdout.splitlines()
    if done.returncode != 0:
        for line in lines:
            log(line)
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
    text = (SATURN if target == "saturn" else HOST).format(
        name=name, title=disc_title(project), janus=JANUS_SOURCE.as_posix(),
        sources=" ".join(map(quote, sources)), tracks=tracks)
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
    run([shutil.which("cmake", path=environment()["PATH"]) or "cmake", "--build", output], log)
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
