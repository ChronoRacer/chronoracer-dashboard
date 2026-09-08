import json, datetime
T = json.load(open('tlm.json'))
out = []
for r in T:
    t = datetime.datetime.fromisoformat(r['time'].replace('Z','+00:00')).timestamp()
    ex = r.get('extra') or {}
    def num(v): return v if isinstance(v,(int,float)) else None
    out.append((round(t,3), num(ex.get('obd_rpm')), num(ex.get('obd_vehicle_speed')), num(r.get('speedKmh')),
                num(r.get('lat')), num(r.get('lng')), r.get('lapNumber')))
del T
import pickle; pickle.dump(out, open('tlm.pkl','wb'))
n = len(out)
have = lambda i: sum(1 for r in out if r[i] is not None)
print('samples', n, 'rpm', have(1), 'obd_speed', have(2), 'speedKmh', have(3), 'lat', have(4), 'lapNumber', have(6))
print('span', datetime.datetime.utcfromtimestamp(out[0][0]).isoformat(), '->', datetime.datetime.utcfromtimestamp(out[-1][0]).isoformat(), 'secs', round(out[-1][0]-out[0][0]))
lapnos = sorted({r[6] for r in out if r[6] is not None})
print('lapNumber values', lapnos[:10], '...' if len(lapnos)>10 else '', 'count', len(lapnos))
# sample rate
d=[out[i+1][0]-out[i][0] for i in range(0,min(n-1,5000))]
d.sort(); print('median dt', d[len(d)//2])
