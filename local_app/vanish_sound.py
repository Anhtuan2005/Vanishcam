"""Preload an effect's MP3 and play it without blocking video frames."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


SOUND_PATH = Path(__file__).resolve().parent / "assets" / "vanish.MP3"
TELEPORT_SOUND_PATH = Path(__file__).resolve().parent / "assets" / "goku-teleport-sound.mp3"
SPIDER_SOUND_PATH = Path(__file__).resolve().parent / "assets" / "spider-web-thwip.mp3"
MYSTIC_PORTAL_SOUND_PATH = Path(__file__).resolve().parent / "assets" / "mystic-portal.wav"
MYSTIC_CLOAK_SOUND_PATH = SOUND_PATH.parent / "mystic-cloak.wav"
MYSTIC_PULL_SOUND_PATH = SOUND_PATH.parent / "mystic-pull.wav"


class VanishSound:
    def __init__(self, path: Path = SOUND_PATH, *, trim_leading: bool = False):
        if not path.is_file():
            raise RuntimeError(f"Effect audio not found: {path}")
        self.path = path
        self.trimmed_ms = 0.

        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        self.process = None
        self.ffplay = None
        try:
            from pygame import mixer
        except ImportError:
            self.ffplay = shutil.which("ffplay")
            if self.ffplay is None:
                raise RuntimeError("Install pygame or ffplay to play effect audio.")
            return

        self.mixer = mixer
        self.owns_mixer = mixer.get_init() is None
        try:
            if self.owns_mixer:
                mixer.init(frequency=44100, size=-16, channels=2, buffer=256)
            self.sound = mixer.Sound(str(path))  # Decode once, before opening the webcam.
            if trim_leading:
                # Keep the supplied MP3 unchanged. Remove its quiet lead-in only
                # from the decoded RAM copy, preserving 10 ms before the attack.
                from pygame import sndarray
                import numpy as np
                samples = sndarray.array(self.sound)
                level = np.abs(samples.astype(np.float32))
                if level.ndim > 1:
                    level = level.max(axis=1)
                audible = np.flatnonzero(level > max(32., float(level.max())*.003))
                if audible.size:
                    frequency = mixer.get_init()[0]
                    start = max(0, int(audible[0])-round(frequency*.01))
                    if start:
                        self.sound = sndarray.make_sound(samples[start:].copy())
                        self.trimmed_ms = start/frequency*1000
        except Exception as error:
            if self.owns_mixer:
                mixer.quit()
            raise RuntimeError(f"Unable to open effect audio ({path.name}): {error}") from error

    def play(self) -> None:
        if self.ffplay is not None:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
            try:
                self.process = subprocess.Popen(
                    [self.ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet",
                     "-i", str(self.path)],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as error:
                raise RuntimeError(f"Unable to start effect audio: {error}") from error
            return
        self.sound.stop()
        if self.sound.play() is None:
            raise RuntimeError("Unable to start effect audio: no free channel.")

    def close(self) -> None:
        self.stop()
        if self.ffplay is not None:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
            return
        if self.owns_mixer:
            self.mixer.quit()
            self.owns_mixer = False

    def stop(self) -> None:
        if self.ffplay is not None:
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
        elif self.mixer.get_init() is not None:
            self.sound.stop()

    def fadeout(self, milliseconds=120):
        if self.ffplay is not None:
            self.stop()
        elif self.mixer.get_init() is not None:
            self.sound.fadeout(milliseconds)


class MysticSounds:
    """Preloaded event cues cut from the user's portal reference video."""
    def __init__(self):
        self.cues = {}
        try:
            for name, path in (("cloak", MYSTIC_CLOAK_SOUND_PATH), ("portal", MYSTIC_PORTAL_SOUND_PATH),
                               ("pull", MYSTIC_PULL_SOUND_PATH)):
                self.cues[name] = VanishSound(path)
        except Exception:
            self.close()
            raise

    def play(self, cue="portal"):
        self.stop()
        self.cues[cue].play()

    def stop(self):
        for sound in self.cues.values():
            sound.stop()

    def fadeout(self, milliseconds=120):
        for sound in self.cues.values():
            sound.fadeout(milliseconds)

    def close(self):
        for sound in reversed(list(self.cues.values())):
            sound.close()
        self.cues.clear()
