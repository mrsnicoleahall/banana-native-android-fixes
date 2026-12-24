# Banana Native: Android fixes

Small source patches for [Banana Native](https://git.eden-emu.dev/Wick3dPhant0m/BananaNative), the Android port of
[nxnative](https://github.com/seedds/nxnative), found while getting my own Switch 2 game dumps running on an AYN Thor.
Each patch comes with what it fixes, why, and how it was checked.

Source only. There are no game files, shaders, packs, APKs or translator builds here, and none are needed to read or
apply a patch.

Base: the `android` branch at commit `1c702fc` (23 December 2026). On 24 December the branch stood at `2023324652`: it had
changed 10 of the 72 files these patches touch (docs and the two switch tables, `dm/games/README.md`, `game.py`,
`vka_draw.c`, the host tests' Makefile) and none of the translator files. The patches are not rebased onto it.

Games run on the patched build: Persona 3 Reload (plays), Monster Hunter Stories 3 (reaches its first field, 17 fps:
too slow to play) and Pokémon Pokopia (plays, 54 to 60 fps in its first area: see
[its section](#pokémon-pokopia-on-the-same-build)).

| # | Patch | Fixes | Checked on a device |
|---|-------|-------|---------------------|
| 1 | [`0001-image-atomics-aligned-uniform-handle.patch`](patches/0001-image-atomics-aligned-uniform-handle.patch) | Compute shaders lose their image handles on Android. Persona 3 Reload: characters glow white | Yes |
| 2 | [`0002-nvn2-push-blocks-android.patch`](patches/0002-nvn2-push-blocks-android.patch) | NVN2 push constant blocks are only half-carried on Android. Monster Hunter Stories 3: 28,375 of 45,863 shaders do not convert | Yes |
| 3 | [`0003-pushed-address-plus-own-constant.patch`](patches/0003-pushed-address-plus-own-constant.patch) | A storage buffer at "pushed address + own constant" is never bound on Android. Monster Hunter Stories 3: New Game hangs the GPU | Yes |
| 4 | [`0004-mhs3-character-creator.patch`](patches/0004-mhs3-character-creator.patch) | Seven changes in one patch. Monster Hunter Stories 3: the character creator draws its characters, with faces and hair, a clean picture and 45 fps (sparse virtual pools on the GPU, NVN2 early fragment tests, 64-bit image max / min, mesh read-back and primitive ID, the GSR2 stand-in's exposure, two slow shaders on Turnip) | Yes |
| 5 | [`0005-compute-workgroup-fair-scheduling.patch`](patches/0005-compute-workgroup-fair-scheduling.patch) | Compute workgroups that wait on each other are not scheduled fairly on Turnip. Monster Hunter Stories 3: the GPU hangs when the world loads | Yes |
| 6 | [`0006-pixel-shader-warp-dedup-one-lane.patch`](patches/0006-pixel-shader-warp-dedup-one-lane.patch) | Pixel shaders that dedup their work per warp run slowly on Turnip. Monster Hunter Stories 3: the opening and the first field are slow | Yes |
| 7 | [`0007-warp-rules-compute-and-quad.patch`](patches/0007-warp-rules-compute-and-quad.patch) | More shaders that work per warp run slowly on Turnip (compute reductions, pixel shaders that test their warp), and patch 6's shaders lost their quad reads. Monster Hunter Stories 3: the first field at 13.5 fps | Yes |
| 8 | [`0008-pool-reads-nonuniform.patch`](patches/0008-pool-reads-nonuniform.patch) | Pool reads at a per-pixel ID carry no `NonUniform` decoration. Monster Hunter Stories 3: rows of small blinking blocks on the ground | Yes |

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

Patch 6 makes this a rule for every pixel shader of the kind (the game has 498), so no more rows are needed.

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
  shader library: the GPU hangs 16 to 22 s later. That is patch 5.

![Edit Ranger with the whole patch](images/mhs3-edit-ranger.png)

The translator, shader-build and host tests named above pass on the final tree. The host C tests ran with the
undefined-behaviour sanitizer only (the address sanitizer does not start on this Mac's OS version).

### What was not checked

- Anything past the character creator: with patch 4 alone the game does not get there (that is patch 5).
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

## 5. Monster Hunter Stories 3: the world loads (compute workgroups that wait on each other)

### Symptom

After "Begin the adventure with this appearance?" the game saves, starts a movie, and the first frame of the next
scene loses the device (`vkWaitSemaphores -4`), 16 to 22 s after the confirm. Every time, the last breadcrumb the GPU
passed is before a dispatch of compute program `7ee317abf6c8a876`: 128 workgroups of 32 invocations.

What narrowed it down, each a run on the device:

- Only that program limited to one workgroup: the hang moves to the next program of the same family
  (`3b26cbdba5da8a29`, in a later run `8be5bfe67e4231ed`).
- Every such dispatch limited to N workgroups: 1 to 12 end and the 3D scene shows, 14 sometimes, 16 never, even
  with only 28 items of work in the queue.
- GPU time of one dispatch, medians of 12 and 14 dispatches: 4.5 ms limited to one workgroup, 0.8 ms at eight. So
  the workgroups do share the work.
- Not the cause: missing shaders (the whole library hangs the same way); the sparse pools of patch 4 (a fifth pool
  gets its GPU side in the frame that hangs and four already had one in the creator, which corrects the "2 pools
  become 4" I wrote here before); the subgroup barriers (taken out, it hangs sooner); waves of 128 lanes instead of
  64 (pinned, the same hang). Qualcomm's own driver (V@0676) is no way round it: it runs the game's subgroup shaders
  one lane at a time, 1.6 fps.

### Cause

These culling passes share their work between workgroups. Each workgroup takes items from a queue in a buffer by
atomic adds and pushes new items, and a workgroup with nothing to do polls the queue's counters in a loop (an atomic
Or with 0, which is a read) until no work is left and no worker is busy. That is only correct where every workgroup
that has started keeps running. The Adreno's default compute scheduling does not promise it: the waves that hold the
work stop being scheduled, and the polling ones spin for ever.

The hardware has a round-robin compute mode for exactly this (`SP_CS_CNTL_0.COMPUTERRMODEEN`). Turnip turns it on
for a pipeline whose shader has `shader_info.occupancy_bounded_workgroup_fairness`, and keeps at most 8 waves
resident on the GPUs whose errata needs that (the Adreno 740 is one). Mesa sets the flag from the mark dxil-spirv
puts on such shaders for vkd3d-proton: `OpExtInst` 15 of the instruction set `NonSemantic.dxil-spirv.quirks`. I read
this in Mesa's source (`shader_info.h`, `spirv_to_nir.c`, `ir3.c`, `tu_shader.cc`, `freedreno_dev_info.h`) and
checked that the driver in the app has the set's name in it.

Two runs settled it before any code was written:

- `TU_DEBUG=computeroundrobin` (the mode for every compute shader): the driver quits the process 3.5 s after
  the game's first frame with "Compute shader ((null)) requires forward progress but uses more than 8 waves".
  The game has 118 compute programs with more than 512 invocations a workgroup, 93 of them with a workgroup
  barrier, and Turnip refuses such a shader in this mode.
- The same with `FD_DEV_FEATURES=...:round_robin_errata=0`: the world loads for the first time, with all 128
  workgroups.

Neither is the fix: the first cannot run this game and the second switches off an errata workaround for the whole
process.

### Fix

General, in the Android host, and only for the shaders that need it. At module creation (`cs_fair` in
`vka_shader.c`, called from `prep_words`) a compute shader that reads shared memory atomically inside a loop gets
the mark:

- `vka_spv_cs_polls` (`vka_spvpatch.c`) finds it: `OpAtomicLoad`, or an atomic Or / Xor / IAdd / ISub of constant 0
  or And of all ones, between a loop's `OpLoopMerge` and its merge block, or ahead of the `OpLoopMerge` in a loop of
  one block.
- `vka_spv_cs_fair` adds the import, `SPV_KHR_non_semantic_info` below SPIR-V 1.6, and the instruction ahead of the
  functions. Nothing else in the module changes.
- `DM_VK_CS_FAIR`: 1 on Turnip, 0 elsewhere (a driver that does not know the set ignores it, but I only ran Turnip).
- A workgroup above 512 invocations is left unmarked with a red line (`vka_cs_fair_on`, `vka_auto.h`), because
  above 8 waves a workgroup Turnip quits the process instead.

Only those modules change, so the pipeline cache keeps every other pipeline and no shader library is rebuilt.

### What was checked

- `dm/host/tests/t_android_spv_cs_fair.c` (new), written first and seen failing: loops of several blocks and of one
  with each read form are found; a loop that only writes, a read ahead of or after such a loop, and a pixel shader
  are not; the marked module passes `spirv-val` at SPIR-V 1.3 and 1.6, has one extension, one import and one mark,
  everything else as it was, and a second run leaves it alone.
- The same two functions over the game's own library on the Mac: 42 modules of 21 compute shaders out of 9,858
  compute modules, none above 512 invocations, all 42 valid after the mark. Persona 3 Reload's prebuilt library: none.
- On the device (AYN Thor Max, Adreno 740, Turnip 27.0.0-R2, the whole shader library, no `TU_DEBUG` and no
  `FD_DEV_FEATURES` of mine):
  - The world load, three runs of three: one on a build that still had my diagnostics compiled in, two on the patch
    as published, the last of them with no environment switches at all. Each log has the "marked for fair
    scheduling" lines and no GPU hang line, there is no "isn't responding" box, the movie plays at 59.6 fps and the
    opening after it draws right. I stopped each run about three minutes after the confirm and deleted its save.
  - Frame rate in the opening, 15 s averages: 12 to 21 fps for the first minute and a half, 22 to 36 after. In one
    sample there (46 frames) the GPU was busy 45 ms a frame at the median, 26 ms of it in render passes and 15 ms in
    compute dispatches.
  - `7ee317abf6c8a876` at its full 128 workgroups: 0.38 ms a dispatch at the median (0.30 to 0.84).
  - Control, the same build with `DM_VK_CS_FAIR=0`: no mark lines, and the GPU hangs 17 s after the confirm
    (`vkWaitSemaphores -4`), as before the patch.
  - Persona 3 Reload on the same build: it starts and reaches its first prompt at 59.6 fps, with no mark line in
    the log. I did not load a save this time.
  - Extracts of the last run's log and of the control's are in [`logs/`](logs/): `mhs3-world-load-patch5.txt` and
    `mhs3-world-load-patch5-control.txt`.
- `test_env_switches`, `test_advanced_settings`, `test_android_advanced`, `test_docs` and the three neighbouring
  host tests pass. The host C tests ran without the address sanitizer, as before.

A picture of the opening on the device: [`images/mhs3-opening-patch5.png`](images/mhs3-opening-patch5.png). It is
linked and not shown here because it is from the game's opening scene.

### What was not checked

- Play beyond the opening. I stopped each run there and deleted its save. (Section 6 goes on into the first field.)
- A long session in the round-robin mode. What the mode costs in frame time I measured in one place only, later, on
  the patch 6 build: in Edit Ranger nothing I could see (GPU frames of 25.6 ms with `DM_VK_CS_FAIR` at 1 and at 0).
- Any GPU but the Adreno 740, Qualcomm's driver (the mark is off there), and another game with such shaders.
- A shader of this kind with a workgroup above 512 invocations: it stays unmarked and would still hang.

### Applying it

```bash
git apply patches/0005-compute-workgroup-fair-scheduling.patch
```

It needs patches 1 to 4 first. It is host code, a test and docs only: rebuild the app, nothing else. No translator,
chain or shader library changes.

### For the maintainers

The whole change is in `dm/gfx/vk_android` plus its test and the docs rows (`env_switches.tsv`,
`advanced_settings.tsv`, a section in `docs/reference/shaders.md`, the regenerated `symptoms.md`, the game's note).
If you would rather have the translator put the mark in at build time, the rule is in `vka_spv_cs_polls`.

Two things I noticed on the way and did not change. A game profile cannot ask for this through `turnip_env`:
`TU_DEBUG=computeroundrobin` runs into the refusal above. And from reading `vka_driver.c` (not run): `driver_open`
calls `ubwc_hint()` before `turnip_env()`, so on an Adreno 740 a profile's `FD_DEV_FEATURES` word is dropped,
because the hint has already set that variable.

## 6. Monster Hunter Stories 3: the opening and the first field run faster (pixel shaders that dedup per warp)

### Symptom

With patches 1 to 5 the game goes on from the character creator into its opening, and from there into play, but
slowly: 14 to 22 fps in the opening's second minute and 9.0 fps standing at the start of the first field. The GPU is
busy 110 ms a frame there, and 40 ms of that is one G-buffer pass of 29 draws.

### Cause

The same thing as 4.7, in many more shaders. The pixel shaders of that pass (`9e022b70c105eb5c`,
`51584646ce6d6e57` and `ad6d5ec35e8349ae` among them) share work inside a warp: each pass takes a ballot and reads
"lane k of my 32-lane half" with one shuffle for each of the 32 lanes. Turnip pins the fragment stage to 64 lanes,
where those shuffles are slow. Patch 4 named the two such shaders that the character creator uses in the game's
profile. The game has 498 of them among its 26,555 pixel shaders: 34, 66 or 98 `OpGroupNonUniformShuffle` each (two
modules have 33 and 64). In the three I read that is one, two or three passes of 32 in the entry function, plus one
in each of the translator's two shuffle helpers. None of the game's other pixel shaders has more than two.

### Fix

General, in the Android host, on Turnip. At module creation (`single_lane` in `vka_shader.c`) a pixel shader with 32
or more `OpGroupNonUniformShuffle` (`vka_spv_ps_warp_dedup` in `vka_spvpatch.c`) takes the one-invocation rewrite that
the profile's rows already gave the two (`vka_spv_subgroup_single`, unchanged). As one invocation each fragment does
its own work.

- `DM_VK_PS_DEDUP_ONE_LANE`: 1 on Turnip, 0 elsewhere.
- The profile's `subgroup_one_lane <key> turnip` rows still work, and are the way to name a shader the rule does
  not find.
- Only those modules change, so no shader library is rebuilt.

A limit I know of and did not remove. These shaders also read their quad neighbours through the translator's shuffle
helper (lanes ^ 1, ^ 2 and ^ 3: differences across the quad, and a quad minimum). As one invocation each such read
returns the fragment's own value, so such a difference comes out 0. That was already so for patch 4's two shaders. I
saw no difference in the pictures I compared, but a 640x360 capture would not show a small change in texture detail
or in the highlights.

### What was checked

- `dm/host/tests/t_android_spv_ps_dedup.c` (new), written first and seen failing: pixel shaders with 32, 34 and 98
  shuffles are found; ones with 0, 2 and 31, one with 40 `ShuffleXor` and no plain shuffle, and a compute and a
  vertex shader with 64 are not. The modules it builds pass `spirv-val`.
- The function over the game's own library on the Mac: it finds the 498 and none of 2,268 other pixel shaders (every
  twentieth). The rewrite takes all 498, and each result passes `spirv-val --target-env vulkan1.3`. Persona 3
  Reload's prebuilt library has no pixel shader with more than one shuffle.
- On the device (AYN Thor Max, Adreno 740, Turnip 27.0.0-R2, the whole shader library), one build, standing at the
  start of the first field without touching the stick:

  | | `DM_VK_PS_DEDUP_ONE_LANE=0` | Default (rule on) |
  |---|---|---|
  | Frame rate, 15 s averages | 9.0, 9.0, 9.0 | 13.4 to 13.6 (five averages) |
  | GPU time a frame, median | 110.2 ms (22 frames) | 72.8 ms (33 frames) |
  | of it render passes | 67.0 ms | 29.5 ms |
  | of those the 29-draw G-buffer pass | 39.9 ms | 2.2 ms |
  | of it compute dispatches | 33.4 ms | 33.6 ms |

  The log of the run with the rule on has the "rewritten as one-invocation subgroups (a pixel shader's per-warp dedup
  pass on Turnip…)" lines, the control's has none. The field looks the same in both.
- The opening, between one and two minutes after the creator's confirm, 15 s averages: 14.4, 14.2, 16.8, 21.8 and
  17.3 fps on the patch 5 build; 22.1, 21.6, 26.9, 27.5 and 21.6 with the rule. Two different builds here, not a
  switch. A capture of the same moment looks the same on both.
- Edit Ranger is the same with the rule and without it (GPU frames of 25.6 and 25.7 ms, 38 fps), as expected: its
  two shaders were already named in the profile.
- Two checks made on the build just before I gave the rule its own counter for log lines (the rule itself is the
  same): I walked a few steps in the field, and the ranger moves and the picture stays right; and Persona 3 Reload
  starts and reaches its first prompt at 59.6 fps with no rewrite line for this rule in its log.
- Extracts of the two field logs are in [`logs/`](logs/): `mhs3-first-field-patch6.txt` and
  `mhs3-first-field-patch6-control.txt`.
- `test_docs`, `test_env_switches`, `test_advanced_settings`, `test_android_advanced`, `test_subgroup_one_lane`,
  `test_game_profile` and the neighbouring host tests pass. The host C tests ran without the address sanitizer, as
  before.

A picture of the field on the device: [`images/mhs3-first-field-patch6.png`](images/mhs3-first-field-patch6.png).
It is linked and not shown here because it is from the start of the game.

### What was not checked

- Play beyond the first steps in the field. Each run stopped there and its save was deleted.
- What the lost quad reads change in the picture, beyond comparing captures.
- Any other game with such shaders, any GPU but the Adreno 740, and Qualcomm's driver (the rule is off there).
- A long session.

### Applying it

```bash
git apply patches/0006-pixel-shader-warp-dedup-one-lane.patch
```

It needs patches 1 to 5 first. It is host code, a test and docs only: rebuild the app, nothing else.

### For the maintainers

- Patch 4's two profile rows are now covered by the rule on Turnip. I left them in: they still apply with
  `DM_VK_PS_DEDUP_ONE_LANE=0`.
- If you would rather not key on an instruction count, the translator knows a dedup pass when it emits one and
  could flag the shader at build time.
- The better fix would keep the quad reads: run the dedup as one invocation and turn the helper's reads at lanes
  ^ 1, ^ 2 and ^ 3 into quad swaps, which the Adreno has natively. It is more than swapping one instruction: the
  shaders also use the lane's place in its quad (`lane & 3`) for the sign of a difference, and the one-invocation
  rewrite makes the lane 0. I have not written it. (Patch 7 does it: section 7.)
- What is left of the field's 73 ms: the compute dispatches (33 ms, the largest step 6.5 ms for about 195
  dispatches of `16a59c2a7337be50`), a pass of 24 draws at 12.4 ms whose pixel shaders (`234151a05453948e`,
  `d919cb3011bb396b`) have no subgroup operations, and 9 ms in steps with nothing recorded. I have not looked into
  any of the three. (Section 7 does, and corrects this: the pass's pixel shaders do have subgroup operations. I had
  looked up the wrong shaders.)

## 7. Monster Hunter Stories 3: the first field at 17 fps (more shaders that work per warp, and the quad reads kept)

### Symptom

With patches 1 to 6 the game stands at 13.5 fps at the start of its first field. The GPU is busy 72.8 ms a frame
there: 33.6 ms in compute dispatches, 29.5 ms in render passes and 9.0 ms in steps with nothing recorded. The two
largest single costs are about 195 dispatches a frame of one compute shader (`16a59c2a7337be50`, 6 ms) and one
632x356 render pass at 12.4 ms: the draws that the game's mesh shaders make. And patch 6 left a known limit: its 498
pixel shaders lost their reads across the quad.

### Cause

Three things, all about shaders written for 32-lane warps.

1. **Compute shaders that reduce per warp.** RE Engine's culling and binning compute shaders group a warp's lanes by
   key, OR each group's bits together through one constant-lane shuffle for each of the warp's 32 lanes, and let the
   group's leader do one atomic. `16a59c2a7337be50` has 257 `OpGroupNonUniformShuffle`, 24 ballots and 4 atomics.
   Turnip has no shuffle instruction, so compute shaders there take the library's second module, where every shuffle
   is a write, a barrier and a read of workgroup memory (upstream's `DM_VK_SHUFFLE_LDS`). That is a good trade for a
   few shuffles and a bad one for hundreds. The game has 1,182 such shaders among its 8,621 compute shaders.
2. **Pixel shaders that test their warp.** The pixel shaders of the 12.4 ms pass test whether their whole warp holds
   one value before a write: ballots, the leader's lane from the ballot, and the leader's value read by one shuffle
   at that computed lane. Pinned to 64 lanes on Turnip, that one shuffle is a loop of rotates in every fragment.
   `f320bd51175c4096` is one of them (2 shuffles, 6 ballots). 5,380 of the game's 26,555 pixel shaders have a
   shuffle beside a ballot and fewer than 32 shuffles. Section 6 said the shaders of this pass have no subgroup
   operations. That was wrong: the profiler lists a mesh draw's pixel shader under a key of the mesh emulation, and
   I looked up the wrong shaders.
3. **The quad reads.** The one-invocation rewrite that patches 4 and 6 use makes every subgroup read return the
   fragment's own value, the reads of its three quad neighbours included, so a difference across the quad came out
   0.

### Fix

General, in the Android host, on Turnip. No shader library is rebuilt: only modules change, when they are created.

- **Compute** (`DM_VK_CS_DEDUP_ONE_LANE`: 1 on Turnip, 0 elsewhere). A compute shader whose base module has 32 or
  more `OpGroupNonUniformShuffle`, a ballot and an atomic (`vka_spv_cs_warp_dedup` in `vka_spvpatch.c`) takes its
  base module with its subgroup operations run as one invocation (`vka_spv_subgroup_single`, unchanged). The
  reduction only saves atomics: as one invocation each lane does its own, and the union is the same. A task or mesh
  shader is never taken, nor a compute shader without an atomic. One that also waits on other workgroups keeps
  patch 5's fair scheduling.
- **Pixel, the rule** (`DM_VK_PS_DEDUP_ONE_LANE`, as in patch 6). `vka_spv_ps_warp_dedup` now also takes a pixel
  shader with a shuffle beside a ballot. One that shuffles and takes no ballot (a plain derivative exchange: 11,675
  of the game's) is not taken.
- **Pixel, the rewrite** (`DM_VK_PS_DEDUP_QUAD`: 1 by default; 0 gives patch 6's form). The rule's shaders are now
  rewritten as a subgroup of the fragment's own 2x2 quad (`vka_spv_subgroup_quad`, new): the lane reads `lane & 3`,
  a ballot is the predicate's bit at that index, a read through the translator's derivative helper becomes
  `OpGroupNonUniformQuadBroadcast` at its index, and every other shuffle returns the fragment's own value. So the
  work across the warp runs for a warp of one, and the derivatives read the real neighbours, helper invocations
  included. Upstream already reads in-quad shuffles this way in every pixel shader (`vka_spv_quad_shuffle`), so that
  a lane's low two bits are its place in the quad is not a new assumption. A module the rewrite refuses (it reads the
  subgroup's size, a subgroup mask or its subgroup's number, or hands the lane input to a function) takes the
  one-invocation form: 19 of the game's 5,878.

This lifts the limit that section 6 named: the 498 shaders of patch 6 keep their quad reads too (493 of them have
some).

### What was checked

- Three host tests, each written first and seen failing: `t_android_spv_cs_dedup.c` (new: compute shaders with 32,
  33 and 257 shuffles beside ballots and atomics are found; ones with 31, 2 and 0 shuffles, without a ballot or
  without an atomic, and the same module under a pixel, vertex or mesh entry point are not),
  `t_android_spv_subgroup_quad.c` (new: the rewrite and each refusal), and `t_android_spv_ps_dedup.c` (the widened
  rule). The modules they build pass `spirv-val`.
- The functions over the game's own library on the Mac. Compute: the rule finds 1,182 of 8,621 (1,184 have 32 or
  more shuffles, two of them no atomic); the rewrite takes all of them, and the 316 results I validated pass
  `spirv-val`. Pixel: the rule finds 5,878 of 26,555 (the 498 and 5,380 more); 5,859 are rewritten as a quad
  subgroup and 19 refused; 4,451 get quad reads; the 947 results I validated pass `spirv-val`. Persona 3 Reload's
  prebuilt library: 4 of 1,026 pixel shaders and 48 of 802 compute shaders, all rewritten, all valid.
- On the device (AYN Thor Max, Adreno 740, Turnip 27.0.0-R2, the whole shader library), standing at the start of the
  first field without touching the stick. The first column is the patch 6 build; the other three are one build of
  this patch with one switch changed. All four drew the same frame (195 dispatches of `16a59c2a7337be50`).

  | | Patch 6 build | `DM_VK_CS_DEDUP_ONE_LANE=0` | Default | `DM_VK_PS_DEDUP_QUAD=0` |
  |---|---|---|---|---|
  | Frame rate, 15 s averages | 13.5 | 15.4 to 15.5 | 16.9 to 17.0 | 16.9 to 17.3 |
  | GPU time a frame, median | 72.8 ms | 63.3 ms | 57.6 ms | 57.2 ms |
  | of it render passes | 29.5 ms | 21.4 ms | 21.1 ms | 20.7 ms |
  | of those the mesh draws' pass | 12.4 ms | 6.7 ms | 6.7 ms | 6.6 ms |
  | of it compute dispatches | 33.6 ms | 32.6 ms | 27.4 ms | 27.1 ms |
  | of those the `16a59c2a7337be50` step | 6.5 ms | 6.1 ms | 3.4 ms | 3.4 ms |

  So the pixel rule gives 13.5 to 15.5 fps, the compute rule 15.5 to 17.0, and the quad form costs nothing that
  shows. The G-buffer pass of patch 6 (29 draws) takes 2.4 ms in the quad form and 2.2 ms as one invocation.
- The world loaded in each of the 7 starts of this patch's builds that I took through the creator, and there was no
  crash line and no "isn't responding" box in any of them. Two of them logged one red line 220 s in, with the game
  going on ("Still open" has it).
- Persona 3 Reload on the build with patches 7 and 8 (4 of its pixel shaders and 48 of its compute shaders are
  under the rules; the log shows both rewrites): it starts, plays its opening at 59 fps and loads a save, and the
  first room looks as before at 33.0 fps with the GPU busy 29.6 ms a frame (31.9 fps and 30.6 ms in the same room
  on the patch 4 build). Extract: [`logs/persona3-patch8.txt`](logs/persona3-patch8.txt).
- Edit Ranger on the build with patches 7 and 8: 42.5 to 42.7 fps with the GPU busy 22.6 ms a frame (38 fps and
  25.6 ms on the patch 6 build). I did not separate which of the two patches gives that.
- Extracts of the three field logs are in [`logs/`](logs/): `mhs3-first-field-patch7.txt`,
  `mhs3-first-field-patch7-compute-rule-off.txt` and `mhs3-first-field-patch7-quad-off.txt`.
- `test_docs`, `test_env_switches`, `test_advanced_settings`, `test_android_advanced`, `test_subgroup_one_lane`,
  `test_game_profile` (101 tests) and the neighbouring host tests pass. The host C tests ran without the address
  sanitizer, as before.

A picture of the field on this build: [`images/mhs3-first-field-patch7.png`](images/mhs3-first-field-patch7.png).
It is linked and not shown here because it is from the start of the game.

### What was not checked

- What the kept quad reads change in the picture. The captures with the quad form and without it look the same at
  1000 pixels wide, standing still.
- Motion. Every measurement and capture is of the ranger standing at the field's start.
- Play beyond the first steps in the field. Each run stopped there and its save was deleted.
- Any other game with such shaders beyond that one start of Persona 3 Reload, any GPU but the Adreno 740, and
  Qualcomm's driver (both rules are off there).
- A long session.

### Applying it

```bash
git apply patches/0007-warp-rules-compute-and-quad.patch
```

It needs patches 1 to 6 first. It is host code, tests and docs only: rebuild the app, nothing else. The first start
after it prepares the changed shaders again.

### For the maintainers

- Both rules key on instruction counts in the module. The translator knows a per-warp reduction, a warp-uniform test
  and a derivative exchange when it emits them, and could flag the shader at build time instead.
- The compute rule is only right where the reduction's atomic gives the same result done once per lane (an OR into
  shared memory). I read that in the shaders I looked at and did not prove it for all 1,182; the picture and the
  dispatch counts are the same with the rule and without it. A compute shader that counts with its atomic (an
  allocator: one `OpAtomicIAdd` for the warp's leader) would allocate once per lane instead. I did not sort the
  1,182 by what their atomics do.
- What is left of the field's 57.6 ms, largest first: the mesh draws' pass (6.7 ms) and the step before it that runs
  that batch's mesh shaders as compute (6.1 ms, listed under "nothing recorded" because the profiler does not count
  the emulation's own dispatches; until 24 Dec this line called it the step that drains the batch and its full
  barrier, which was wrong, see "Still open"), a step of 274 small dispatches with `c6acc40e48366c6d` first among
  them (3.5 ms; that shader has no subgroup operations), the `16a59c2a7337be50` step (3.4 ms),
  `c9946eed657d40bd` (3.0 ms: 920 workgroups of 16x16, one shuffle, 12 ballots, an allocating atomic: not under the
  rule), a G-buffer pass of 178 draws (2.9 ms) and `6d39d8e056ca5c4c` (2.8 ms, under the rule with no gain). About
  900 dispatches a frame in all.

## 8. Monster Hunter Stories 3: the blinking blocks on the ground (pool reads at a per-pixel ID need NonUniform)

### Symptom

With patches 1 to 7, rows of small dark blocks sit along the edges where two materials of the ground meet (snow
against grass, the edge of a shadow), and they blink while the camera and the scene stand still. Each is about 8
pixels of the 632x356 render target wide and 4 to 8 high, one every 16 pixels. The rest of the picture is right.
"Still open" has listed them since patch 6. The same strip of ground before and after this patch, three times
enlarged:

![The same strip of ground before and after patch 8](images/mhs3-ground-blocks-patch8-before-after.png)

### Cause

A pool read indexes two descriptor arrays: the texture pool (set 1, binding 0, 1,048,576 sampled images) and the
sampler pool (binding 1, 4,096 samplers), with the texture ID and the sampler ID of a handle. This game draws many
materials with one draw, so its shaders work the handle out per pixel: the material shaders load it from a storage
buffer at an index that comes from a pixel input (`0054d0cc6c72ea3b` is one), and others pick between two handles
with an `OpSelect` (`f320bd51175c4096`).

Vulkan lets a driver take a descriptor array's index as the same for every invocation it runs together, unless the
access is decorated `NonUniform`. The library's modules have no such decoration on their pool reads. Your
`docs/reference/shaders.md` names that as an open point under "Arrays of 8,192 handles in a uniform buffer". Adreno
shades fragments in waves of 8x8 pixels. A wave that straddled two materials sampled one pixel's texture for all of
its pixels, and which pixel changed with the frame's jitter. It is the same cause, in another descriptor array, as
the dark 8x8 blocks that `dm/games/0100F7E00C70E000/README.md` describes for a shadow-map array.

Before finding this I ruled out the per-warp rules (the blocks stay with each of `DM_VK_PS_DEDUP_ONE_LANE`,
`DM_VK_CS_DEDUP_ONE_LANE` and `DM_VK_PS_DEDUP_QUAD` at 0), the one compute shader of 16x16 workgroups that works in
tiles of that size (`c9946eed657d40bd`, run as one-invocation subgroups) and dispatch order (a full barrier after
every dispatch, `DM_VK_DISPATCH_ORDER=1`, set live in the field).

### Fix

General, in the Android host. No shader library is rebuilt: modules change when they are created
(`vka_shader.c` `lib_words`).

- `vka_spv_pool_nonuniform` (`vka_spvpatch.c`, new) decorates every pool read whose ID is not a constant and not
  computed from constants and uniform-block values: the access chain, the handle loaded through it, and the
  `OpSampledImage` or `OpImage` made of it. It declares `ShaderNonUniform`, `SampledImageArrayNonUniformIndexing`
  and `SPV_EXT_descriptor_indexing`. Every stage.
- It needs `shaderSampledImageArrayNonUniformIndexing`. A device without it keeps its modules and says so once in
  the log.
- `DM_VK_POOL_NONUNIFORM` (restart; default 1): 0 leaves the modules as built.
- It is the rewrite your compute loader already gives the c2 handle arrays of set 0
  (`vka_spv_sampled_nonuniform`). I moved that function's body into one shared helper that takes the set and the
  bindings, so both use it.
- One change reaches your set 0 path: the test for "this index is uniform" now also follows a select, comparisons,
  logic and a `GLSL.std.450` function of constants and uniform values. The translator clamps a pool ID with `UMin`,
  and without this every clamped uniform ID would count as per-pixel. So a set 0 index that is a `UMin` or a select
  of uniform values is no longer decorated. `t_android_spvpatch` passes unchanged.

### What was checked

- `t_android_spv_pool_nonuniform.c` (new), written first and seen failing against a stub that returns NULL (5
  failures), then passing. Decorated: a per-pixel ID, a per-pixel select of two handles, a per-pixel sampler ID
  alone (the texture side stays undecorated). Left alone: a constant, a uniform-block word, that word masked and
  clamped, a select on a uniform condition, and arrays in another set or at other bindings. A second pass over a
  rewritten module changes nothing. A truncated or malformed module returns NULL. The modules pass `spirv-val`.
- The function over the game's own library on the Mac (45,858 shaders, base modules). It rewrites 14,588 of them:
  11,054 of the 11,057 pixel shaders with a dynamic pool read, 1,874 of 1,925 compute, 1,459 of 1,464 vertex, all
  173 mesh, 27 tessellation evaluation and 1 geometry. In the pixel shaders that is 671,776 decorations on 319,918
  access chains. I ran 584 of the rewritten modules through `spirv-val`: none that was valid before is invalid
  after (11 are rejected before the rewrite too). Persona 3 Reload's prebuilt library: 74 compute shaders
  rewritten (798 decorations on 318 chains), no pixel or vertex shader; the 15 I validated pass.
- On the device (AYN Thor Max, Adreno 740, Turnip 27.0.0-R2), standing at the start of the first field without
  touching the stick, 16 captures one second apart, the patch 7 build against this one:

  | | Patch 7 build | Patch 8 build |
  |---|---|---|
  | Rows of blocks along the snow and shadow edges | there, blinking | gone |
  | Pixels that flip by more than 30, three times or more | 0.7 % | 0.3 % |
  | The same, six times or more | 0.1 % | 0.0 % |
  | Lower half of the picture, outside the character's column: worst of 14 regions | 2.9 % | 0.0 % |
  | Frame rate, 15 s averages | 16.9 to 17.0 | 17.0 to 17.2 |
  | GPU time a frame, median | 57.6 ms | 57.1 ms (29 frames, 54.6 to 59.3) |

  What still flips on the new build is the character's own idle animation (4.0 % and 2.1 % of the two regions it
  stands in; 3.9 % and 2.3 % before) and leaves in the tree tops (0.7 % and 0.4 %).
- So the decoration costs nothing that shows on Turnip, though nearly every shader with a pool read gets it. I read
  why in Mesa's source: ir3 puts a non-uniform flag on the sample instruction (`IR3_INSTR_NONUNIF`) rather than
  looping, and drops the flag where it can prove the index uniform.
- Start-up: the first start after the change compiles every pipeline again, since every module's bytes change. The
  boot hold for the 982 pipelines of the prewarm list took 254 s on the first start, 22 s on the second and under a
  second from the third.
- Persona 3 Reload on this build: it starts, loads a save, and its first room looks as before at 33.0 fps (section
  7 has the numbers). Edit Ranger: 42.5 to 42.7 fps.
- No crash line and no "isn't responding" box in the starts of this build. The field run logged the red line that
  "Still open" describes.
- `test_docs`, `test_env_switches`, `test_advanced_settings`, `test_android_advanced`, `test_subgroup_one_lane` and
  `test_game_profile` (101 tests), `docs_symptoms.py --check`, and the neighbouring host tests
  (`t_android_spvpatch`, `t_android_spv_ps_dedup`, `t_android_spv_cs_dedup`, `t_android_spv_subgroup_quad`,
  `t_android_spv_cs_fair`, `t_android_spv_kill_demote`) pass. I built the host tests with the undefined-behaviour
  sanitizer only: with the address sanitizer the test binary hangs at its `spirv-val` call on my Mac, so the
  Makefile's own rule has not run here.
- Extract of the field log: [`logs/mhs3-first-field-patch8.txt`](logs/mhs3-first-field-patch8.txt).

A picture of the whole field on this build:
[`images/mhs3-first-field-patch8.png`](images/mhs3-first-field-patch8.png). It is linked and not shown here because
it is from the start of the game.

### What was not checked

- Motion. Every capture is of the ranger standing at the field's start.
- Qualcomm's driver, where the decoration may cost something, and a device without the feature.
- Any game but these two, any GPU but the Adreno 740, and a long session.
- Vertex, compute and mesh shaders one by one: I looked at the picture and at pixel shaders. Their pool reads get
  the same decoration and nothing changed that I could see.

### Applying it

```bash
git apply patches/0008-pool-reads-nonuniform.patch
```

It needs patches 1 to 7 first. It is host code, a test and docs only: rebuild the app, nothing else. Expect the
first start to sit at its shader hold for a few minutes.

### For the maintainers

- This closes the open point in `docs/reference/shaders.md`, and the patch edits the two "Open" lines that name it
  ("Arrays of 8,192 handles in a uniform buffer" and the entry on shaders over the binding range). The pool base
  point in the first of them is untouched.
- The rewrite decorates everything it cannot show to be uniform. That is the safe side, and free on Turnip. On a
  driver where `NonUniform` costs, the translator could mark the IDs that really differ per invocation at build
  time instead, since it knows where each handle comes from.
- The decoration could go into the library build instead of the loader. I kept it in the loader so that no library
  has to be rebuilt and a switch can turn it off.

## Still open on Monster Hunter Stories 3

Not fixed here, so nobody takes these patches for "the game works". With patches 1 to 8 the character creator draws
right, the world loads, the opening plays, and the first field draws right and can be walked in. It is too slow to
play: 17 fps standing at the field's start. I have not gone further than a few steps there.

- **The field is slow.** 17 fps standing at its start, with the GPU busy 57 ms a frame: 27 ms in compute dispatches
  (900 to 1,100 a frame), 21 ms in render passes and 8 ms in steps with nothing recorded. 30 fps would need about 33
  ms. The GPU was at its top clock there (680 MHz, 99 % busy), so it is the work, not the governor. The game renders
  at 632x356. The opening runs at 21 to 28 fps in its second minute; I skipped the rest of it. Where the time goes,
  measured on 24 Dec (extracts in [`logs/`](logs/): `mhs3-first-field-patch8-scissor.txt`,
  `mhs3-first-field-patch8-split.txt`, `mhs3-first-field-patch7-dispatch-order.txt`):
  - **Pixel work, about 16 ms.** With `DM_VK_XP_SCISSOR=1` (every draw's scissor cut to one pixel, a diagnostic) the
    passes fall from 20.3 to 4.6 ms and the frame from 60.3 to 43.6 ms (medians of 47 and 32 listed frames; listing
    the steps costs about 3 ms a frame). The visibility pass (two `R32G32_UINT` targets and depth, 60 draws) falls
    from 6.9 to 0.6 ms: its time is its pixel shaders, not the vertex side of the emulated mesh draws. With each
    draw its own step (`DM_VK_GPUPROF_SPLIT=1`), the frame's most expensive draws are emulated mesh draws with the
    pixel shaders `be65f004481a13cd` (2 draws, 3.8 ms), `96314a47406e074f` (2 draws, 2.0 ms), `63a9117bcd401a52` (5
    draws, 1.9 ms) and `d8924d31c65bd0be` (4 draws, 1.2 ms); every other pair is under 0.7 ms. The first two are the
    primitive-ID forms of `f320bd51175c4096` and `db7407121f285414`: alpha-tested, with two pool texture reads and
    guest memory loads, and among the per-warp shaders patches 6 and 7 rewrite. I take those two to be the
    visibility pass's (5.8 of its 7.3 to 7.5 ms in the split frames); the list is by shader pair for the whole
    frame, not by pass, so that is an inference. The two G-buffer passes fall from 3.0 to 0.2 ms (37 draws) and from
    2.8 to 1.3 ms (178 draws).
  - **The mesh shaders, run as compute: about 7 ms**, nearly all of it in one batch (6.0 to 6.6 ms in every listed
    frame), the batch the visibility pass draws. It is listed under "steps with nothing recorded" because the
    emulation's own dispatches are not counted as dispatches. **Correction:** until 24 Dec this page called that
    step "the step that drains the mesh batch" and "the full barrier after the batch's dispatches". That was my
    misreading of the profiler's marks: the step that ends at a batch's last barrier (`memu_bar(1)`, listed as
    `vka_memu_draw.inc:113` in my tree) holds the batch's mesh dispatches. Barriers themselves are cheap here, about
    4.5 µs each. The scissor does not change this step (7.1 against 6.9 ms), as expected of compute.
  - **The game's own compute dispatches: 25 to 30 ms.** Timed one dispatch a step (`DM_VK_DISPATCH_ORDER=1`, patch 7
    build, frame 12061: 1,119 dispatches, 29.1 ms): 448 dispatches take under 10 µs each (2.9 ms together), 495 take
    10 to 20 µs (6.7 ms), 131 take 20 to 100 µs (8.4 ms) and 45 take 100 µs or more (11.2 ms). No shader stands out.
    The largest: `16a59c2a7337be50` (195 dispatches, 2.75 ms), `5842944d12c98494` (24, 2.1 ms), `6d39d8e056ca5c4c`
    (31, 1.9 ms), `8046f42d2d814640` (18, 1.6 ms), `a37522f724632985` (14, 1.5 ms), `ae033420938fb5c4` (1, 1.2 ms),
    `9d5de89b049f5915` (17, 1.0 ms); about 190 shaders share the rest. The floor is 5 to 7 µs a dispatch, about 6 ms
    a frame.
  - **What that adds up to.** With the pixel work gone entirely the frame would still be about 44 ms (23 fps), so 30
    fps needs the compute side down by about a third as well. I have no single change that does either.
  - The game's mesh programs, counted from the library: 867, none with a task shader, all 32x1x1 with at most 64
    vertices and 64 primitives. 814 write a primitive ID, so the emulation draws them unindexed (192 vertices a
    workgroup); 53 are drawn indexed. The scissor run says that vertex side is not where the time is (0.6 ms for the
    whole visibility pass), so drawing them indexed would gain little.
  - Ruled out besides: un-pinning the subgroup size (Turnip picks the wave size from the shader's register use and
    its workgroup size, `ir3_nir_set_threadsize` and `ir3_should_double_threadsize`), and the slow shuffle form in
    the mesh programs (0 or 1 shuffle each).
  - **Another Turnip build, tried once, is no faster.** Everything above is on `Turnip 27.0.0-R2` (Mesa
    27.0.0-devel, git-2648b2059f). `Turnip v27.0.0-R4` (git-da3f9ea9b1, StevenMXZ's build of 13 Dec) on the same
    app, library and place: 16.8 to 16.9 fps, and 58.3 ms of GPU time in a listed frame against 59.9 and 60.0 on R2
    (passes 19.8 against 20.1 ms, dispatches 29.5 against 30.1, nothing recorded 8.6 against 8.9; medians of 25, 24
    and 79 frames). That is under 3 % less GPU time, and the frame rates of runs on R2 alone differ by more (16.1 to
    17.2 fps). The picture is right and all 982 start-up pipelines were made. R4 reports no mesh shaders on the
    Adreno 740 either, so the mesh draws go through compute on both. Extract:
    `logs/mhs3-first-field-patch8-turnip-r4.txt`. Other builds (Mr. Purple's among them) are not tried.
- **Motion is unverified.** Every measurement and capture is of the ranger standing still.
- **The picture brightens over the first seconds in the field.** Its mean brightness goes from about 105 to 118 (of
  255) over the first 8 seconds after arriving, with patch 8 and without it. I do not know whether that is the
  game's own exposure settling or a fault.
- **A red line about the virtual pools, in some runs.** `vk: virtual pools: the unbind of 1744 pages before their
  memory is freed was not seen done (a GPU hang, or the wait ran out)`, once in a run, during the opening (219 s
  into the run in the two I timed), and the game goes on. It is in 3 of the 8 field runs of the patch 7 and 8
  builds and in some runs of earlier builds. Not looked into.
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
  Not seen in the 5 starts of the patch 5 builds or the 4 of the patch 6 builds either, nor in the logs I kept of
  the patch 7 and 8 builds (about 20 starts), which says little.
- The character creator runs below 60 fps. Edit Ranger's main view reads 42.5 to 42.7 fps on the patch 8 build (GPU
  frames of 22.6 ms); it read 38 on the patch 6 build and 44.5 to 45.1 on the patch 4 build, and I have not found
  out what differed.
- 5 shaders do not translate: 3 mesh programs (stage memory mode `0xb800`) and 2 pixel shaders (Ampere `cbc`).
- Seen in the logs and not looked into: a storage buffer bound at an address that is not guest memory
  (`0x3f8000003f800000`, two floats where an address should be; pixel shader `10bfddef4f9dbcc3`), a compute shader
  that is not retyped (`b5f67feab2ff1c87`), `ClearTexture with channel mask 0x7`, skipped, and "indirect draws: outside
  vertex shaders, the driver segment's base instance (c0 + 0x644) reads the record's, not the GPU's".
- Unimplemented NVN calls seen in the log: `nvnCommandBufferSetProvokingVertexMode`,
  `nvnWindowGetNumActiveTextures`, `nvnQueueBuilderGet{Control,Compute,Command}MemorySize`,
  `nvnCommandBufferSetFloatBlendClamp`.

**Status, 24 December 2026.** The work on this game stops here for now: at 17 fps it is not playable on this
device, and the game is off it again. The patches, the logs and the measurements stay as they are. For whoever goes
on, the breakdown under "The field is slow" above is the place to start.

## Pokémon Pokopia on the same build

Not a patch: a second Switch 2 game run on the patch 8 build, to see what the patches do to a game they were not
written for. Pokémon Pokopia (title ID `0400A3A01EE4C000`, v2.0.1a) plays at 54 to 60 fps in its first area on the
AYN Thor (Snapdragon 8 Gen 2, Adreno 740, Turnip 27.0.0-R2, Android 13), with a picture that looks right.

### What was checked

- The pack: all 8,189 of the shaders the packer selects convert (1,240 compute, 5,844 pixel, 1,105 vertex), and
  all 8,253 modules of the library validate.
- One start from no save, 24 December, about seven minutes: the language screen, the opening, the character
  maker, the load into the world, and the first area with the player under control.
- Frame rate, as the log's 15 second averages: 58.6 to 60.2 fps from the language screen through the opening and
  the character maker; one average of 3.1 fps across the load into the world (about 15 s); 59.3 fps standing in the
  first area; 53.6, 59.5, 58.9 and 59.2 fps while walking and turning the camera for 40 s.
- The picture looked right in every screen I looked at: nothing missing, no wrong colours, no blinking.
- 430 graphics and 35 compute pipelines were made and none failed. No crash line, no GPU hang, no "isn't
  responding" box. The game's process held 7.8 GB at the end, with 6.1 GB of the device's 15.6 GB still available.
- Of the Turnip rules in these patches, one fired: patch 7's compute rule (`DM_VK_CS_DEDUP_ONE_LANE`), on three
  shaders (`2118ab534fac88c6`, `d389007236d895f6`, `77b2dbf12350f983`). Patch 5's fair scheduling, the pixel-shader
  rules of patches 6 and 7 and patch 8's `NonUniform` decoration logged nothing for this game.
- Red lines: 9, of two kinds. One `block-linear texture serial … cannot be copied back into its storage: the CPU
  reads what it held` at the start, and 8 `texel buffer binding: texture ID … is no buffer texture with storage:
  bound as null` in three frames of the load into the world (4 shaders, 3 texture IDs). I did not look into
  either, and saw no fault in the picture that I could put down to them.
- Persona 3 Reload on the same app build (its game list now Persona and Pokopia): it reaches its first prompt at
  59.5 fps with no red line.

Extracts: [`logs/pokopia-first-area-patch8.txt`](logs/pokopia-first-area-patch8.txt),
[`logs/persona3-after-pokopia-build.txt`](logs/persona3-after-pokopia-build.txt).

### What was not checked

- The game on a build without these patches. So I do not know which of them it needs, whether its shaders all
  convert on the unpatched branch, or whether the three rewritten compute shaders change its speed.
- Anything past the first few steps in the first area: no long session, no later areas, no saving and loading
  (the test save was deleted afterwards).
- Any other driver or device.

## Tools and extras

- [`tools/`](tools/README.md): the scripts behind the numbers here (the log extractor that made the 24 December
  extracts, GPU time by compute shader, the mesh batches' steps, two censuses of a shader library's subgroup
  operations, the mesh layouts), and how to try another GPU driver on one game without touching the others.
- [`extras/`](extras/README.md): the throwaway diagnostics that were compiled in while the world-load hang was
  being found, as one patch against the tree after patch 4. Not a fix and not to be applied as it is; its dispatch
  record for the GPU hang report may be worth lifting out.

## Licence

MIT, like the files the patches change (Banana Native and nxnative, and Ryujinx's shader translator). See
[LICENSE](LICENSE).
