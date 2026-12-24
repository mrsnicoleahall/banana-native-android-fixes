# log_extract.py <logcat file> <pid> scissor|split|order|run: the lines of one start worth sharing for the 24 Dec speed measurements, paths and ids masked,
# software-keyboard lines dropped, a repeated line kept once.
#   scissor: build, driver, the switches applied, frame rates, each timed frame's line and its mesh / visibility / G-buffer steps
#   split:   the same head, and the first two frames timed with every draw its own step (the "gpu prof split" lines)
#   order:   the same head, and every step of the first frame timed after DM_VK_DISPATCH_ORDER=1 was applied that lists more than 1,000 steps
#   run:     the same head, every frame rate line (a repeated one too), each shader a rule rewrote, and the last pipeline count: one start, to say how a game ran
import re, sys
pid, mode = sys.argv[2], sys.argv[3]
head = r'\[nxlaunch\] build |\[nxlaunch\] env DM_VK_|GPU driver:|\] driver: |subgroups: size|prepare: the game goes on|ctl: env DM_VK_[A-Z_0-9]+=\S+ applied|\[RED\]|GPU hang|CRASH'
keep = {'scissor': head + r'|fps: |gpu prof: frame \d+:|gpu prof: step #\d+ [\d.]+ ms: [^\n]*(c0:101 c1:101|vka_memu_draw\.inc:113|c0:64 c1:43 c2:64 c3:92)',
        'split': head + r'|gpu prof: frame \d+:|gpu prof split',
        'order': head + r'|gpu prof: frame \d+:|gpu prof: step #',
        'run': head + r'|fps: |\[readiness\]|shader [0-9a-f]{16}: (subgroup operations rewritten|pool reads at)|\[nvn\] pipelines up to frame'}[mode]
keep = re.compile(keep); drop = re.compile(r'[Kk]eyboard|swkbd', re.I)
lines = []
for line in open(sys.argv[1], errors='replace'):
    m = re.search(r'nxnative\(\s*(\d+)\)', line)
    if not m or m.group(1) != pid or drop.search(line) or not keep.search(line): continue
    lines.append(line)
if mode == 'split':   # the first two split frames only
    out = []; nsplit = 0
    for l in lines:
        if 'gpu prof split: frame' in l: nsplit += 1
        if 'gpu prof split' in l and nsplit > 2: continue
        if 'gpu prof: frame' in l and nsplit >= 2: continue
        out.append(l)
    lines = out
if mode == 'order':   # one frame's steps: the first listed in full after the switch
    out = []; on = False; frames = []; cur = None
    for l in lines:
        if 'DM_VK_DISPATCH_ORDER=1 applied' in l: on = True
        if 'gpu prof: frame' in l: cur = [l]; frames.append((on, cur)); continue
        if 'gpu prof: step #' in l:
            if cur is not None: cur.append(l)
            continue
        out.append(l); cur = None
    pick = next((f for o, f in frames if o and len(f) > 1000), None)
    lines = out + (pick or [])
if mode == 'run':     # the pipeline count is printed every few hundred frames: the last one only
    last = max((i for i, l in enumerate(lines) if '[nvn] pipelines up to frame' in l), default=-1)
    lines = [l for i, l in enumerate(lines) if '[nvn] pipelines up to frame' not in l or i == last]
seen = set(); n = 0
for line in lines:
    body = line.split('): ', 1)[-1]
    if mode != 'order' and body in seen and not (mode == 'run' and 'fps: ' in body): continue
    seen.add(body)
    line = re.sub(r'signer [0-9a-f]+', 'signer <masked>', line)
    line = re.sub(r'/storage/[0-9A-F]{4}-[0-9A-F]{4}', '/storage/<card>', line)
    line = re.sub(r'\(/data/user/0/[^)]*\)', '(<app files>)', line)
    line = re.sub(r'/storage/emulated/0/Android/data/[^ ]*/files/', '<app files>/', line)
    line = re.sub(r'/data/(user/0|data)/[^ ,;)]*', '<app data>', line)
    sys.stdout.write(line.rstrip()[:460] + '\n'); n += 1
sys.stderr.write(f'{n} lines\n')
