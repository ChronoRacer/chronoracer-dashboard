import pickle, datetime
f = pickle.load(open('fit.pkl','rb')); T0, obs, N = f['T0'], f['obs'], f['N']
utc = lambda s: datetime.datetime.utcfromtimestamp(T0+s).strftime('%H:%M:%S')
cest = lambda s: datetime.datetime.utcfromtimestamp(T0+s+7200).strftime('%H:%M:%S')
# stationary / slow intervals from the 1 Hz series (gaps count as unknown)
def intervals(pred, minlen):
    out=[]; start=None
    for i in range(N):
        v = obs[i]
        ok = (v is not None and pred(v))
        if ok and start is None: start=i
        if (not ok) and start is not None:
            if i-start >= minlen: out.append((start,i))
            start=None
    if start is not None and N-start>=minlen: out.append((start,N))
    return out
stops = intervals(lambda v: v < 3, 25)
print('stationary (speed<3 km/h, >=25 s) — CEST:')
for a,b in stops: print(f'  {cest(a)} .. {cest(b)}  ({b-a}s)')
fast = intervals(lambda v: v > 40, 60)
print('\nrunning blocks (speed>40 km/h sustained >=60 s) — CEST first/last:')
if fast: print(f'  first {cest(fast[0][0])}, last {cest(fast[-1][1])}, blocks={len(fast)}')
# per-5-minute average speed to see the shape
print('\n5-min average speed (CEST):')
line=[]
for k in range(0, N, 300):
    vals=[obs[i] for i in range(k,min(k+300,N)) if obs[i] is not None]
    line.append(f'{cest(k)[:5]}={sum(vals)/len(vals):5.1f}' if vals else f'{cest(k)[:5]}=  ---')
for i in range(0,len(line),8): print('  '+'  '.join(line[i:i+8]))
# data gaps
gaps=[]; run=None
for i in range(N):
    if obs[i] is None:
        if run is None: run=i
    else:
        if run is not None and i-run>=20: gaps.append((run,i))
        run=None
print('\ngaps >=20 s:', [(cest(a),f'{b-a}s') for a,b in gaps][:20])
