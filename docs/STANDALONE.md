# 1ScreenHGSS Standalone

Keep generated games private because they contain your patched cartridge dump.
The patcher and its player template contain no game, Nintendo BIOS or save data.

## Graphics

The player uses the [FullDex fork of melonDS](https://github.com/mamesj/fulldex/tree/d13ee949642113e8871d70e11a21832c0d170e0e/melonDS)
and its [scene compositor](https://github.com/mamesj/fulldex/blob/d13ee949642113e8871d70e11a21832c0d170e0e/frontend/merged.h).
The DS continues to render at 256 × 192. The player renders the submitted 3D
geometry again at the chosen size and uses the DS layer mask to preserve the
2D art. Widescreen expands horizontal clipping in the overworld. With the
standard hook, the player identifies the field using the callback addresses
already in the patch. It only reads this state. With a custom hookless build
the player relies on the visible 3D layer alone.

Linux and Windows try OpenGL 4.3 for the world and use FullDex’s
[GPU compositor](https://github.com/mamesj/fulldex/blob/d13ee949642113e8871d70e11a21832c0d170e0e/frontend/gpucompose.h)
to combine it with the DS layers through SDL. Audio streams through SDL’s
device queue, with the pygame mixer as a fallback. The multithreaded CPU renderer
also works without that graphics support and on macOS. Set
`ONESCREEN_SOFTWARE=1` before launching to force the CPU path. If the game
runs slowly at high resolutions, lower **Graphics → Resolution**.

## Licensing and sources

The combined player is distributed under GPL-3.0-or-later. FullDex by mamesj
is derived from [ssrecomp](https://github.com/ClickingMaster/ssrecomp) and
[melonDS](https://github.com/melonDS-emu/melonDS). The player bundles the
upstream source files, LICENSE and NOTICE in
`fulldex-d13ee949642113e8871d70e11a21832c0d170e0e-gpu.zip`. The host adapter and
build scripts are in [1ScreenHGSS](https://github.com/yabi4/1ScreenHGSS/tree/0.6beta).
See [the build instructions](DEVELOPMENT.md#standalone-player) to reproduce it.

The frontend uses [pygame-ce 2.5.6](https://github.com/pygame-community/pygame-ce/tree/2.5.6)
(LGPL) and SDL2 (zlib). Linux uses [uruntime 0.8.5](https://github.com/VHSgunzo/uruntime/tree/v0.8.5).

## Performance diagnostics

To record timing, create an empty `performance.log` beside the game before
launching. The player replaces its contents on each launch. Delete the file
to disable logging. No data is sent anywhere.

The first line reports the SDL video driver and whether GPU rendering,
GPU composition and queued audio started. On Linux and Windows the next
line identifies the OpenGL renderer or the startup failure. Each timing line summarizes
180 gameplay frames. The dimensions are the requested 3D size. The two
95th-percentile times measure emulation and audio submission, then display
work including any save check. A frame has about 16.7 ms available.
`skipped` counts omitted presentations and `audio_low` counts low queue
reports, which can happen before any audible interruption.

The DS renderer uses a worker thread. The build initializes the first frame
as blank before the worker starts so it cannot read a previous cartridge's
polygon list. Set `SSR_NO_RENDER_THREAD=1` to disable the worker for comparison.
Linux x86-64 also requests melonDS JIT fast memory. Set `SSR_JIT_NOFASTMEM=1`
to disable it.
