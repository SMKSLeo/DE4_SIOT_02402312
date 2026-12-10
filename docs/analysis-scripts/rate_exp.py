"""Sampling-rate experiment: re-run the frozen v2 detector on the stored raw windows after
reducing the rate by block-averaging k samples (805/k Hz), sample-count settings scaled by k."""
import sys, glob, os, numpy as np, pandas as pd
sys.path.insert(0, 'analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.detector import detect, DetectorConfig
G=9.81
def reduce(frames,k):
    n=(len(frames)//k)*k
    return np.rint(frames[:n].astype(np.float64).reshape(-1,k,6).mean(axis=1)).astype(np.int16)
def run(frames,fs,k):
    cfg=DetectorConfig(fs_hz=fs/k, takeoff_confirm=max(1,round(8/k)), landing_confirm=max(1,round(3/k)), onset_persist=max(1,round(12/k)))
    js=detect(reduce(frames,k) if k>1 else frames, cfg).jumps
    return js
v2=pd.read_csv('data/private/testset/node_v2.csv'); v1=pd.read_csv('data/private/cotest/node_jumps.csv')
items=[]
for seq in range(17,23):
    sid=v1[v1.seq==seq].session_id.iloc[0]; items.append((f'dev{seq}', f'data/private/cotest/raw/{sid}.hsr', 1, 805.30))
for _,r in v2.iterrows():
    if r.seq in (24,32): continue   # quiet stance not inside the stored window
    items.append((f'v2-{r.seq}', f'data/private/testset/zip/{r.session_id}.hsr', int(r.idx), float(r.odr_measured_hz)))
rows=[]
for name,path,idx,fs in items:
    w=[w for w in read_hsr(path).windows if w.jump_index==idx][0]
    base=run(w.frames,fs,1)
    if not base or not base[0].refined: continue
    b=base[0]; t0=b.flight_s*1000
    row=dict(jump=name, f805=round(t0,1))
    for k in (2,4,8,16):
        js=run(w.frames,fs,k)
        j=min(js,key=lambda j: abs(j.takeoff_sample*k-b.takeoff_sample)) if js else None
        ok = j is not None and j.refined and abs(j.takeoff_sample*k-b.takeoff_sample)<0.3*fs
        row[f'd{round(805/k)}']=round(j.flight_s*1000-t0,1) if ok else np.nan
    rows.append(row)
df=pd.DataFrame(rows); print(df.to_string(index=False))
print()
for c in [c for c in df.columns if c.startswith('d')]:
    x=df[c].dropna(); f=df.loc[x.index,'f805']/1000
    dh=(G*((f+x/1000)**2)/8-G*f**2/8)*100
    print(f'{c[1:]:>4} Hz: n={len(x)}/{len(df)} detected and refined; flight diff mean {x.mean():+.1f} ms, SD {x.std(ddof=1):.1f} ms, max |d| {x.abs().max():.1f} ms; height diff SD {dh.std(ddof=1):.2f} cm, max |d| {dh.abs().max():.2f} cm')
df.to_csv('data/private/testset/out/rate_experiment.csv',index=False)
