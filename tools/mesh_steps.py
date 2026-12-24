# mesh_steps.py <logcat> <pid>: per timed frame, the mesh batches' steps in order (setup, task / distribution, mesh dispatches, the pass that draws them)
import re, sys
frames = []; cur = None
for l in open(sys.argv[1], errors='replace'):
    if 'gpu prof' not in l or ('(%5s)' % sys.argv[2]) not in l: continue
    m = re.search(r'gpu prof: frame (\d+): (\d+) timestamps, ([\d.]+) ms GPU', l)
    if m: cur = {'f': int(m.group(1)), 'ms': float(m.group(3)), 'steps': []}; frames.append(cur); continue
    m = re.search(r'gpu prof: step #(\d+) ([\d.]+) ms: (\S+), (\d+) draws, (\d+) ops; (.*)', l)
    if m and cur is not None: cur['steps'].append((int(m.group(1)), float(m.group(2)), m.group(3), int(m.group(4)), m.group(6)))
full = [f for f in frames if len(f['steps']) > 250]
print(len(frames), 'frames,', len(full), 'listed in full')
for f in full[:int(sys.argv[3]) if len(sys.argv) > 3 else 2]:
    print('frame', f['f'], f['ms'], 'ms,', len(f['steps']), 'steps')
    tot = {}
    for no, ms, site, nd, rest in f['steps']:
        mesh = 'memu' in site or 'c0:101' in rest or 'd:126' in rest
        if mesh:
            print(f'  #{no:3d} {ms:7.3f} ms {site:24s} {nd:3d} draws  {rest[:150]}')
            k = site if 'memu' in site else 'pass'
            tot[k] = tot.get(k, 0) + ms
    print('  totals', {k: round(v, 2) for k, v in tot.items()})
