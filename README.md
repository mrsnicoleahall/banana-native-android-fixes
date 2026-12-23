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

## Licence

MIT, like the files the patches change (Banana Native and nxnative, and Ryujinx's shader translator). See
[LICENSE](LICENSE).
