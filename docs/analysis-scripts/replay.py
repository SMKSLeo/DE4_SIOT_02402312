import sys, pandas as pd, numpy as np, datetime as dt
sys.path.insert(0,'/home/claude/de4_soit_02402312/analysis')
from honestsignal.readiness import summarise_day
h=pd.read_csv('/home/claude/de4_soit_02402312/data/public/cmj_myjumplab_history.csv')
inc = h[h['include']==True] if 'include' in h.columns else h
dcol=[c for c in h.columns if 'date' in c or c=='day'][0]
ses=inc.groupby(dcol).agg(mean_cm=('height_cm','mean'),n_jumps=('height_cm','size'),sd_cm=('height_cm','std')).reset_index().rename(columns={dcol:'date'})
ses['source']='video'
node=pd.DataFrame([dict(date='2026-12-09',mean_cm=np.mean([35.69,34.31,36.85,41.49,44.37,40.90]),n_jumps=6,sd_cm=np.std([35.69,34.31,36.85,41.49,44.37,40.90],ddof=1),source='node'),
                   dict(date='2026-12-10',mean_cm=np.mean([35.07,34.49,38.26,37.82,46.34,43.86]),n_jumps=6,sd_cm=np.std([35.07,34.49,38.26,37.82,46.34,43.86],ddof=1),source='node')])
ses=pd.concat([ses,node],ignore_index=True); ses.to_csv('cmj_sessions.csv',index=False)
ck=pd.read_csv('checkins.csv'); ck=ck[ck.valid==1].drop_duplicates('day',keep='last')
wh=pd.read_csv('whoop_daily.csv'); wh=wh[wh.day>='2026-11-12']
days=pd.date_range('2026-08-29','2026-12-10')
rows=[]
for d in days:
    s=summarise_day(d.date(), cmj_sessions=ses, checkins=ck, training=None, whoop=wh)
    r=dict(day=d.date().isoformat())
    for sg in s.signals:
        k={'CMJ':'cmj','Wellness':'well','Resting HR':'rhr'}.get(sg.domain)
        if k is None: continue
        r[k+'_v']=sg.value; r[k+'_base']=sg.baseline; r[k+'_delta']=sg.delta; r[k+'_thr']=sg.threshold; r[k+'_status']=sg.status; r[k+'_detail']=sg.detail
    rows.append(r)
R=pd.DataFrame(rows); R.to_csv('replay.csv',index=False)
print(ses.round(2).to_string(index=False))
for k in ('cmj','well','rhr'):
    print(k, R[k+'_status'].value_counts(dropna=False).to_dict())
pd.set_option('display.width',250)
fl=R[(R.cmj_status.isin(['worse','better']))|(R.well_status.isin(['worse','better']))|(R.rhr_status.isin(['worse','better']))]
print(fl[['day','cmj_v','cmj_base','cmj_delta','cmj_thr','cmj_status','well_v','well_base','well_status','rhr_v','rhr_base','rhr_thr','rhr_status','rhr_detail']].round(1).to_string(index=False))
