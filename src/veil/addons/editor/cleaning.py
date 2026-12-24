# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cleans a sound and changes how it sounds. Videos and sound share this, so both do exactly the same.

A sound comes as one file without compression. Loudness and fades need to know the whole sound, so they
are measured here and become filters for the last step, in which the result is encoded.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from veil.addons.editor.sound_recipe import BANDS, LOUDNESS, Look
from veil.core.jobs import Job
from veil.core.media.listening import Listening

LOSSLESS = ["-c:a", "pcm_s24le"]
_WIDTH = 1.1  # Of a band. The page uses the same formula, see sound-desk.js.
Tell = Callable[[float], None]


def drop(job: Job, path: Path) -> None:
    """Delete a file of the work that is not needed any more."""
    size = path.stat().st_size
    path.unlink()
    job.forget_bytes(size)


def tempo(speed: float) -> list[str]:
    """Change the speed without changing how high voices sound. One filter does half or double at most."""
    steps = []
    while speed > 2.0 or speed < 0.5:
        step = 2.0 if speed > 2.0 else 0.5
        steps.append(f"atempo={step}")
        speed /= step
    return [*steps, f"atempo={speed:.6f}"] if speed != 1 else steps


def _speed(look: Look, rate: int) -> list[str]:
    if look.tape and look.speed != 1:
        return [f"asetrate={round(rate * look.speed)}", f"aresample={rate}"]
    return tempo(look.speed)


def _filter(look: Look) -> list[str]:
    """Take away what lies below the voice."""
    steps = [f"highpass=f={look.low}:poles=2"] * 2 if look.low else []
    if look.hum:
        steps += [f"bandreject=f={look.hum * times}:width_type=q:w=12" for times in (1, 2, 3, 4)]
    return steps


def _clean(look: Look, quiet: float | None, rate: int) -> list[str]:
    """Everything that does not need to know the whole sound. ``quiet`` is how loud the noise alone is."""
    steps = _filter(look)
    if quiet is not None:
        # The filter misses noise that is louder than its floor, and eats quiet voices if that is too high.
        steps.append(f"afftdn=nr={3 + look.noise * 0.27:.1f}:nf={max(-80.0, min(quiet + 5, -28.0)):.1f}")
    if look.high:
        steps += [f"lowpass=f={look.high}:poles=2"] * 2
    steps += [
        f"equalizer=f={band}:width_type=q:w={_WIDTH}:g={gain:.1f}"
        for band, gain in zip(BANDS, look.bands, strict=True)
        if gain and band < rate / 2
    ]
    return [*steps, *_speed(look, rate)]


def _finish(look: Look, length: float, measured: Mapping[str, float] | None, rate: int) -> list[str]:
    """Loudness, volume and fades, in this order."""
    steps = []
    if measured is not None:
        said = ":".join(
            f"measured_{name}={measured[f'input_{key}']:.2f}"
            for name, key in (("I", "i"), ("TP", "tp"), ("LRA", "lra"), ("thresh", "thresh"))
        )
        steps += [f"loudnorm=I={LOUDNESS[look.loudness]:.1f}:TP=-1.5:LRA=11:{said}:offset={measured['target_offset']:.2f}:linear=true",
                  f"aresample={rate}"]  # fmt: skip
    if look.gain:
        steps.append(f"volume={look.gain:.1f}dB")
    if look.gain > 0 or any(gain > 0 for gain in look.bands):
        steps.append("alimiter=limit=0.95:level=disabled")
    if look.fade_in:
        steps.append(f"afade=t=in:d={min(look.fade_in, length):.2f}")
    if look.fade_out:
        fade = min(look.fade_out, length)
        steps.append(f"afade=t=out:st={max(0.0, length - fade):.3f}:d={fade:.2f}")
    return steps


def improve(ffmpeg: Listening, job: Job, sound: Path, look: Look, rate: int, length: float, tell: Tell
            ) -> tuple[Path, float, list[str]]:  # fmt: skip
    """Clean ``sound``, a file of the work, which is replaced. ``length`` is about how long the result gets.

    Return the clean file, its length, and the filters for the last step.
    """
    quiet = ffmpeg.quiet_level(job, sound, _filter(look)) if look.noise else None
    if steps := _clean(look, quiet, rate):
        clean = sound.with_name("clean.mkv")
        ffmpeg.write(job, sound, clean, ["-map", "0:a:0", "-af", ",".join(steps), "-ar", str(rate), *LOSSLESS],
                     duration=length, tell=lambda now: tell(now * 0.4))  # fmt: skip
        drop(job, sound)
        sound = clean
    length = ffmpeg.look_at(sound, job).duration
    measured = None
    if look.loudness != "off":
        measured = ffmpeg.loudness(job, sound, LOUDNESS[look.loudness], lambda now: tell(0.4 + now * 0.6))
    return sound, length, _finish(look, length, measured, rate)
