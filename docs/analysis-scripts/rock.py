import sys, numpy as np, pandas as pd
sys.path.insert(0, '/home/claude/de4_soit_02402312/analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.phases import world_vertical
nodes=pd.read_csv('/tmp/cotest/node_jumps.csv'); v=pd.read_csv('/tmp/cotest/out/v2_first_pass.csv')
gs=[]
for seq in range(17,23):
    r=nodes[nodes.seq==seq].iloc[0]; rf=read_hsr(f'/tmp/cotest/raw/{r.session_id}.hsr'); w=rf.windows[0]
    acc=w.acc_g(rf.acc_lsb_per_g); gyr=w.gyr_dps(rf.gyr_lsb_per_dps); fs=r.odr_measured_hz
    on=int(r.onset_frame-w.first_frame); q=slice(on-int(0.55*fs), on-int(0.05*fs))
    fz,_=world_vertical(acc,gyr,fs,q,track=True); m=np.linalg.norm(acc,axis=1)
    g=acc[q].mean(0); gs.append(g/np.linalg.norm(g))
    row=v[v.seq==seq].iloc[0]
    tk1=r.takeoff_frame-w.first_frame; ld1=r.landing_frame-w.first_frame
    tk2=tk1-row.dTO_ms/1000*fs; ld2=ld1+row.dLD_ms/1000*fs
    seg=slice(int(tk2),int(tk1)); horiz=np.sqrt(np.clip(m[seg]**2-fz[seg]**2,0,None))
    core=slice(int(tk1),int(ld1))
    print(seq,'after take-off: max|a| %.2f g, max non-vertical %.2f g | v1 flight core: mean|a| %.2f g max %.2f'%(m[seg].max(),horiz.max(),m[core].mean(),m[core].max()))
gs=np.array(gs); mean=gs.mean(0); mean/=np.linalg.norm(mean)
ang=np.degrees(np.arccos(np.clip(gs@mean,-1,1)))
print('gravity direction vs mean of 6 sets (deg):',np.round(ang,1),'max %.1f'%ang.max())
