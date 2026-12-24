# Extras

Not fixes, and not meant to be applied as they are.

## `diagnostics-after-patch-4.patch`

The throwaway diagnostics that were compiled in while the world-load hang (section 5 of the main README) was being
found. Against the tree after patch 4; it does **not** apply to the tree after patch 8 (two hunks of
`vka_shader.c` fail, and its `DM_VK_CS_FAIR` part became patch 5). Host code only (`dm/gfx/vk_android` and
`hle_nvn.c`). It was built and run on the device only on that tree.

What may be worth lifting out of it:

- **The dispatch record** (`DM_VK_CRUMBS=2`, `vka_draw.c`): for each compute program, what its last four dispatches
  were given (group counts, an indirect dispatch's arguments as the CPU read them, every binding record, the first
  16 bytes of a guest-memory binding and the sparse pool it lies in), printed with the GPU hang report. A hang report
  names the dispatch the GPU did not get past; this says what that dispatch ran on, beside the same program's
  dispatches before it.
- `DM_VK_DISPATCH_GROUPS_KEY=<n>:<key>[,...]` or `<n>:*128` (live): the named compute shaders' dispatches (`*128`:
  every subgroup shader's dispatch of 128x1x1 groups) run at most `n` groups in x. It gave section 5's "limited to N
  workgroups: 1 to 12 end, 14 sometimes, 16 never".
- `DM_VK_VPOOL_EAGER=1`: every sparse pool with a mapped page gets its GPU side at the start of the next
  submission, not at the first binding in it.

The rest are spikes, named `SPIKE` in their comments, behind section 5's "not the cause" list: the subgroup barriers
taken out of every library module (`DM_VK_SPIKE_NOBAR`: it hangs sooner), compute subgroup shaders pinned to 128
lanes (`DM_VK_SPIKE_CS_PIN128`: the same hang), `VK_KHR_shader_maximal_reconvergence` for the subgroup modules
(`DM_VK_MAX_RECONV`), named shaders kept on the base module (`DM_VK_SHUFFLE_LDS_NOT`), and a watch on one shader's
written storage memory (`DM_VK_BB_WATCH`). The last three are in the patch as they were tried; the main README does
not report a result for them, so take none from here.
