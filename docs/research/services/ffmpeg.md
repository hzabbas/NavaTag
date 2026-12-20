# FFmpeg

- **Research date:** 2026-12-20
- **Status:** Verified locally against the installed binary.

## What it is

The media framework NavaTag shells out to for format conversion, audio cutting, voice
(OGG/Opus) encoding, and yt-dlp's audio extraction/metadata post-processors.

## Why NavaTag needs it

- yt-dlp post-processors (`FFmpegExtractAudio`, `FFmpegMetadata`, `EmbedThumbnail`).
- `utils/pro_tools.convert_audio()` (mp3/flac/wav/ogg).
- `handlers/editor._process_cut()` (lossless `-c:a copy` trimming).

## Verified technical findings (local, 2026-12-20)

- Installed: **ffmpeg 8.0.1-essentials_build** (gyan.dev build).
- Available encoders confirmed: `libmp3lame`, `libopus`, `flac`, `pcm_s16le`.

## Limitations and failure modes

- Not a Python dependency: it must be installed on the host and on PATH.
- `subprocess.run(..., check=True)` raises `CalledProcessError` on bad input; current code
  sometimes swallows `stderr` entirely, making failures undiagnosable.
- Cutting with `-c:a copy` and a non-keyframe start can produce slightly imprecise cuts;
  re-encoding is the trade-off for precision.
- CPU-bound: must never run on the event loop.

## Security considerations

- FFmpeg parses untrusted media → run it as a subprocess with argument lists (never
  `shell=True`), from a safe working directory, on files under the managed temp dir.
- `-map_metadata 0` copies metadata; combined with external files it can read local paths,
  so inputs must always be files NavaTag itself wrote.

## Integration recommendation for NavaTag

Keep FFmpeg as an external requirement checked at startup (`shutil.which("ffmpeg")`), and
run every invocation in a thread with stderr captured for logging.
