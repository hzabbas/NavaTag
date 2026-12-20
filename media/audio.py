"""FFmpeg operations as pure functions over files.

Every function is synchronous and must be called from a worker thread
(``asyncio.to_thread``). Arguments are passed as lists, never through a shell.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from errors import MediaError
from logging_setup import get_logger

logger = get_logger(__name__)

AUDIO_FORMATS = {
    "mp3": ["-c:a", "libmp3lame"],
    "flac": ["-c:a", "flac"],
    "wav": ["-c:a", "pcm_s16le"],
    "ogg": ["-c:a", "libopus"],
}


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def _run(cmd: list[str]) -> None:
    logger.debug("Running: %s", " ".join(cmd))
    try:
        # cmd is a fixed argument list built here; no shell, no user text as a command.
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        raise MediaError("ffmpeg timed out", detail=str(exc)) from exc
    if result.returncode != 0:
        stderr = (result.stderr or "")[-1500:]
        logger.error("ffmpeg failed (%s): %s", result.returncode, stderr)
        raise MediaError("ffmpeg failed", detail=stderr)


def convert_audio(input_path: str | Path, output_format: str, bitrate: str = "320k") -> Path:
    """Convert ``input_path`` to ``output_format`` next to it and return the new path."""
    input_path = Path(input_path)
    if output_format not in AUDIO_FORMATS:
        raise MediaError(f"unsupported output format: {output_format}")
    if not input_path.exists():
        raise MediaError(f"input file does not exist: {input_path}")

    output_path = input_path.with_suffix(f".{output_format}")
    tmp_path = input_path.with_name(f"{input_path.stem}.tmp.{output_format}")

    cmd = ["ffmpeg", "-y", "-i", str(input_path), "-map", "0:a"]
    cmd += AUDIO_FORMATS[output_format]
    if output_format in ("mp3", "ogg"):
        cmd += ["-b:a", bitrate]
    if output_format == "mp3":
        cmd += ["-id3v2_version", "3"]
    cmd += ["-map_metadata", "0", str(tmp_path)]

    try:
        _run(cmd)
        tmp_path.replace(output_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return output_path


def cut_audio(input_path: str | Path, start_ms: int, end_ms: int) -> Path:
    """Trim ``input_path`` in place (losslessly) to ``[start_ms, end_ms)``."""
    input_path = Path(input_path)
    if start_ms < 0 or end_ms <= start_ms:
        raise MediaError("invalid cut range")
    duration = (end_ms - start_ms) / 1000.0
    tmp_path = input_path.with_name(input_path.stem + ".cut.tmp" + input_path.suffix)

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-ss",
        f"{start_ms / 1000.0}",
        "-t",
        f"{duration}",
        "-map",
        "0:a",
        "-map",
        "0:v?",
        "-c:a",
        "copy",
        "-c:v",
        "copy",
        "-map_metadata",
        "0",
        "-id3v2_version",
        "3",
        str(tmp_path),
    ]
    try:
        _run(cmd)
        tmp_path.replace(input_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return input_path


def probe_duration(path: str | Path) -> float:
    """Return media duration in seconds (0.0 when unknown)."""
    try:
        # Fixed argument list; no shell, path passed as an argument.
        result = subprocess.run(  # noqa: S603 - fixed argument list
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        return float(result.stdout.strip() or 0)
    except (subprocess.SubprocessError, ValueError):
        return 0.0
