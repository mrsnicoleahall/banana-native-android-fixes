// mesh_layouts.c <dmsh_vk.lib>: each task / mesh module's layout as the mesh emulation reads it (vka_memu_layout_of) and the record words of a draw of it
#include "../../gfx/vk_android/vka_memu_spv.h"
#include "../../gfx/vk_android/vka_memu_abi.h"
#include "../../gfx/vk_android/vka_spvpatch.h"
#include "../../gfx/vk_android/vka_shlib.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
    char err[256]; vka_shlib S; if (argc < 2 || !vka_shlib_open(&S, argv[1], NULL, NULL, NULL, NULL, err, sizeof err)) { printf("open: %s\n", err); return 1; }
    for (uint32_t i = 0; S.h && i < S.h->entry_count; i++) {
        const dmsh_vk_entry *e = &S.ent[i];
        int ts = e->stage == DMSH_VK_STAGE_TS, ms = e->stage == DMSH_VK_STAGE_MS; if (!ts && !ms) continue;
        const dmsh_vk_module *m = vka_shlib_module(&S, e, DMSH_VK_MOD_BASE); if (!m) continue;
        size_t nb; uint32_t *w = vka_shlib_spirv(&S, m, &nb, err, sizeof err); if (!w) continue;
        size_t fn = 0; uint32_t *fz = vka_spv_spec_freeze(w, nb / 4, 0, 0, &fn); const uint32_t *src = fz ? fz : w; size_t sn = fz ? fn : nb / 4;
        vka_memu_layout L; memset(&L, 0, sizeof L);
        if (!vka_memu_layout_of(src, sn, &L, err, sizeof err)) { printf("%016llx %s refused: %s\n", (unsigned long long)e->key, ts ? "task" : "mesh", err); free(fz); free(w); continue; }
        if (ts) printf("%016llx task local %ux%ux%u payload_words %u\n", (unsigned long long)e->key, L.local[0], L.local[1], L.local[2], L.payload_words);
        else { uint32_t r[32] = {0}; vka_memu_rec_mesh(&L, r);
            printf("%016llx mesh local %ux%ux%u max_v %u max_p %u vw %u pw %u nvloc %d nploc %d %s%s%s payload %u vstride %u pstride %u drawv %u words %zu\n", (unsigned long long)e->key,
                   L.local[0], L.local[1], L.local[2], L.max_v, L.max_p, L.vw, L.pw, L.nvloc, L.nploc, L.indexed ? "indexed" : "expanded", L.points ? " points" : "", L.prim_id ? " prim_id" : "",
                   L.payload_words, r[VKA_MEMU_R_VSTRIDE], r[VKA_MEMU_R_PSTRIDE], r[VKA_MEMU_R_DRAWV], sn); }
        free(fz); free(w);
    }
    return 0;
}
