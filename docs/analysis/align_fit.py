import pickle, json, datetime, statistics as st
rows = pickle.load(open('tlm.pkl','rb'))
laps = sorted([l for l in json.load(open('laps.json')) if l['source']=='import'], key=lambda l: l['lapNumber'])
d = [l['lapTimeMs']/1000 for l in laps]; total = sum(d)
cum = []; acc = 0.0
for x in d: acc += x; cum.append(acc)          # cum[i] = end of lap i+1 relative to t0
starts = [0.0] + cum[:-1]
T0, T1 = rows[0][0], rows[-1][0]
print(f'telemetry span {T1-T0:.0f}s, race span {total:.1f}s, feasible offset range {T1-T0-total:.0f}s')

# 1 Hz observed speed (mean per second)
buck = {}
for t, rpm, spd, _, _, _, _ in rows:
    if spd is None: continue
    k = int(t - T0); b = buck.setdefault(k, [0.0, 0]); b[0] += spd; b[1] += 1
N = int(T1 - T0) + 1
obs = [ (buck[k][0]/buck[k][1] if k in buck else None) for k in range(N) ]
cov = sum(1 for v in obs if v is not None)
print(f'1Hz coverage {cov}/{N} = {cov/N:.1%}')

# predicted pace (km/h) per second of race time
LEN_M = 4219.0
pred = [0.0]*int(total+1)
for i, dur in enumerate(d):
    v = LEN_M/dur*3.6
    for s in range(int(starts[i]), min(int(cum[i]), len(pred)-1)+1): pred[s] = v

def smooth(a, w):
    out = [None]*len(a); s = 0.0; n = 0
    from collections import deque
    q = deque()
    for i, v in enumerate(a):
        q.append(v)
        if v is not None: s += v; n += 1
        if len(q) > w:
            old = q.popleft()
            if old is not None: s -= old; n -= 1
        if n >= w*0.5: out[i] = s/n
    return out
W = 61
so, sp = smooth(obs, W), smooth(pred, W)

def score(off):
    xs = []; ys = []
    for u in range(0, int(total), 5):
        i = off + u
        if i < 0 or i >= N: continue
        a, b = so[i], sp[u]
        if a is None or b is None: continue
        xs.append(a); ys.append(b)
    if len(xs) < 500: return None
    mx, my = st.mean(xs), st.mean(ys)
    num = sum((x-mx)*(y-my) for x, y in zip(xs, ys))
    den = (sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))**0.5
    return num/den if den else None

best = []
for off in range(0, int(T1-T0-total)+1):
    s = score(off)
    if s is not None: best.append((s, off))
best.sort(reverse=True)
print('top offsets (corr, offset_s, UTC start):')
for s, off in best[:5]:
    print(f'  r={s:.4f} off={off}s  t0={datetime.datetime.utcfromtimestamp(T0+off).isoformat()}Z')
tod = datetime.datetime.fromisoformat('2026-09-03T08:16:20.405+00:00').timestamp()
print(f'timing-sheet ToD t0 = 2026-09-03T08:16:20.405Z -> offset {tod-T0:.1f}s, corr {score(int(tod-T0)):.4f}')
pickle.dump({'T0':T0,'N':N,'obs':obs,'d':d,'cum':cum,'starts':starts,'total':total,'best':best[:5],'tod':tod}, open('fit.pkl','wb'))
