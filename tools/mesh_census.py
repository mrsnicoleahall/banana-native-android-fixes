# mesh_census.py <tools dir> <library>: for every mesh / task program's modules, the subgroup operations they hold (shuffles, ballots, broadcasts, other group ops), atomics and size
import sys, struct, collections
sys.path.insert(0, sys.argv[1])
import vk_android_delta as D
from compression import zstd
L = D.Library(sys.argv[2]); rows = []
for k, idx in L.index.items():
    key, e, binds, c1, mods = L.entry(idx)
    out = []
    for m in mods:
        v, size, st, codec = m
        b = D.spirv(st, codec, zstd); w = struct.unpack_from('<%dI' % (len(b)//4), b); i = 5; model = None; c = collections.Counter()
        while i < len(w):
            op = w[i] & 0xffff; ln = w[i] >> 16
            if not ln: break
            if op == 15 and model is None: model = w[i+1]
            if op == 345: c['shuffle'] += 1
            elif op == 339: c['ballot'] += 1
            elif op in (337, 338): c['bcast'] += 1
            elif 333 <= op <= 366: c['othergrp'] += 1
            elif 227 <= op <= 242: c['atomic'] += 1
            i += ln
        if model not in (5364, 5365): break
        out.append((v, len(w), dict(c)))
    if out: rows.append((key if isinstance(key, str) else '%016x' % key, model, out))
print(len(rows), 'task / mesh programs')
by = collections.Counter()
for key, model, out in rows:
    v, n, c = out[0]
    s = c.get('shuffle', 0)
    by[(model, 'shuffles 0' if s == 0 else 'shuffles 1-31' if s < 32 else 'shuffles 32+', 'ballot' if c.get('ballot') else 'no ballot', 'atomic' if c.get('atomic') else 'no atomic')] += 1
for k, n in sorted(by.items()): print(' ', k, n)
big = sorted(rows, key=lambda r: -r[2][0][2].get('shuffle', 0))[:12]
for key, model, out in big: print(key, model, [(v, n, c) for v, n, c in out])
