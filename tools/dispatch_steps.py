# dispatch_steps.py <logcat> <out.json>: from the frames timed after DM_VK_DISPATCH_ORDER=1 was applied (each dispatch its own step), GPU time by compute shader and by kind of step
import re, collections, sys, json
agg = collections.defaultdict(lambda: [0, 0.0, 0]); frames = []; on = False; cur = None; kinds = collections.Counter()
for l in open(sys.argv[1], errors='replace'):
    if 'DM_VK_DISPATCH_ORDER=1 applied' in l: on = True
    if not on or 'gpu prof' not in l: continue
    m = re.search(r'gpu prof: frame (\d+): (\d+) timestamps, ([\d.]+) ms GPU', l)
    if m: cur = {'f': int(m.group(1)), 'ms': float(m.group(3)), 'steps': 0, 'sum': 0.0}; frames.append(cur); continue
    m = re.search(r'gpu prof: step #(\d+) ([\d.]+) ms: (\S+), (\d+) draws, (\d+) ops; (\d+)v (\d+)m (\d+)c(.*)', l)
    if not m or cur is None: continue
    ms = float(m.group(2)); nc = int(m.group(8)); nv = int(m.group(6)); rest = m.group(9); cur['steps'] += 1; cur['sum'] += ms
    if nc >= 1 and not nv:
        k = re.search(r' c ([0-9a-f]{16})/[0-9a-f]{16} x(\d+) \((\d+) workgroups\)', rest)
        if k and nc == 1: a = agg[k.group(1)]; a[0] += 1; a[1] += ms; a[2] += int(k.group(3)); kinds['game dispatch'] += ms; continue
        kinds[f'dispatch steps with {nc}c'] += ms; continue
    kinds[m.group(3) + (' draws' if nv else '')] += ms
full = [f for f in frames if f['steps'] > 900]
n = len(full); print('frames listed in full:', n, 'of', len(frames), '; steps', [f['steps'] for f in full][:4], 'sum of steps', [round(f['sum'], 1) for f in full][:4], 'frame', [f['ms'] for f in full][:4])
nf = len(frames)
tot = sum(a[1] for a in agg.values()) / nf; nd = sum(a[0] for a in agg.values()) / nf
print(f'game dispatches: {tot:.2f} ms a frame in {nd:.0f} dispatches, {len(agg)} shaders (averaged over {nf} frames)')
rows = sorted(agg.items(), key=lambda kv: -kv[1][1])
for k, a in rows[:45]:
    print(f'{k} {a[0]/nf:6.1f}x {a[1]/nf:6.3f} ms  {1000*a[1]/a[0]:7.1f} us each  {a[2]/a[0]:8.1f} wg each')
print('rest:', f'{sum(a[1] for k, a in rows[45:]) / nf:.2f} ms in {sum(a[0] for k, a in rows[45:]) / nf:.0f} dispatches')
print({k: round(v / nf, 2) for k, v in kinds.most_common(12)})
json.dump({k: [a[0] / nf, a[1] / nf, a[2] / max(a[0], 1)] for k, a in agg.items()}, open(sys.argv[2], 'w'))
