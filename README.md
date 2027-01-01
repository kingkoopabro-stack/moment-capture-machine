# Moment Capture Machine

A dead-simple screen recorder for Windows, from Rare Candy Reserve.

Hit the big red **RECORD** button, drag to stretch and select the part of
the screen you want (or choose **Full Screen**), and the machine records
that spot. A small stop bar floats at the top of the screen while you
record. When you stop, **Play** previews the clip so you can check you
got the right spot, and **Save As...** lets you choose where the MP4
lands. The file plays on any desktop player.

## Settings (kept tiny on purpose)

- **Quality** - High (best quality), Balanced, or Small (compressed,
  capped at 1280 wide, for easy uploading)
- **FPS** - 30 or 60

Video only - no audio in v1. Output is MP4 / H.264.

## Notes

- v1 records from your **primary display**.
- While recording, the stop bar and the selection overlay ask Windows to
  keep them out of captures (Windows 10 version 2004 or newer), so they
  do not show up in your video.
- Unsaved clips live in your temp folder as `moment_capture_*.mp4` until
  you start the next recording; use **Save As...** to keep one for good.

## How it is built

- Python + PySide6 for the panel; ffmpeg (gdigrab) does the capturing
  and encoding as a subprocess, stopped cleanly with `q`.
- The packaged `MomentCaptureMachine.exe` is a one-file PyInstaller
  build with a static ffmpeg.exe bundled inside - no install, just run
  it. Builds run on GitHub Actions (Windows) from this repo.
- ffmpeg is the gyan.dev "essentials" static build; see
  `FFMPEG-NOTICE.md` for its license details.
