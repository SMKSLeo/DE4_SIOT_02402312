"""Fig. validation: why v1 read short, and how v2 agrees with video (dev set)."""
import sys, numpy as np, pandas as pd, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
sys.path.insert(0, 'analysis')
from honestsignal.rawfile import read_hsr
from honestsignal.detector import detect, DetectorConfig
from honestsignal.phases import world_vertical
for f in ['texgyretermes-regular.otf','texgyretermes-bold.otf','texgyretermes-italic.otf','texgyretermes-bolditalic.otf']:
    fm.fontManager.addfont('/usr/share/texmf/fonts/opentype/public/tex-gyre/'+f)
plt.rcParams.update({'font.family':'TeX Gyre Termes','font.size':10,'axes.labelsize':10,'xtick.labelsize':10,'ytick.labelsize':10,
    'legend.fontsize':10,'mathtext.fontset':'stix','pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,
    'axes.linewidth':0.6,'xtick.major.width':0.6,'ytick.major.width':0.6,'lines.solid_capstyle':'butt'})
BLUE='#257DE0'; ORANGE='#F47230'; GREY='#8C8C8C'; RED='#D64545'
FS=805.30
nodes=pd.read_csv('data/private/cotest/node_jumps.csv'); dev=pd.read_csv('data/private/cotest/out/dev_final.csv')
test=pd.read_csv(sys.argv[1]) if len(sys.argv)>1 else None
seq=20; r=nodes[nodes.seq==seq].iloc[0]; w=read_hsr(f'data/private/cotest/raw/{r.session_id}.hsr').windows[0]
j2=detect(w.frames, DetectorConfig(fs_hz=FS)).jumps[0]; j1=detect(w.frames, DetectorConfig(fs_hz=FS, refine_vertical=False)).jumps[0]
acc=w.acc_g(); gyr=w.gyr_dps(); on=int(j2.onset_sample); q=slice(on-int(0.55*FS), on-int(0.05*FS))
fz,_=world_vertical(acc,gyr,FS,q,track=True); m=np.linalg.norm(acc,axis=1)
t=(np.arange(len(m))-j2.takeoff_sample)/FS*1000
ev=lambda s:(s-j2.takeoff_sample)/FS*1000
fig=plt.figure(figsize=(516/72.27, 2.65))
ax=fig.add_axes([0.065,0.19,0.53,0.585]); bx=fig.add_axes([0.70,0.19,0.285,0.585])
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
# (a)
ax.axvspan(ev(j2.takeoff_sample),ev(j1.takeoff_sample),color=RED,alpha=0.13,lw=0)
ax.axvspan(ev(j1.landing_sample),ev(j2.landing_sample),color=RED,alpha=0.13,lw=0)
ax.plot(t,m,color='black',lw=0.8)
ax.plot(t,fz,color=BLUE,lw=0.9)
ax.axhline(0.35,color=GREY,lw=0.6,ls=(0,(2,2)))
ax.text(-245,0.42,'0.35 g',color='#555555',va='bottom',ha='left')
for s_ in (j1.takeoff_sample,j1.landing_sample): ax.axvline(ev(s_),color=GREY,lw=1.0)
for s_ in (j2.takeoff_sample,j2.landing_sample): ax.axvline(ev(s_),color=BLUE,lw=1.0,ls=(0,(4,2)))
ax.set_xlim(-250,720); ax.set_ylim(-1.0,3.5)
ax.set_xlabel('Time from v2 take-off (ms)'); ax.set_ylabel('Specific force (g)')
vid=592
# flight times as a small table in the empty part of the flight phase, clear of the shaded bands and the event lines
x0=ev(j1.takeoff_sample); x1=ev(j1.landing_sample); xc=(x0+x1)/2
ax.text(xc,3.38,'Flight time',ha='center',va='top',fontsize=10)
for k,(lab,val,col) in enumerate([('v1',f'{j1.flight_s*1000:.0f} ms','#333333'),('v2',f'{j2.flight_s*1000:.0f} ms',BLUE),('video',f'{vid} ms',ORANGE)]):
    yy=2.93-0.43*k
    ax.text(xc-12,yy,lab,ha='right',va='top',color=col); ax.text(xc+8,yy,val,ha='left',va='top',color=col)
ax.text(-0.075,1.03,'(a)',transform=ax.transAxes,fontweight='bold',va='bottom')
handles=[Line2D([],[],color='black',lw=0.8,label='$|a|$, used by v1'),
         Line2D([],[],color=BLUE,lw=0.9,label='vertical component, used by v2'),
         Line2D([],[],color=GREY,lw=1.0,label='v1 take-off, landing'),
         Line2D([],[],color=BLUE,lw=1.0,ls=(0,(4,2)),label='v2 take-off, landing'),
         Patch(facecolor=RED,alpha=0.13,label='node rocking, lost by v1')]
fig.legend(handles=handles,loc='upper left',bbox_to_anchor=(0.06,1.0),ncol=3,frameon=False,handlelength=1.8,columnspacing=1.2,handletextpad=0.5)
# (b) Bland-Altman, height, v2
def ba(df,mk,fc,lab):
    mean=(df.v2_cm+df.video_cm)/2; diff=df.v2_cm-df.video_cm
    bx.scatter(mean,diff,s=22,marker=mk,facecolor=fc,edgecolor=BLUE,linewidth=0.9,label=lab,zorder=3)
    return diff
d=ba(dev,'o',BLUE,'development (n = 6)')
allp=dev
if test is not None:
    dt=ba(test,'o','white',f'test (n = {len(test)})'); allp=test
diff=allp.v2_cm-allp.video_cm; b=diff.mean(); s=diff.std(ddof=1)
for y,ls in [(b,'-'),(b-1.96*s,(0,(3,2))),(b+1.96*s,(0,(3,2)))]:
    bx.axhline(y,color=BLUE if ls=='-' else GREY,lw=0.8,ls=ls,zorder=1)
U='\u2212'
bx.text(46.6,b+1.96*s+0.15,f'+{b+1.96*s:.1f} cm',ha='right',va='bottom',color='#555555')
bx.text(46.6,b-1.96*s-0.15,f'{U}{abs(b-1.96*s):.1f} cm',ha='right',va='top',color='#555555')
bx.text(46.6,b-0.15,f'bias +{b:.1f} cm',ha='right',va='top',color=BLUE)
bx.set_xlim(33,47); bx.set_ylim(-5,5); bx.set_yticks([-4,-2,0,2,4])
bx.set_xlabel('Mean of node v2 and video (cm)'); bx.set_ylabel('Node v2 − video (cm)')
bx.legend(loc='upper left',bbox_to_anchor=(-0.02,1.02),frameon=False,handletextpad=0.3,borderaxespad=0.1)
v1b=(dev.v1_cm-dev.video_cm).mean()
bx.text(33.5,-4.35,'v1 bias ' + f'{v1b:.1f}'.replace('-', '\u2212') + ' cm, off axis',ha='left',va='center',color='#555555')
bx.annotate('',xy=(46.3,-4.95),xytext=(46.3,-3.75),arrowprops=dict(arrowstyle='->',color=GREY,lw=0.8))
bx.text(-0.27,1.03,'(b)',transform=bx.transAxes,fontweight='bold',va='bottom')
out=sys.argv[2] if len(sys.argv)>2 else 'data/private/cotest/fig/fig_validation.pdf'
fig.savefig(out); fig.savefig(out.replace('.pdf','.png'),dpi=200)
print(out)
