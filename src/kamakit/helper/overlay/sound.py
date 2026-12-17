"""The Archmonster alert: a short rising bell chime (A5, C#6, E6, then A6), made in memory at first use, so the program carries
no sound file and does not depend on the Windows sound scheme (MessageBeep is silent when the player turned system sounds off)."""

import io
import math
import struct
import threading
import wave

RATE = 22050
NOTES = ((0.00, 880.00), (0.11, 1108.73), (0.22, 1318.51), (0.33, 1760.00))   # start (s), pitch (Hz)
LENGTH = 1.2      # seconds, with the last note's ring
VOLUME = 0.30     # of full scale: noticeable over the game's music, not startling

_wav: bytes | None = None


def chime_wav() -> bytes:
    """The chime as a 16-bit mono WAV file. Each note is a bell: a sine and a softer octave, a 5 ms rise and an exponential fade."""
    global _wav
    if _wav is None:
        n = int(RATE * LENGTH)
        samples = [0.0] * n
        for start, hz in NOTES:
            first = int(start * RATE)
            for i in range(n - first):
                t = i / RATE
                envelope = min(1.0, t / 0.005) * math.exp(-t * 4.5)
                samples[first + i] += envelope * (math.sin(2 * math.pi * hz * t) + 0.35 * math.sin(4 * math.pi * hz * t) * math.exp(-t * 6))
        peak = max(abs(s) for s in samples) or 1.0
        frames = struct.pack(f"<{n}h", *(int(s / peak * VOLUME * 32767) for s in samples))
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(frames)
        _wav = out.getvalue()
    return _wav


def play_archmonster_alert() -> None:
    """Play the chime without blocking the overlay (PlaySound cannot play memory asynchronously, so it gets its own thread)."""
    def play():
        try:
            import winsound
            winsound.PlaySound(chime_wav(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        except (ImportError, RuntimeError):
            pass
    threading.Thread(target=play, name="archmonster-alert", daemon=True).start()
