# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checks options for FFmpeg that somebody else wrote, such as an addon by other people.

FFmpeg can read and write files, open addresses and load settings from files, all through options or filters.
So nothing is forbidden here by name. Instead, only what is listed can be said at all: known options with
values of a known form, and known filters with known parameters. No value can contain a quote, a
backslash or a colon of its own.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from veil.core.amounts import is_number
from veil.core.errors import Problem
from veil.core.i18n import t

MAX_OPTIONS = 80
MAX_FILTERS = 60
MAX_INPUTS = 10
ENDINGS = (".mp4", ".webm", ".mkv", ".mov", ".m4a", ".mp3", ".ogg", ".opus", ".flac", ".wav", ".gif", ".jpg", ".png")  # fmt: skip
# Of graphics cards. Veil only hands them to addons that it tried here first.
HARDWARE = (
    "h264_nvenc", "hevc_nvenc", "av1_nvenc", "h264_qsv", "hevc_qsv", "av1_qsv", "h264_amf", "hevc_amf", "av1_amf",
    "h264_videotoolbox", "hevc_videotoolbox",
)  # fmt: skip
_PICTURES = (".jpg", ".png")

_RATE = r"\d{1,7}k?"
_NUMBER = r"\d{1,6}(\.\d{1,6})?"
_FLAGS = {"-an", "-vn", "-shortest"}
_OPTIONS = {
    "-c:v": rf"copy|libx264|libx265|libvpx-vp9|libaom-av1|libsvtav1|mjpeg|png|gif|{'|'.join(HARDWARE)}",
    "-c:a": r"copy|aac|libmp3lame|libopus|libvorbis|flac|pcm_s16le|pcm_s24le",
    "-aac_coder": r"fast|twoloop", "-b:v": _RATE, "-b:a": _RATE, "-maxrate": _RATE, "-bufsize": _RATE,
    "-crf": r"\d{1,2}", "-cq": r"\d{1,2}", "-global_quality": r"\d{1,3}", "-qp_i": r"\d{1,3}", "-qp_p": r"\d{1,3}", "-q:v": r"\d{1,2}", "-q:a": r"\d{1,2}", "-g": r"\d{1,4}", "-compression_level": r"\d{1,2}",
    "-preset": r"[a-z]{4,9}|\d{1,2}", "-tune": r"film|animation|grain|stillimage|fastdecode|zerolatency",
    "-profile:v": r"baseline|main|high|main10", "-pix_fmt": r"yuvj?4(20|22|44)p(10le)?|rgb24|rgba|pal8|gray",
    "-r": _NUMBER, "-ar": r"\d{4,6}", "-ac": r"[1-8]", "-frames:v": r"\d{1,6}", "-t": _NUMBER, "-ss": _NUMBER,
    "-loop": r"-1|\d{1,3}", "-row-mt": r"[01]", "-deadline": r"good|realtime|best", "-cpu-used": r"\d",
    "-movflags": r"\+faststart", "-map_metadata": r"-1", "-map": r"\d(:[va](:\d)?)?\??|\[[a-z][a-z0-9]{0,19}\]",
    "-metadata": r"(title|artist|album|comment|date|genre|track)=[^\x00-\x1f\x7f]{0,200}",
}  # fmt: skip
_CHAINS = {"-vf", "-af", "-filter_complex"}
# How many parameters may come without a name, and all names that are allowed. Whatever writes or reads files is missing.
_FILTERS: dict[str, tuple[int, str]] = {
    "scale": (2, "w h width height flags force_original_aspect_ratio force_divisible_by"),
    "crop": (4, "w h x y out_w out_h keep_aspect exact"), "pad": (5, "w h x y width height color aspect"),
    "fps": (1, "fps round"), "transpose": (1, "dir passthrough"), "hflip": (0, ""), "vflip": (0, ""),
    "rotate": (1, "angle a out_w ow out_h oh fillcolor c"), "setpts": (1, "expr"), "asetpts": (1, "expr"),
    "setsar": (1, "sar r ratio"), "setdar": (1, "dar r ratio"), "format": (1, "pix_fmts"),
    "eq": (2, "contrast brightness saturation gamma gamma_r gamma_g gamma_b"), "hue": (1, "h s b H"),
    "negate": (0, ""), "gblur": (1, "sigma steps"), "boxblur": (2, "luma_radius lr luma_power lp"),
    "unsharp": (3, "luma_msize_x lx luma_msize_y ly luma_amount la"), "vignette": (1, "angle a"),
    "fade": (0, "type t start_time st duration d color c alpha start_frame s nb_frames n"),
    "afade": (0, "type t start_time st duration d curve c"), "trim": (0, "start end duration"),
    "atrim": (0, "start end duration"), "concat": (0, "n v a"), "overlay": (2, "x y shortest eof_action"),
    "hstack": (1, "inputs shortest"), "vstack": (1, "inputs shortest"), "drawbox": (0, "x y w h width height color c thickness t"),
    "tile": (1, "layout nb_frames margin padding color"), "thumbnail": (1, "n"), "split": (1, "outputs"),
    "palettegen": (0, "max_colors stats_mode reserve_transparent"), "paletteuse": (0, "dither bayer_scale diff_mode"),
    "volume": (1, "volume"), "atempo": (1, "tempo"), "loudnorm": (0, "I i TP tp LRA lra linear"),
    "dynaudnorm": (0, "framelen f gausssize g peak p maxgain m"), "highpass": (1, "frequency f"),
    "lowpass": (1, "frequency f"), "bass": (1, "gain g frequency f"), "treble": (1, "gain g frequency f"),
    "equalizer": (0, "frequency f width_type t width w gain g"), "aresample": (1, ""), "asplit": (1, "outputs"),
    "aformat": (0, "sample_fmts f sample_rates r channel_layouts cl"), "pan": (1, ""),
    "amix": (0, "inputs duration dropout_transition normalize"), "adelay": (1, "delays all"),
    "showwavespic": (0, "size s split_channels colors scale"), "null": (0, ""), "anull": (0, ""),
}  # fmt: skip
_VALUE = re.compile(r"[A-Za-z0-9_.+*/()#|-]{1,200}")
_FILTER = re.compile(r"((?:\[[a-z0-9:]{1,20}\])*)([a-z0-9]+)(?:=([^\[\]]*))?((?:\[[a-z0-9]{1,20}\])*)")


def _refuse(what: str) -> Problem:
    return Problem(
        t("FFmpeg may not be used with “{what}” by addons. The guide lists what is possible.", what=what[:60])
    )


def _check_filter(text: str) -> None:
    found = _FILTER.fullmatch(text)
    known = _FILTERS.get(found[2]) if found else None
    if found is None or known is None:
        raise _refuse(text)
    most, names = known[0], known[1].split()
    unnamed = 0
    for at, parameter in enumerate(found[3].split(":") if found[3] is not None else []):
        name, equal, value = parameter.partition("=")
        if not equal:
            name, value = "", parameter
            unnamed += 1
        if not _VALUE.fullmatch(value) or (name and name not in names) or (not name and (at >= most or unnamed != at + 1)):  # fmt: skip
            raise _refuse(text)


def _check_chain(text: str) -> None:
    filters = [one for chain in text.split(";") for one in chain.split(",")]
    if len(filters) > MAX_FILTERS:
        raise Problem(t("Use up to {most} filters at once.", most=MAX_FILTERS))
    for one in filters:
        _check_filter(one.strip())


def check_options(options: object, name: str) -> list[str]:
    """Return options that only say what is allowed, for a new file called ``name``."""
    ending = PurePosixPath(name).suffix.lower()
    if ending not in ENDINGS:
        raise Problem(t("FFmpeg can make these files here: {join}.", join=", ".join(ENDINGS)))
    if not isinstance(options, list) or len(options) > MAX_OPTIONS or any(not isinstance(item, str) for item in options):  # fmt: skip
        raise Problem(t("The options for FFmpeg are a list with up to {most} texts.", most=MAX_OPTIONS))
    left = iter(options)
    checked: list[str] = []
    for option in left:
        if option in _FLAGS:
            checked.append(option)
            continue
        value = next(left, None)
        if value is None or (option not in _OPTIONS and option not in _CHAINS):
            raise _refuse(option)
        if option in _CHAINS:
            _check_chain(value)
        elif not re.fullmatch(_OPTIONS[option], value):
            raise _refuse(f"{option} {value}")
        checked += [option, value]
    if ending in _PICTURES:  # One picture and not a row of files.
        checked += ["-frames:v", "1", "-update", "1"]
    return checked


def check_time(value: object, usual: float = 0.0) -> float:
    """A place in a film or a length, in seconds."""
    if value is None:
        return usual
    if not is_number(value) or not 0 <= value <= 10**6:
        raise Problem("Times are seconds, counted from 0.")
    return float(value)


def check_inputs(inputs: object) -> Sequence[dict[str, object]]:
    if not isinstance(inputs, list) or not 0 < len(inputs) <= MAX_INPUTS or any(not isinstance(item, dict) for item in inputs):  # fmt: skip
        raise Problem(t("Give FFmpeg one to {most} files.", most=MAX_INPUTS))
    return inputs
