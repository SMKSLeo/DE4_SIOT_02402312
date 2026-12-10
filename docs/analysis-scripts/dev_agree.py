import numpy as np, pandas as pd
G=9.81
v=pd.read_csv('data/private/cotest/out/v2_first_pass.csv'); v=v[v.seq.between(17,22)].copy()
mjl=pd.DataFrame(dict(seq=[17,18,19,20,21,22], video=['IMG_6618','IMG_6619','IMG_6620','IMG_6621','IMG_6622','IMG_6623'],
    mjl_ms=[534,533,542,592,592,583], mjl_cm_app=[34.9,34.9,36.0,42.9,42.9,41.7]))
d=v.merge(mjl,on='seq')
h=lambda ms: G*(ms/1000)**2/8*100
d['mjl_cm']=h(d.mjl_ms)
for k in ['v1','v2']:
    d[f'{k}_dms']=d[f'{k}_ms']-d.mjl_ms; d[f'{k}_dcm']=d[f'{k}_cm']-d.mjl_cm
print(d[['seq','video','mjl_ms','mjl_cm','v1_ms','v1_cm','v2_ms','v2_cm','v1_dms','v2_dms','v2_dcm']].round(1).to_string(index=False))
for k in ['v1','v2']:
    x=d[f'{k}_dms']; y=d[f'{k}_dcm']
    print(k,'time bias %.1f ms SD %.1f | height bias %.2f cm SD %.2f | r(time)=%.2f'%(x.mean(),x.std(ddof=1),y.mean(),y.std(ddof=1),np.corrcoef(d[f'{k}_ms'],d.mjl_ms)[0,1]))
# offset-corrected heights (dev-set offset), to show what a constant correction does
off=d.v2_dms.mean(); d['v2c_cm']=h(d.v2_ms-off); e=d.v2c_cm-d.mjl_cm
print('v2 minus dev offset: height diff SD %.2f cm, range %.2f..%.2f'%(e.std(ddof=1),e.min(),e.max()))
off1=d.v1_dms.mean(); e1=h(d.v1_ms-off1)-d.mjl_cm
print('v1 minus dev offset: height diff SD %.2f cm'%e1.std(ddof=1))
d.to_csv('data/private/cotest/out/dev_pairs.csv',index=False)
