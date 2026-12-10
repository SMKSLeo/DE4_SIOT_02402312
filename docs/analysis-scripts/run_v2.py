import sys, numpy as np, pandas as pd, dataclasses
sys.path.insert(0, '/home/claude/de4_soit_02402312/analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.detector import detect, DetectorConfig
FS=805.30  # mean rate of the overflow-free sets (seq 8,9,10,11,13)
nodes=pd.read_csv('/tmp/cotest/node_jumps.csv')
mjl={17:534,18:533,19:542,20:592,21:592,22:583}
rows=[]
for sid in nodes.sort_values('seq').session_id.unique():
    seq=int(nodes[nodes.session_id==sid].seq.iloc[0]); rf=read_hsr(f'/tmp/cotest/raw/{sid}.hsr')
    for w in rf.windows:
        for off in (0.0,):
            cfg=DetectorConfig(fs_hz=FS, flight_offset_s=off)
            res=detect(w.frames, cfg)
            cfg1=DetectorConfig(fs_hz=FS, refine_vertical=False)
            r1=detect(w.frames, cfg1)
        j1=r1.jumps; j2=res.jumps
        rows.append(dict(seq=seq, win=w.jump_index, n1=len(j1), v1_ms=round(j1[0].flight_s*1000,1) if j1 else None,
            n2=len(j2), v2raw_ms=round(j2[0].flight_s*1000,1) if j2 else None, refined=j2[0].refined if j2 else None,
            flags2=j2[0].flags if j2 else None, mjl=mjl.get(seq)))
df=pd.DataFrame(rows); print(df.to_string(index=False))
d=df[df.seq.between(17,22)]
diff=d.v2raw_ms-d.mjl; print('dev: v2 raw - MJL mean %.2f ms SD %.2f'%(diff.mean(),diff.std(ddof=1)))
