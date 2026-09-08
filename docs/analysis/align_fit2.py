import pickle, json, datetime, statistics as st
from collections import deque
f = pickle.load(open('fit.pkl','rb'))
T0, obs, N, d, cum, starts, total = f['T0'], f['obs'], f['N'], f['d'], f['cum'], f['starts'], f['total']
cest = lambda abs_s: datetime.datetime.utcfromtimestamp(abs_s+7200).strftime('%H:%M:%S.%f')[:-3]
LEN_M = 4219.0
pred = [0.0]*(int(total)+1)
for i, dur in enumerate(d):
    v = LEN_M/dur*3.6
    for s in range(int(starts[i]), min(int(cum[i]), len(pred)-1)+1): pred[s] = v
def smooth(a, w):
    out=[None]*len(a); s=0.0; n=0; q=deque()
    for i,v in enumerate(a):
        q.append(v)
        if v is not None: s+=v; n+=1
        if len(q)>w:
            o=q.popleft()
            if o is not None: s-=o; n-=1
        if n>=w*0.5: out[i]=s/n
    return out
so, sp = smooth(obs,61), smooth(pred,61)
def score(off):          # off = t0 - T0 (seconds; may be negative)
    xs=[];ys=[]
    for u in range(0,int(total),5):
        i=off+u
        if 0<=i<N and so[i] is not None and sp[u] is not None: xs.append(so[i]); ys.append(sp[u])
    if len(xs)<1500: return None,len(xs)
    mx,my=st.mean(xs),st.mean(ys)
    num=sum((x-mx)*(y-my) for x,y in zip(xs,ys)); den=(sum((x-mx)**2 for x in xs)*sum((y-my)**2 for y in ys))**.5
    return (num/den if den else None), len(xs)
cands=[]
for off in range(-2400, int(N-total)+1, 1):
    s,n = score(off)
    if s is not None: cands.append((s,off,n))
cands.sort(reverse=True)
print('best offsets (corr, t0 CEST, overlap pts):')
for s,off,n in cands[:6]: print(f'  r={s:.4f}  t0={cest(T0+off)}  n={n}')
top = cands[0][1]
# local sharpness
print('\ncorrelation around the peak (±60 s, step 10):')
print('  '+'  '.join(f'{o:+4d}:{(score(top+o)[0] or 0):.3f}' for o in range(-60,61,10)))
pickle.dump({'top':top}, open('top.pkl','wb'))
