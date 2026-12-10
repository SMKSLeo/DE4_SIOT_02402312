import sys, numpy as np, pandas as pd
sys.path.insert(0, '/home/claude/de4_soit_02402312/analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.detector import detect, DetectorConfig, height_from_flight_cm
FS=805.30
nodes=pd.read_csv('/tmp/cotest/node_jumps.csv')
mjl={17:534,18:533,19:542,20:592,21:592,22:583}
rows=[]
for seq in range(17,23):
    sid=nodes[nodes.seq==seq].session_id.iloc[0]; w=read_hsr(f'/tmp/cotest/raw/{sid}.hsr').windows[0]
    j2=detect(w.frames, DetectorConfig(fs_hz=FS)).jumps[0]
    j1=detect(w.frames, DetectorConfig(fs_hz=FS, refine_vertical=False)).jumps[0]
    rows.append(dict(jump=seq-16, seq=seq, video_ms=mjl[seq], video_cm=height_from_flight_cm(mjl[seq]/1000),
        v1_ms=j1.flight_s*1000, v1_cm=j1.height_cm, v2_ms=j2.flight_s*1000, v2_cm=j2.height_cm,
        late_takeoff_ms=(j1.takeoff_sample-j2.takeoff_sample)/FS*1000, early_landing_ms=(j2.landing_sample-j1.landing_sample)/FS*1000,
        v1_ttt=j1.ttt_s*1000, v2_ttt=j2.ttt_s*1000))
d=pd.DataFrame(rows)
for k in ['v1','v2']:
    d[f'{k}_dms']=d[f'{k}_ms']-d.video_ms; d[f'{k}_dcm']=d[f'{k}_cm']-d.video_cm
print(d.round(1).to_string(index=False))
for k in ['v1','v2']:
    x=d[f'{k}_dms']; y=d[f'{k}_dcm']
    print(f'{k}: flight bias {x.mean():.1f} ms SD {x.std(ddof=1):.1f}; height bias {y.mean():.2f} cm SD {y.std(ddof=1):.2f} LoA {y.mean()-1.96*y.std(ddof=1):.2f}..{y.mean()+1.96*y.std(ddof=1):.2f}; r={np.corrcoef(d[k+"_ms"],d.video_ms)[0,1]:.3f}')
print('late take-off range %.0f-%.0f ms; early landing %.0f-%.0f ms'%(d.late_takeoff_ms.min(),d.late_takeoff_ms.max(),d.early_landing_ms.min(),d.early_landing_ms.max()))
d.to_csv('/tmp/cotest/out/dev_final.csv',index=False)
