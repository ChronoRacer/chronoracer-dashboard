import pickle, json, datetime, statistics as st
f=pickle.load(open('fit.pkl','rb')); T0,obs,N,d,cum,starts,total=f['T0'],f['obs'],f['N'],f['d'],f['cum'],f['starts'],f['total']
top=pickle.load(open('top.pkl','rb'))['top']
cest=lambda a: datetime.datetime.utcfromtimestamp(a+7200).strftime('%H:%M:%S')
laps=sorted([l for l in json.load(open('laps.json')) if l['source']=='import'], key=lambda l:l['lapNumber'])
def at(abs_s, half=1.0):      # mean observed speed near an absolute epoch time
    i0,i1=int(abs_s-T0-half),int(abs_s-T0+half)
    v=[obs[i] for i in range(max(0,i0),min(N,i1+1)) if obs[i] is not None]
    return sum(v)/len(v) if v else None
for label, t0 in (('CORRELATION FIT', T0+top), ('TIMING-SHEET ToD', datetime.datetime.fromisoformat('2026-09-03T08:16:20.405+00:00').timestamp())):
    print(f'\n=== {label}: lap 1 starts {cest(t0)} CEST ===')
    sp=[]; miss=0
    for i,l in enumerate(laps):
        v=at(t0+cum[i])
        if v is None: miss+=1
        else: sp.append((v,l['lapNumber'],l['lapTimeMs']/1000))
    vals=[v for v,_,_ in sp]
    print(f'  crossings with telemetry: {len(sp)}/130 (no data: {miss})')
    if vals:
        print(f'  speed at crossing: median {st.median(vals):.1f} km/h, IQR {st.quantiles(vals,n=4)[0]:.0f}-{st.quantiles(vals,n=4)[2]:.0f}, min {min(vals):.0f}, max {max(vals):.0f}')
        slow=sorted([(v,n,t) for v,n,t in sp if v<120])
        print(f'  crossings under 120 km/h: {len(slow)} -> ' + ', '.join(f'L{n}({v:.0f}km/h,{t:.0f}s)' for v,n,t in slow[:12]))
# where do the long laps fall vs observed stops, for the correlation fit
print('\n=== long laps vs observed stationary periods (correlation fit) ===')
t0=T0+top
for i,l in enumerate(laps):
    if l['lapTimeMs']/1000 > 170:
        a,b=t0+starts[i], t0+cum[i]
        v=[obs[k] for k in range(max(0,int(a-T0)),min(N,int(b-T0))) if obs[k] is not None]
        stopped=sum(1 for x in v if x<3)
        print(f'  L{l["lapNumber"]:3d} {l["lapTimeMs"]/1000:6.1f}s  predicted {cest(a)}..{cest(b)}  telemetry: {len(v)}s data, {stopped}s stationary, mean {sum(v)/len(v) if v else float("nan"):.0f} km/h')
