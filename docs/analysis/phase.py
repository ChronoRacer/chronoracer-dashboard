import pickle, json, datetime, statistics as st
f=pickle.load(open('fit.pkl','rb')); T0,obs,N,d,cum,starts,total=f['T0'],f['obs'],f['N'],f['d'],f['cum'],f['starts'],f['total']
top=pickle.load(open('top.pkl','rb'))['top']; t0=T0+top
rows=pickle.load(open('tlm.pkl','rb'))
cest=lambda a: datetime.datetime.utcfromtimestamp(a+7200).strftime('%H:%M:%S')
# rpm at 1 Hz
rb={}
for t,rpm,spd,_,_,_,_ in rows:
    if rpm is None: continue
    k=int(t-T0); b=rb.setdefault(k,[0.0,0]); b[0]+=rpm; b[1]+=1
rpm1=[(rb[k][0]/rb[k][1] if k in rb else None) for k in range(N)]
norm=[i for i,l in enumerate(d) if l<150]          # racing laps only (no pit/SC)
def med(vals): 
    v=[x for x in vals if x is not None]; return st.median(v) if len(v)>=20 else None
print('lap-relative profile (median across %d racing laps), phase 0 = current fit:' % len(norm))
print(' dt[s]  speed  rpm')
for dt in range(-70, 71, 5):
    sp=[]; rp=[]
    for i in norm:
        k=int(t0+starts[i]+dt-T0)
        if 0<=k<N: sp.append(obs[k]); rp.append(rpm1[k])
    a,b=med(sp),med(rp)
    if a: print(f' {dt:+4d}  {a:6.1f} {b:7.0f}' + ('   <= current crossing' if dt==0 else ''))
# spread of speed at each candidate phase (racing laps only)
print('\nphase scan: median speed / IQR at the crossing (racing laps)')
best=[]
for dt in range(-118, 119, 2):
    sp=[]
    for i in norm:
        k=int(t0+starts[i]+dt-T0)
        if 0<=k<N and obs[k] is not None: sp.append(obs[k])
    if len(sp)>=60:
        q=st.quantiles(sp,n=4); best.append((st.median(sp), q[2]-q[0], dt, len(sp)))
best.sort(reverse=True)
print('  fastest phases:', ', '.join(f'{dt:+d}s:{m:.0f}km/h(IQR{iqr:.0f})' for m,iqr,dt,n in best[:6]))
tight=sorted(best, key=lambda x:x[1])[:6]
print('  tightest phases:', ', '.join(f'{dt:+d}s:{m:.0f}km/h(IQR{iqr:.0f})' for m,iqr,dt,n in tight))
