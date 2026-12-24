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
| 4 | [`0004-mhs3-character-creator.patch`](patches/0004-mhs3-character-creator.patch) | Seven changes in one patch. Monster Hunter Stories 3: the character creator draws its characters, with faces and hair, a clean picture and 45 fps (sparse virtual pools on the GPU, NVN2 early fragment tests, 64-bit image max / min, mesh read-back and primitive ID, the GSR2 stand-in's exposure, two slow shaders on Turnip) | Yes |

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
  (13,431 frames) with no GPU hang line; its lights, effects and menus draw, the character model does not (that is
  patch 4). Tested with a library of the scene's shaders plus the on-device shader layer, not the whole library.

### What was not checked

- A Mac: the change makes an Apple job's result no different (the bank already counted there), and the test's Apple
  case passes, but no Metal build was run.
- Other NVN2 games.

### For the maintainers

Like patch 1, this is under `dm/third_party/ryujinx` and moves the shader chain, so it is yours to apply and to time.

## 4. Monster Hunter Stories 3: the character creator draws its characters

`patches/0004-mhs3-character-creator.patch` is cumulative: seven changes on top of patches 1 to 3, in one file
because several of them change the same source files. Each has its own cause below, and each has an entry with the
full detail in the docs the patch adds to (`docs/reference/shaders.md`, `rendering.md`, `nvn-objects.md`).

With it, the game's character creator ("Edit Ranger") goes from no character at all to its rangers with faces, hair
and a clean picture.

| Build | Edit Ranger | Frame rate there |
|---|---|---|
| Patches 1 to 3 | Menus, lights and backdrop; no character | 60 fps |
| + 4.1 to 4.4 | Both rangers; heads flat orange with white eyes, no hair, grainy | 18 to 19 fps |
| + 4.5 to 4.7 (the whole patch) | Faces, eyes and hair right, clean picture | 44.5 to 45.1 fps |

![Edit Ranger with 4.1 to 4.4 only, and with the whole patch](images/mhs3-edit-ranger-before-after.png)

### 4.1 A mesh program that reads its own output back does not translate

- **Symptom:** `NotSupportedException: Ampere ... stage memory mode 0xf800 in a mesh program` for two of the scene's
  mesh programs (`376409d44f529dc5`, `f022a7890b288f6d`).
- **Cause:** mode `0xf800` of a stage memory load is the mesh program's own output planes. These programs store
  words there and load them again at a computed address; `InstEmitAmpereMesh.cs` knew the planes for stores only.
- **Fix:** the translator already keeps a copy of the planes in workgroup memory for programs that store through a
  computed address, since a mesh output cannot be read back in SPIR-V. A load now reads that copy
  (`InstEmitAmpereMesh.cs`, `CodeGenContext.cs`, `Instructions.cs`, `SpirvMeshEntry.cs`). A program whose copy does
  not fit its workgroup memory, and a task program, are refused with the reason.
- **Check:** four new tests in `dm/gfx/tests/test_dmsh_ampere_mesh.py` fail on the old translator and pass on the
  new one; every module passes `spirv-val --target-env vulkan1.3`.

### 4.2 A 64-bit max or min on an image fails validation on Vulkan

- **Symptom:** 714 shaders (691 compute, 23 pixel) fail `spirv-val` with
  `VUID-StandaloneSpirv-OpImageTexelPointer-04658` and are left out of the library. They are the engine's visibility
  buffer writes: `depth << 32 | id`, kept with a 64-bit atomic max.
- **Cause:** the translator writes Ampere's 64-bit max / min as a marker, two 32-bit atomics on one texel pointer
  into an `rg32ui` image. The Metal host's build turns the pair into one 64-bit texture atomic. The Android build
  had nothing for it, and Vulkan has no texel pointer into an `rg32ui` image.
- **Fix:** no translator change. `dm/gfx/tools/vk_android_spv.py` (`wide_image_atomics`) replaces each pair with a
  call: the texel is read, compared as (high, low) and written when the new value wins, while the invocation holds
  one of 16,384 lock words in a storage buffer, picked by a hash of the texel's coordinates. The lock is tried at
  most 256 times; past that the texel is updated without it rather than not at all. The host keeps one zeroed table
  and binds it (`vka_bind.c`, `vka_draw.c`; a new binding kind in `dmsh_abi_vk.h`, additive).
- **Check:** `dm/gfx/tests/test_vk_wide_atomics.py` (new, 10 tests on hand-written SPIR-V) and new checks in
  `dm/host/tests/t_android_shlib.c`. Of the 721 shaders that did not build with patches 1 to 3, 716 now convert and
  validate, all 714 of these among them.

### 4.3 A mesh program that writes the primitive ID is not drawn through compute

- **Symptom:** `[RED] vk: mesh shader <key> is not drawn through compute: output built-in 7; its draws are skipped`.
- **Cause:** the mesh program writes `gl_PrimitiveID` per primitive and its pixel shader reads it. The conversion to
  a compute pass and a generated vertex shader carried positions, locations and indices only, and a vertex pipeline
  cannot hand a value on as that built-in.
- **Fix:** in the host only (`vka_memu*.c`, `vka_shader.c`, `vka_draw.c`). The ID becomes one more word of each
  primitive, the generated vertex shader writes it as a flat integer at a free location, and a pixel shader that
  reads `gl_PrimitiveID` is drawn in a form of its own that reads that location instead.
- **Check:** `t_android_memu` (`t_primid_layout`, `t_primid_cs`, `t_primid_vs`, `t_primid_fs`, on three new
  hand-written fixtures), every result passed by `spirv-val`.

### 4.4 NVN sparse virtual pools have no GPU side on Android

This is the one that makes the characters appear.

- **Symptom:** a whole class of models is missing from an otherwise complete scene, with
  `indirect mesh draw record ... is not in placed guest RAM` or `storage buffer at ... is not in placed guest RAM`
  for addresses inside a sparse virtual pool.
- **Cause:** RE Engine keeps its GPU-driven geometry in two sparse virtual pools of 1 GiB each: vertex and index
  data, indirect draw records, and 64-bit addresses that shaders follow through raw global memory. On Android such
  a pool existed in the page table only (`android/PORTING.md` listed it as left to do). A buffer bound in it got its
  first physically contiguous run and nothing after it, and a raw address into it had no row in the address table.
- **Fix:** `dm/gfx/vk_android/vka_vpool.c` and `vka_vpool.h` (new). Where the device can bind sparse buffers, a pool
  gets one sparse `VkBuffer` over its whole range at the first address the replay resolves in it. Each mapped 4 KiB
  page is bound to the placed memory that already holds its physical page, so the bytes are the game's own, with no
  copy. The replay looks at the page table at the start of each submission and queues the changed binds with the
  sparse image binds; pages are unbound, and that waited for, before their memory is freed. Bindings, the raw
  address table and CPU reads of indirect records all resolve through it. `DM_VK_VPOOL_GPU=0` turns it off.
- **Check:** `dm/host/tests/t_android_vpool.c` (new; the page and window logic is pure and header-only so the test
  can run it; eight deliberate mistakes planted in that header were each caught). On the device, a one-off probe (`DM_VK_VPOOL_PROBE=1`, in the patch) first showed what Turnip does
  with a sparse buffer over guest memory: page binds at 4 KiB and 64 KiB steps succeed, the GPU reads 5,120 of
  5,120 and 16,384 of 16,384 words right through it, an unbound page reads zeros, and GPU writes arrive in the
  memory. Then the game: both pools armed, about 1 GiB of them mapped and all of it bound, and both rangers drawn.
  Persona 3 Reload never arms a pool and is unchanged.

### 4.5 Early fragment tests are not read from an NVN2 control section

- **Symptom:** in the character creator, heads are flat orange with white eyes and there is no hair; clothing
  layers win by draw order.
- **Cause:** the character G-buffer pass does not write colour targets. Its 12 pixel shaders store the G-buffer into
  four screen-size images (`imageStore`), under depth EQUAL after a prepass, and rely on forced early fragment
  tests so that hidden fragments never run. `dmsh_build.py` read that flag from NVN control sections only (+0x718).
  In an NVN2 control section (version 0xc9) it is the byte at +0x5b, one of the pixel flags at +0x58 to +0x5f. So
  every rasterized fragment stored, hidden ones included: the face skin's stores replaced the eyes' and the hair's.
- **How the offset was found:** by counting over the game's 26,557 pixel shaders. +0x58 is set by exactly the 165
  whose shader header writes depth. +0x5b is set by 7,522, none of which writes depth, all 12 G-buffer shaders among
  them. Persona 3 Reload's 26,580 pixel shaders agree: +0x58 is again exactly the depth writers (12, 575 and 7 in its
  three files), and +0x5b is set by 21.
- **Fix:** `dm/gfx/tools/dmsh_build.py`: `early_fragment_tests()` reads +0x5b for control version 0xc9, and
  `job_for` passes the flag for NVN2 pixel shaders, with the same exception as for NVN (a shader that writes depth
  is left late).
- **Check:** 10 new cases in `dm/gfx/tests/test_early_fragment_tests.py`; five deliberate mistakes planted in the
  change each made at least one of them fail. On the device, dropping only the face skin shader
  (`ddf08f98fe0cac81`) from the old build brought the hair and eyes back, and with the rebuilt library faces, eyes
  and hair draw.

### 4.6 The GSR2 stand-in for DLSS is grainy on an input far above 1

- **Symptom:** dark grain over the whole picture, in the GSR2 mode of the DLSS stand-in only; bilinear, FSR 1 and
  FSR 3.1 show the same frames clean.
- **Cause:** the game hands DLSS a scene-linear colour far above 1, with pre-exposure 1 and no HDR flag. After the
  stand-in's tonemap `c / (1 + max(c))` the whole picture sits just under 1, where GSR2's fixed tolerances are a
  large share of the brightness, and the result scatters inside that band.
- **Fix:** a one-workgroup pass (`gsr2/gsr2_expo.comp`, new) reads a 32 x 32 grid of the input and writes
  `k = max(1, log-average of the largest channel)`. The convert pass divides by `k` before the tonemap and RCAS
  multiplies it back. A scene whose log-average is 1 or less keeps `k = 1` and is unchanged.
  `DM_VK_GSR2_EXPO=0` (live) turns it off.
- **Check:** on the device with the live switch. Roughness of the flat backdrop, measured on screenshots: 17.2
  without, 1.44 to 1.63 with (bilinear: 1.22). There is no unit test for this pass.

![The GSR2 stand-in without and with the exposure pass](images/mhs3-gsr2-exposure-before-after.png)

### 4.7 Two pixel shaders run slowly pinned to 64 lanes on Turnip

- **Symptom:** 22.6 fps in the character creator once the picture was right, 41.5 ms of GPU time a frame.
- **Cause:** pixel shaders `98e39723d2a1ebcc` and `d3bc60a464920b45` run per-warp dedup loops (a ballot and 32
  constant-lane shuffles a pass, up to 256 passes). Turnip pins the fragment stage to 64 lanes, where those shuffles
  are slow: the two took 12.9 and 5.66 ms of the frame.
- **Fix:** the profile key `subgroup_one_lane` (until now for Qualcomm's own driver only) takes rows for Turnip:
  `subgroup_one_lane <key> turnip`. The game's profile names these two shaders, so only they run their subgroup
  operations as one invocation, and only on Turnip (`dm/games/game.py`, `game.tsv`, `vka_auto.h`, `vka_shader.c`).
  The whole fragment stage is not made one-lane: other games' pixel shaders shuffle for derivatives.
- **Check:** `dm/tools/tests/test_subgroup_one_lane.py` (new) and `dm/host/tests/t_android_auto.c`. On the device:
  39 to 45 fps with the same picture (44.5 to 45.1 on the final build).

### What was checked on the device

An AYN Thor Max (Snapdragon 8 Gen 2, Adreno 740, Android 13) with Turnip 27.0.0-R2, a library of the 7,370 shaders
the scene uses plus the on-device shader layer:

- Edit Ranger: the rangers draw with faces, eyes and hair, a clean picture, 44.5 to 45.1 fps. No GPU hang line and
  no "isn't responding" box. The creator's first step shows both body types side by side; once one is chosen, only
  that one stays (the last picture).
- Persona 3 Reload, library rebuilt on the same tree: the save loads into the room, lit right, 32 fps as before, no
  red line in the log.
- Starting the game 39 times on the final build: 24 plain starts, none crashed; 15 starts with two `DM_PROBE`
  breakpoints, 3 crashed about 3.5 s in. See "Still open".
- Going on from the creator ("Begin the adventure with this appearance?"), twice, the second time with the whole
  shader library: the GPU hangs 16 to 22 s later. See "Still open".

![Edit Ranger with the whole patch](images/mhs3-edit-ranger.png)

The translator, shader-build and host tests named above pass on the final tree. The host C tests ran with the
undefined-behaviour sanitizer only (the address sanitizer does not start on this Mac's OS version).

### What was not checked

- Anything past the character creator: the game does not get there (see "Still open").
- 4.3 on the device beyond "nothing breaks": in this scene the mesh draws it is for ask for 0 workgroups.
- 4.4 with a pool above `maxBufferSize` (the overlapping-window path is covered by the host test only), on a device
  without sparse buffers (only the off switch was run), and on any driver but Turnip. Buffer textures and transform
  feedback still resolve placed addresses only.
- 4.6 while the scene's brightness changes quickly: `k` is taken from the current frame and GSR2's history is not
  re-exposed, so a short lag there is possible. I did not see the game in such a scene.
- Qualcomm's own driver, a Mac, and any other NVN2 game.

### Applying it

```bash
git apply patches/0004-mhs3-character-creator.patch
```

It needs patches 1 to 3 first. Then rebuild the translator, the tool lock, the chain headers, the game's shader
library and the app, as for patch 1. The patch leaves out the translator DLLs, `dmsh_chain.lock` and the chain
headers. It does include two generated C headers of SPIR-V words (`gsr2/vka_gsr2_spv.h`, `vka_dlss_fsr.h`) and
`dm/host/tests/memu/memu_fixtures.h`, because the tree keeps those next to their sources.

### For the maintainers

4.1 is under `dm/third_party/ryujinx` and, like 4.2 and 4.5, moves the shader chain, so those are yours to apply and
to time. 4.3, 4.4, 4.6 and 4.7 are changes to the Android host (4.7 also to the game's profile and `game.py`). If a
split into one patch per change would help, say so and I will make it.

## Still open on Monster Hunter Stories 3

Not fixed here, so nobody takes these patches for "the game works". With patches 1 to 4 the character creator draws
right at about 45 fps. The game does not get into the world yet.

- **Past the character creator the GPU hangs.** After "Begin the adventure with this appearance?" the game saves,
  starts a movie, and the first frame of the next scene loses the device (`vkWaitSemaphores -4`), 16 and 22 s after
  the confirm in two runs. Both times the last breadcrumb the GPU passed is before a dispatch of compute program
  `7ee317abf6c8a876`, the program of patch 3, in a submission of 169 draws. The first run used a library of the
  7,370 shaders the earlier scenes use, and 32 shaders were reported missing; the second used the whole library
  (45,858 of 45,863 shaders), nothing was missing, and it hung the same way. So missing shaders are not the cause.
  What the two runs share: one to two seconds before the hang the game makes two more sparse virtual pools (the
  log goes from 2 pools with a GPU side to 4, 2.6 GiB mapped). I have not yet looked at what the program reads in
  that frame, or run the scene with the pools' GPU side off (`DM_VK_VPOOL_GPU=0`); those are the next two tests.
- **A crash at start-up, in some starts.** `CRASH sig=11 addr=0x88 pc=main+0xe8f980`, about 3.5 s after the game
  starts. Seen in 2 of 20 starts of an earlier build of patch 4, in 0 of 24 plain starts of the final build, and in
  3 of 15 starts of the final build with `DM_PROBE=main:e8f808,main:5c03a78`. It is a race in the game's own
  start-up: the function at `main+0xe8f808` reads a pointer with no null check, and the function at
  `main+0x5c03a78` stores it. Each runs once, on one of six job worker threads (priority 40, pinned to cores 0, 1,
  2, 3, 4 and 0). In the 12 probed starts that went on, the store came first, by 2.1 to 19 ms. In the 3 that
  crashed, the reader ran and the store had not. All three crashing readers ran on the worker pinned to core 1 (so
  did 2 of the 12 that went on), and three more priority-40 threads of the game are pinned to that core. My guess is
  an order that the console's scheduling gives (one running thread a core, equal priorities not preempting each
  other) and the host's parallel threads do not; `docs/reference/threads.md` ("Same-core wake handoffs") covers that
  for a higher-priority peer, not for equal priorities. That is a guess from 15 starts, not a finding, and there is
  no fix. The crash was not seen with the virtual pools' GPU side off (0 of 7 starts), which may only be timing.
- The character creator runs at 45 fps where it ran at 60 with no characters drawn. Not profiled again on the final
  build.
- 5 shaders do not translate: 3 mesh programs (stage memory mode `0xb800`) and 2 pixel shaders (Ampere `cbc`).
- Seen once each in the character creator's log and not looked into: a storage buffer bound at an address that is
  not guest memory (`0x3f8000003f800000`, two floats where an address should be; pixel shader `10bfddef4f9dbcc3`),
  a compute shader that is not retyped (`b5f67feab2ff1c87`), and `ClearTexture with channel mask 0x7`, skipped.
- Unimplemented NVN calls seen in the log: `nvnCommandBufferSetProvokingVertexMode`,
  `nvnWindowGetNumActiveTextures`, `nvnQueueBuilderGet{Control,Compute,Command}MemorySize`,
  `nvnCommandBufferSetFloatBlendClamp`.

Whatever runs on the device next will be added here.

## Licence

MIT, like the files the patches change (Banana Native and nxnative, and Ryujinx's shader translator). See
[LICENSE](LICENSE).
