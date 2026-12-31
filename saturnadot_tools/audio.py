"""What the editor and the build both need of sound files: FFmpeg, and what a file is. No Qt here: a build may have none."""
import shutil
import struct
import subprocess
import wave

from .project import ProjectError

TRACK_RATE = 44100
TRACK_LEAST = 4     # seconds: a CD's tracks are no shorter


def ffmpeg(*options, data=None):
    program = shutil.which("ffmpeg")
    if program is None:
        raise ProjectError("FFmpeg converts the sounds, and it isn't installed. On Debian and Ubuntu: sudo apt install ffmpeg")
    done = subprocess.run([program, "-v", "error", "-nostdin" if data is None else "-y", *map(str, options)], input=data,
                          capture_output=True)
    if done.returncode:
        raise ProjectError(done.stderr.decode(errors="replace").strip()[-600:] or "FFmpeg failed")
    return done.stdout


def is_ogg(path):
    return str(path).lower().endswith(".ogg")


def ogg_seconds(path):
    """How long an OGG is, from its last page, or 0 if it can't be told."""
    with open(path, "rb") as file:
        head = file.read(4096)
        file.seek(0, 2)
        file.seek(max(0, file.tell() - (1 << 17)))      # a page has 64 KB at most
        tail = file.read()
    page, vorbis = tail.rfind(b"OggS"), head.find(b"\x01vorbis")
    if page < 0 or len(tail) < page + 14:
        return 0
    if vorbis >= 0 and len(head) >= vorbis + 16:
        rate = struct.unpack_from("<I", head, vorbis + 12)[0]
    else:
        rate = 48000 if b"OpusHead" in head else 0
    return max(0, struct.unpack_from("<q", tail, page + 6)[0]) / rate if rate else 0


def is_track(sound):
    """Whether an open WAV can be a track of the disc: music."""
    return (sound.getnchannels() == 2 and sound.getsampwidth() == 2 and sound.getframerate() == TRACK_RATE and
            sound.getnframes() >= TRACK_LEAST * TRACK_RATE)


def is_music(path):
    """Whether a file of a project goes on the disc as a track. An OGG always does: the build takes it back to a WAV's samples."""
    try:
        if is_ogg(path):
            return ogg_seconds(path) >= TRACK_LEAST
        with wave.open(str(path)) as sound:
            return is_track(sound)
    except (OSError, EOFError, wave.Error):
        return False
