import sys, numpy as np, pandas as pd
sys.path.insert(0, '/home/claude/de4_soit_02402312/analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.phases import world_vertical
THR=0.35; G=9.81
def cross_down(x, i0, thr):  # first i>=i0 with x[i]<thr, interpolated
    for i in range(i0+1, len(x)):
        if x[i] < thr <= x[i-1]: return i-1 + (x[i-1]-thr)/(x[i-1]-x[i])
    return np.nan
def cross_up_before(x, ipk, thr):  # walking back from ipk, last upward crossing
    for i in range(ipk, 0, -1):
        if x[i-1] < thr <= x[i]: return i-1 + (thr-x[i-1])/(x[i]-x[i-1])
    return np.nan
nodes = pd.read_csv('/tmp/cotest/node_jumps.csv').sort_values(['seq','idx'])
rows=[]
for _,r in nodes.iterrows():
    rf = read_hsr(f'/tmp/cotest/raw/{r.session_id}.hsr')
    w = [w for w in rf.windows if w.jump_index==r.idx][0]
    acc=w.acc_g(rf.acc_lsb_per_g); gyr=w.gyr_dps(rf.gyr_lsb_per_dps); fs=r.odr_measured_hz
    on=int(r.onset_frame-w.first_frame); tk1=r.takeoff_frame-w.first_frame; ld1=r.landing_frame-w.first_frame
    q=slice(max(0,on-int(0.55*fs)), on-int(0.05*fs))
    fz,_=world_vertical(acc,gyr,fs,q,track=True)
    # free-fall core: longest run with fz<THR within onset..end
    low=fz<THR; best=(0,0); st=None
    for k in range(on, len(fz)+1):
        v = low[k] if k<len(fz) else False
        if v and st is None: st=k
        if not v and st is not None:
            if k-st>best[1]-best[0]: best=(st,k)
            st=None
    c0,c1=best
    ipk=on+int(np.argmax(fz[on:c0])) if c0>on else on
    tk2=cross_down(fz, ipk, THR)
    iim=c1+int(np.argmax(fz[c1:c1+int(0.3*fs)]))
    ld2=cross_up_before(fz, iim, THR)
    f1=(ld1-tk1)/fs*1000; f2=(ld2-tk2)/fs*1000
    rows.append(dict(seq=r.seq, idx=r.idx, flags=r.flags, v1_ms=round(f1,1), v1_cm=round(G*(f1/1000)**2/8*100,1),
        v2_ms=round(f2,1), v2_cm=round(G*(f2/1000)**2/8*100,1),
        dTO_ms=round((tk1-tk2)/fs*1000,1), dLD_ms=round((ld2-ld1)/fs*1000,1),
        prop_pk=round(fz[ipk],2), impact=round(fz[iim],2)))
df=pd.DataFrame(rows); print(df.to_string(index=False)); df.to_csv('/tmp/cotest/out/v2_first_pass.csv',index=False)
