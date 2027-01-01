# SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How FFmpeg writes each format, the same for all addons."""

from __future__ import annotations

# The usual way of this encoder to share out its bits never ends for some recordings with silence, so it takes the other one.
AAC = ["-c:a", "aac", "-aac_coder", "fast"]
# The picture of a video, by the ending of the file.
FILM = {
    "mp4": ["-c:v", "libx264", "-preset", "medium", "-crf", "20"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "31", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"],
}  # fmt: skip
FILM_SOUND = {
    "mp4": [*AAC, "-b:a", "192k", "-ac", "2"],
    "webm": ["-c:a", "libopus", "-b:a", "128k", "-ac", "2"],
}
# Files with nothing but sound.
SOUND = {
    "mp3": ["-c:a", "libmp3lame", "-q:a", "2", "-ac", "2"],
    "m4a": [*FILM_SOUND["mp4"], "-movflags", "+faststart"],
    "opus": FILM_SOUND["webm"],
    "flac": ["-c:a", "flac"],
    "wav": ["-c:a", "pcm_s16le"],
}
SOUND_BITS = {"mp3": 200_000, "m4a": 192_000, "opus": 128_000, "flac": 1_000_000, "wav": 1_536_000}
