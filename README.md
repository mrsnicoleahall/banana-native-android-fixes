# Banana Native: Android fixes

Small source patches for [Banana Native](https://git.eden-emu.dev/Wick3dPhant0m/BananaNative), the Android port of
[nxnative](https://github.com/seedds/nxnative), found while getting my own Switch 2 game dumps running on an AYN Thor.
Each patch comes with what it fixes, why, and how it was checked.

Source only. There are no game files, shaders, packs, APKs or translator builds here, and none are needed to read or
apply a patch.

Base: the `android` branch at commit `1c702fc` (23 December 2026).

| # | Patch | Fixes | Checked on a device |
|---|-------|-------|---------------------|
| 1 | [`0001-image-atomics-aligned-uniform-handle.patch`](patches/0001-image-atomics-aligned-uniform-handle.patch) | Compute shaders lose their image handles on Android. Persona 3 Reload: characters glow white | Yes |
| 2 | [`0002-nvn2-push-blocks-android.patch`](patches/0002-nvn2-push-blocks-android.patch) | NVN2 push constant blocks are only half-carried on Android. Monster Hunter Stories 3: 28,375 of 45,863 shaders do not convert | Yes |
| 3 | [`0003-pushed-address-plus-own-constant.patch`](patches/0003-pushed-address-plus-own-constant.patch) | A storage buffer at "pushed address + own constant" is never bound on Android. Monster Hunter Stories 3: New Game hangs the GPU | Yes |

## 1. Compute shaders lose their image handles on Android

![The same line of the same scene, before and after](images/persona3-glow-before-after.png)

### Symptom

Persona 3 Reload (Nintendo Switch 2, title ID `040091C0232EE000`, v1.03) on Android: in the dorm scenes right after the
name entry, the characters are blown out to white and a pink and green bloom covers the picture.

In the shader build of the profile's 1,958 seen shaders:

```
shaders 1958: ok 1929, translation failed 29
  by stage: cs 773/802, gs 1/1, ps 1026/1026, vs 129/129
shaders with a binding whose slot was not decoded 765, with an unrecognized binding kind 0
    566  IMG cp_i2d_cb0_40000000_
    129  IMG cp_i3d_cb0_40000000_
     59  IMG cp_ib_cb0_40000000_
     19  IMG cp_i2da_cb0_40000000_
```

All 29 failures are compute shaders with the same error:
`NotSupportedException: Metal image atomics require a statically resolved image handle.` Their keys are in
[`shaders/persona3-reload-040091C0232EE000-fixed-keys.txt`](shaders/persona3-reload-040091C0232EE000-fixed-keys.txt).

In the log of a run, for two of them (`3fdd45586d31a96a`, `ac9d74de2b8fc9e5`):

```
[RED] vk: compute shader 3fdd45586d31a96a missing: its dispatch is skipped until the shader layer has it
```

### Cause

This game's compute shaders keep their texture and image handles in a compute uniform buffer and reach it through
compute's c0 uniform-address table. `BindlessElimination.UniformHandleWord` recognises that load as the handle word
`c[3 + slot][offset]` only when the offset is a constant.

On Android the job sets `ssbo_align` (64 here), so `GlobalToStorage` starts the storage binding at the buffer's address
rounded down to that alignment, and the offset reaches the load as

```
((table word + K) - (table word & -alignment)) >> 2
```

No constant fold reduces that, so the handle stayed unresolved. Textures fell back to the texture and sampler pools.
Images had nothing to fall back to (the translator's note: `Failed to find handle source for bindless access`), so
their bindings were written without a slot. A shader with image atomics did not convert at all. The Mac path does not
set `ssbo_align`, which is why it never shows there.

### Fix

`TryAlignedUniformOffset` recognises that shape (a subtract of the same table word masked with a negative power of two)
and sums `K` from immediates and the shader's own c[1] literals. `UniformHandleWord` then returns the same
`Cbuf(3 + slot, K / 4)` it returns for the plain form. One file changes:
`dm/third_party/ryujinx/src/Ryujinx.Graphics.Shader/Translation/Optimizations/BindlessElimination.cs` (+50 lines).

### What was checked

The shader build, before and after:

| | Before | After |
|---|---|---|
| Converted | 1,929 of 1,958 | 1,958 of 1,958 |
| Translation failed | 29 | 0 |
| Shaders with a binding whose slot was not decoded | 765 | 0 |
| Modules valid for `spirv-val --target-env vulkan1.3` | all | all |

Of the 1,929 shaders that converted before, 1,163 are byte-identical after (payload and reflection). The other 766 are
all compute shaders, and their bindings changed the way the fix intends: 773 `img` bindings without a slot, and the
pool lookups beside them, became `img_ubo`, `tex_ubo` and `tbuf_ubo` bindings at the uniform buffer's own words. No
pixel, vertex or geometry shader changed.

On the device: an AYN Thor Max (Snapdragon 8 Gen 2, Adreno 740, 16 GB, Android 13) with the app's Turnip 27.0.0-R2,
Banana Native built from the base commit plus this patch. From the title screen through the station, the strip mall
and the dorm scenes, about twelve minutes, the game draws correctly at 35 to 45 fps (60 in menus and movies). The
picture above is the same line of the same scene in both runs. The run's log has no `[RED]` shader lines.

The logs of both runs are in [`logs/persona3-reload-before-after-logs.zip`](logs/persona3-reload-before-after-logs.zip)
(the lines that record text typed on the software keyboard are removed).

The project's README lists this game with "Lighting issues on Turnip". This looks like the cause of what I saw; I can't
say whether it is everything that note covers.

### What was not checked

- Qualcomm's own driver. Only Turnip.
- The game past its opening.
- Other games. The patch changes the shader chain version, so every game's library is rebuilt, and any game whose
  compute shaders read handles this way gets different bindings.
- Both the build comparison and the device run were made on a tree that also carried an unrelated change to the tools
  and the host (NVN2 push constant blocks, for another game). That change does not touch this file.
- There is no synthetic unit test. The check was made on the game's own shaders, which cannot be shared.
- The project's own test suites were not run against this patch alone. On the combined tree, the Python tests in
  `dm/gfx/tests` gave 234 passed, 191 skipped and 42 not passing: 36 need the Metal compiler and 5 the lz4 module, which
  this Mac lacks, and 1 progress-timing test timed out while a shader build was using every core.

One line, `[RED] vk: texture buffers are not images yet`, appears once in both the before and the after run. This
patch does not address it.

### Applying it

```bash
git apply patches/0001-image-atomics-aligned-uniform-handle.patch
```

Then rebuild the translator from source, update the tool lock, regenerate the chain headers and rebuild the game's
shader library and the app, as the project's own docs describe (`docs/agents`, `android/README.md`). The patch
deliberately leaves out the translator DLLs, `dmsh_chain.lock` and the chain headers.

### For the maintainers

The change is under `dm/third_party/ryujinx` and moves the shader chain, so by `CONTRIBUTING.md` it is yours to apply
and to time. Please take this page as the description of the change, and the key list as the shaders it fixes.

## 2. NVN2 push constant blocks are only half-carried on Android

### Symptom

Monster Hunter Stories 3 (Nintendo Switch 2, title ID `0400D1E0237CC000`, v1.1.10, RE Engine). In the shader build of
the game's 45,863 shaders, 28,375 do not convert:

```
shaders 45863: ok 16794, spirv-val failed 694, translation failed 28375
  by stage: cs 7930/8621, ds 22/77, gs 28/30, hs 38/41, ms 0/870, ps 8131/26557, vs 645/9667
  [translation failed]  9403  NotSupportedException: Ampere ab# at #x#: constant bank c[#], which is not this stage's buffer bank (#fe#a#ab#)
  ...
shaders with a binding whose slot was not decoded 5719, with an unrecognized binding kind 0
```

On the device the title screen and its menus draw, and New Game stops on the first 3D frame with a GPU hang.

### Cause

Upstream nxnative learned NVN2's push constant blocks for PRAGMATA (commit `ccd834e06a`): the word before the offset
in a push names a block. Block 0 holds the constants every stage reads; block `1 + i` holds the buffer entries and
handles of graphics stage `i`, which that stage reads through a bank of its own; compute has block 0 and its own
block 1. The translator side of that is on the `android` branch (`InstEmitAmpere.cs` `AMapC0`, `AStageBlock`), but the
rest is not:

- `dmsh_build.py` does not give a graphics stage its bank number (job `stage_bank`), so the translator refuses every
  read of it, and it does not pass the size of compute's push block 1 (`nvn2_cs[7]`), so compute's reads of that
  block are taken for uniform slots the game never bound.
- `hle_nvn.c` takes every push for block 0 whatever the word says, so a stage's entries overwrite the constants and
  each other.
- The hosts keep and bind one block of `DMSH_PUSH_SIZE` bytes, not six.
- On Android, a storage buffer, texture or sampler whose address or handle lies in a push block names constant bank
  `c[24]`, which arrives at the binder as uniform slot 21, past the 16 a game can bind. It read as an unbound slot,
  so everything the game reached that way stayed unbound.

### Fix

`patches/0002-nvn2-push-blocks-android.patch`:

- `dm/gfx/nvn/dmsh_abi.h`: `DMSH_PUSH_BLOCKS 6`, `DMSH_NVN2_STAGE_BANK 25`.
- `dm/gfx/tools/dmsh_build.py`: `stage_bank` for the graphics stages, the eighth `nvn2_cs` value for compute.
- `dm/gfx/nvn/hle_nvn.c`: a push goes to its block (`block * DMSH_PUSH_SIZE + offset`); a block the host does not
  keep is dropped with one red line.
- `dm/gfx/nvn/nvn_mtl.m`, `nvn_obj.h`: the Metal host keeps and binds all six blocks.
- `dm/gfx/vk_android/vka_bind.c`, `vka_bind.h`, `vka_draw.c`: the Vulkan host keeps all six blocks, and a binding
  whose word lies in the push bank (`VKA_PUSH_REG`) is read from the pushed bytes the host already holds.
- `dm/gfx/vk_android/vka_abi_compat.h`, `dm/gfx/nvn/dmsh_abi_vk.h`: the ABI moves; libraries of the ABI before it stay
  loadable (the six-block bank is a superset: block 0 is at the same bytes).
- Tests: `dm/gfx/tests/test_dmsh_nvn2_push_blocks.py` (new, 6 tests: the job values and the ABI constants) and new
  checks in `dm/host/tests/t_android_shlib.c` (the bank's size, blocks 0, 1 and 5, a storage buffer and a texture
  handle bound from a pushed word, a word past the bank's end).

### What was checked

The shader build of the same 45,863 shaders, before and after:

| | Before | After |
|---|---|---|
| Converted | 16,794 | 45,142 |
| Translation failed | 28,375 | 7 |
| `spirv-val` failed | 694 | 714 |
| Shaders with a binding whose slot was not decoded | 5,719 | 1,426 |

By stage after: cs 7,930 of 8,621, ds 77 of 77, gs 30 of 30, hs 41 of 41, ms 865 of 870, ps 26,532 of 26,557,
vs 9,667 of 9,667.

On the device (the same AYN Thor Max and Turnip build as above): the title screen and its menus at 57 to 60 fps, New
Game's loading screen at 60 fps, and the first 3D scene for about 45 frames. Then the GPU hangs: see patch 3.

Persona 3 Reload was rebuilt and played again on the same tree: no change.

### What was not checked

- A Mac. The Metal host's part (`nvn_mtl.m`, `nvn_obj.h`, and `hle_nvn.c` as the Mac host builds it) was only
  syntax-checked: `clang -fsyntax-only` with the Mac host's flags passes with no warnings. It was not linked or run.
- PRAGMATA, or any other NVN2 game that pushes blocks.
- Qualcomm's own driver.

## 3. A storage buffer at "pushed address + own constant" is traced to the wrong bank on Android

### Symptom

Monster Hunter Stories 3 with patches 1 and 2: New Game loads, the first 3D scene draws about 45 frames, then the GPU
hangs. With `DM_VK_CRUMBS=2` the hang report names the same dispatch both times:

```
[RED] vk: GPU hang: breadcrumb N (the last observed): before a dispatch of 7ee317abf6c8a876, ...
```

That compute program (32 x 1 x 1, compare-and-swap loops over counters) has three written storage buffers,
`cp_s0`, `cp_s7` and `cp_s8`, with no slot in the library's index (`kind sbuf, reg none, flags 9`: never bound).
1,400 of the game's shaders have at least one such buffer (1,312 pixel, 88 compute).

### Cause

The address of those buffers is a sum: an address the game pushed (`c[24]`) plus an offset from the shader's own
constants (`c[1]`). In `GlobalToStorage.FindUniqueBaseAddressCb`, when both operands of the add are constant buffers
and neither is an "address bank", the second one wins. `IsAddressCb` counted `c[24]` as an address bank only when
`HostAddressBanks` is set, which is `QueryHostStorageHandles()`: true for a job without `ssbo_align`, so on the Metal
host only. In an Android job the buffer was traced to `c[1]`, which has no slot the host can bind from.

Upstream fixed exactly this case for PRAGMATA on the Metal host. An address read straight from `c[24]` was already
traced there on Android too, and patch 2's binder reads the pushed bytes for it, so nothing else is needed.

### Fix

`patches/0003-pushed-address-plus-own-constant.patch`: one line in
`dm/third_party/ryujinx/src/Ryujinx.Graphics.Shader/Translation/Optimizations/GlobalToStorage.cs`. `c[24]` is an
address bank for every host of Ampere code. The patch also adds a test class, `PushedAddressPlusOwnConstant`, to
`dm/gfx/tests/test_dmsh_nvn2_push_blocks.py`: a hand-assembled compute kernel that loads through
`pushed address + c1[0]`, translated with an Apple job and with an Android job; both must give a storage buffer at
`(24, 0x100 / 4)`. Before the fix the Android job gives `(1, 0)`.

Apply patch 2 first: the test file is created there.

### What was checked

- The new test fails on the old translator (`[(1, 0)] != [(24, 64)]`, Android job only) and passes on the new one.
- The 21 test files in `dm/gfx/tests` that drive the translator (191 tests, `DMSH_TEST_XLATE`): 13 not passing before
  the fix, 12 after. The difference is the new test; the other 12 are the same in both runs and need tools this Mac
  lacks.
- The real program: `7ee317abf6c8a876`'s three buffers become `sbuf_ubo reg 21` at offsets 336, 352 and 320 with
  flags 1, and its storage buffers go from 12 to 9 (the three merge with buffers it already had at those pushed
  entries). Of 15 of the game's shaders probed (6 pixel, 6 compute and the stalled program's family), none keeps an
  undecoded buffer.
- The whole library, rebuilt: 45,863 shaders, 45,142 converted, 714 fail `spirv-val`, 7 do not translate: the same three counts as with
  patch 2 alone. Shaders with a binding whose slot was not decoded: 32, from 1,426.
- Persona 3 Reload, rebuilt on the new chain (1,958 of 1,958 shaders, none undecoded) and loaded from a save on the
  device: draws as before, no red shader lines.
- On the device: New Game goes past the old hang. The character creator runs at 60 fps for about four minutes
  (13,431 frames) with no GPU hang line; its lights, effects and menus draw, the character model does not (see
  "Still open"). Tested with a library of the scene's shaders plus the on-device shader layer, not the whole library.

### What was not checked

- A Mac: the change makes an Apple job's result no different (the bank already counted there), and the test's Apple
  case passes, but no Metal build was run.
- Other NVN2 games.

### For the maintainers

Like patch 1, this is under `dm/third_party/ryujinx` and moves the shader chain, so it is yours to apply and to time.

## Still open on Monster Hunter Stories 3

Not fixed here, so nobody takes these patches for "the game works". With patches 1 to 3 the character creator runs at
60 fps, and no character model is drawn in it.

- 714 compute shaders fail `spirv-val`: a 64-bit max or min on an `Rg32ui` image (`OpImageTexelPointer` needs an
  `R32` format on Vulkan). The translator marks it with a pair of 32-bit atomics for the Metal host to turn into one
  64-bit texture atomic; there is no such form on this device's Vulkan. Their dispatches are skipped.
- 7 shaders do not translate (Ampere: a mesh stage's memory modes `0xf800` and `0xb800`, and `cbc`).
- A mesh shader with a per-primitive `PrimitiveId` output is not drawn through compute (`output built-in 7`).
- NVN sparse virtual pools have no GPU side on Android (`android/PORTING.md` lists them as left to do), and RE Engine
  keeps its GPU heap in one. In the character creator, the log of a build with further changes of mine (not
  published yet; they let the scene's mesh shaders convert) shows three effects of that:
  - `indirect mesh draw record at 0x7880de7ff0 not in placed guest RAM: skipped`: the record of a mesh draw lies in
    the virtual pool, and the mesh emulation looks it up among the placed segments only.
  - A buffer bound at a virtual pool address gets its first contiguous physical run and nothing after it. One
    example, from a diagnostic line I added: 262,144 bytes bound of a range that is mapped for 128 MiB in 9 runs.
  - Buffers that the culling shaders read hold addresses in the virtual pool, and those shaders load through them
    (raw global memory). The address table they search holds the placed chunks only.

  I expect this to be why no model is drawn. That is not proven until it is fixed.
- Unimplemented NVN calls seen in the log: `nvnCommandBufferSetProvokingVertexMode`,
  `nvnWindowGetNumActiveTextures`, `nvnQueueBuilderGet{Control,Compute,Command}MemorySize`,
  `nvnCommandBufferSetFloatBlendClamp`; `ClearTexture with channel mask 0x7`.

I am working on the first four. Whatever has run on the device will be added here as a patch.

## Licence

MIT, like the files the patches change (Banana Native and nxnative, and Ryujinx's shader translator). See
[LICENSE](LICENSE).
