# key_census.py <tools dir> <library> <key>...: each module variant of the named shaders: words, local size, subgroup operations, atomics, barriers, loops, shared (workgroup) variables
import sys, struct, collections
sys.path.insert(0, sys.argv[1])
import vk_android_delta as D
from compression import zstd
L = D.Library(sys.argv[2])
names = {345: 'shuffle', 339: 'ballot', 337: 'bcast', 338: 'bcastfirst', 333: 'elect', 334: 'all', 335: 'any', 336: 'allequal', 340: 'invballot', 341: 'bitextract', 342: 'bitcount', 343: 'findlsb', 344: 'findmsb',
         224: 'ctlbarrier', 225: 'membarrier', 246: 'loop'}
for key in sys.argv[3:]:
    idx = L.index.get(key)
    if idx is None: print(key, 'not in the library'); continue
    k, e, binds, c1, mods = L.entry(idx)
    for m in mods:
        v, size, st, codec = m
        b = D.spirv(st, codec, zstd); w = struct.unpack_from('<%dI' % (len(b)//4), b); i = 5; c = collections.Counter(); ls = None; wgvars = 0
        while i < len(w):
            op = w[i] & 0xffff; ln = w[i] >> 16
            if not ln: break
            if op in names: c[names[op]] += 1
            elif 346 <= op <= 366: c['grp-other'] += 1
            elif 227 <= op <= 242: c['atomic'] += 1
            elif op == 16 and w[i+2] == 17: ls = tuple(w[i+3:i+6])
            elif op == 59 and w[i+3] == 4: wgvars += 1
            i += ln
        print(key, 'variant', v, 'words', len(w), 'local', ls, 'workgroup vars', wgvars, dict(c))
