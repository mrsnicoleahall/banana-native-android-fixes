# Tools

Small scripts behind the numbers in the main README. They read a logcat capture or a built shader library; none of
them holds or prints shader code. Written for one job each and kept as they were used: no options beyond the
arguments named in each file's first line.

| File | Reads | Gives |
|---|---|---|
| `log_extract.py <logcat> <pid> scissor\|split\|order\|run` | a `adb logcat -v time nxnative:V` capture | the lines of one start worth sharing (build, driver, switches, frame rates, the timed frames and their steps), with paths and the card's ID masked and the software-keyboard lines dropped. The extracts in `logs/` from 24 December were made with it; `run` is the short one for "how did this game run" (every frame rate line, each shader a rule rewrote, the last pipeline count). |
| `dispatch_steps.py <logcat> <out.json>` | the same, from a run with `DM_VK_GPUPROF=<n>`, `DM_VK_GPUPROF_LIST=1` and `DM_VK_DISPATCH_ORDER=1` | GPU time by compute shader (dispatches a frame, ms a frame, µs a dispatch, workgroups a dispatch) and by kind of step |
| `mesh_steps.py <logcat> <pid> [frames]` | a run with the frame listing on | per timed frame, the steps of the mesh-through-compute batches in order, and their totals |
| `mesh_census.py <dm/gfx/tools> <dmsh_vk.lib>` | a game's Vulkan shader library | every task / mesh program's subgroup operations (shuffles, ballots, broadcasts), atomics and size, and how many programs fall in each class |
| `key_census.py <dm/gfx/tools> <dmsh_vk.lib> <key>...` | the same | each module variant of the named shaders: words, local size, subgroup operations, atomics, barriers, loops, workgroup variables |
| `mesh_layouts.c` | the same | each task / mesh module's layout as the mesh emulation reads it (`vka_memu_layout_of`): local size, maximum vertices and primitives, expanded or indexed, primitive ID, strides |

The two census scripts import `vk_android_delta.py` from the source tree's `dm/gfx/tools` (the first argument) and
need Python 3.14 (`compression.zstd`). `mesh_layouts.c` goes in `dm/host/tests` and builds like `t_android_memu`
in that folder's Makefile (the same four `vk_android` sources and `zstddeclib.o`).

A frame listing costs about 3 ms of GPU time a frame on the Adreno 740, so compare listed frames with listed
frames. The switches themselves (`DM_VK_GPUPROF`, `DM_VK_GPUPROF_LIST`, `DM_VK_DISPATCH_ORDER`, `DM_VK_XP_SCISSOR`,
`DM_VK_MESH_LOG`) are the source tree's own or come with the patches here; applied live with
`android/tools/nxctl.sh env KEY=VALUE`, or at start from the app's `files/env-<title ID>.txt`.

## Trying another GPU driver on one game

A line `DM_VK_DRIVER=<the driver's folder in the app's private files/gpu_drivers>` in `env-<title ID>.txt` runs that
game on that driver and leaves the launcher's choice, and so every other game, alone. Each driver keeps its own
pipeline cache (`temp/<title ID>/vk_pipelines-<driver folder>-*`), so the first start on a new one compiles
everything again (225 s for Monster Hunter Stories 3 here).
