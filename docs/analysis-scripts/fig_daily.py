"""Fig. daily: three domains against the athlete's own baseline, and which source has data on which day."""
import pandas as pd, numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt, matplotlib.dates as mdates
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
for f in ['texgyretermes-regular.otf','texgyretermes-bold.otf','texgyretermes-italic.otf','texgyretermes-bolditalic.otf']:
    fm.fontManager.addfont('/usr/share/texmf/fonts/opentype/public/tex-gyre/'+f)
plt.rcParams.update({'font.family':'TeX Gyre Termes','font.size':10,'axes.labelsize':10,'xtick.labelsize':10,'ytick.labelsize':10,
    'legend.fontsize':10,'mathtext.fontset':'stix','pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,
    'axes.linewidth':0.6,'xtick.major.width':0.6,'ytick.major.width':0.6})
BLUE='#257DE0'; ORANGE='#F47230'; GREEN='#2E9E6B'; GREY='#8C8C8C'; RED='#D64545'; INK='#222222'
R=pd.read_csv('replay.csv',parse_dates=['day']); S=pd.read_csv('cmj_sessions.csv',parse_dates=['date'])
ck=pd.read_csv('checkins.csv',parse_dates=['day']); ck=ck[ck.valid==1].drop_duplicates('day',keep='last')
wh=pd.read_csv('whoop_daily.csv',parse_dates=['day']); wh=wh[wh.day>='2026-11-12']
x0,x1=pd.Timestamp('2026-08-27'),pd.Timestamp('2026-12-12')
fig=plt.figure(figsize=(516/72.27,3.3))
H=[0.205,0.19,0.19,0.165]; gap=0.03; bottom=0.095; axs=[]; y=bottom
for h in H[::-1]:
    axs.append(fig.add_axes([0.125,y,0.715,h])); y+=h+gap
cov,aw,ar,ac=axs
def band(ax,d,v='v',col=GREY):
    ok=d[[v+'_base',v+'_thr']].notna().all(axis=1) if False else d[d.columns[d.columns.str.endswith('_base')][0]].notna()
def draw(ax,key,colfun,ms=4.5):
    d=R[R[key+'_v'].notna()]
    b=d[d[key+'_base'].notna()]
    for _,r in b.iterrows():
        ax.fill_between([r.day-pd.Timedelta(hours=14),r.day+pd.Timedelta(hours=14)],r[key+'_base']-r[key+'_thr'],r[key+'_base']+r[key+'_thr'],color='#D9D9D9',lw=0,zorder=1)
        ax.plot([r.day-pd.Timedelta(hours=14),r.day+pd.Timedelta(hours=14)],[r[key+'_base']]*2,color=GREY,lw=0.8,zorder=2)
    for _,r in d.iterrows():
        c=colfun(r); flagged=r[key+'_status'] in ('worse','better')
        ax.plot(r.day,r[key+'_v'],'o',ms=ms,mfc=c,mec=c,mew=0.6,zorder=4)
        if flagged: ax.plot(r.day,r[key+'_v'],'o',ms=ms+4.5,mfc='none',mec=RED,mew=1.2,zorder=5)
# (a) CMJ
src=dict(zip(S.date,S.source))
draw(ac,'cmj',lambda r: BLUE if src.get(r.day)=='node' else ORANGE,ms=5)
ac.set_ylabel('CMJ (cm)'); ac.set_ylim(34,61); ac.set_yticks([40,50,60])
# (b) RHR
wd=set(wh[wh.rhr_bpm.notna()].day)
draw(ar,'rhr',lambda r: GREEN if r.day in wd else INK)
ar.set_ylabel('Resting HR\n(bpm)'); ar.set_ylim(38,66); ar.set_yticks([40,50,60])
# (c) wellness
draw(aw,'well',lambda r: INK)
aw.set_ylabel('Wellness\n(5–25)'); aw.set_ylim(4,23); aw.set_yticks([5,10,15,20])
# coverage strip
rows=[('Node',set(S[S.source=='node'].date),BLUE),('WHOOP',wd,GREEN),('CMJ video',set(S[S.source=='video'].date),ORANGE),('Check-in',set(ck.day),INK)]
for i,(lab,days,c) in enumerate(rows):
    cov.vlines(list(days),i-0.36,i+0.36,color=c,lw=1.6)
cov.set_yticks(range(len(rows))); cov.set_yticklabels([r[0] for r in rows]); cov.set_ylim(-0.6,len(rows)-0.4)
cov.tick_params(axis='y',length=0); cov.spines['left'].set_visible(False)
for ax in axs:
    ax.set_xlim(x0,x1)
for ax in (aw,ar,ac): ax.tick_params(axis='x',labelbottom=False)
cov.xaxis.set_major_locator(mdates.MonthLocator()); cov.xaxis.set_major_formatter(mdates.DateFormatter('%-d %b'))
cov.xaxis.set_minor_locator(mdates.WeekdayLocator(byweekday=0))
for ax,l in ((ac,'(a)'),(ar,'(b)'),(aw,'(c)'),(cov,'(d)')):
    bb=ax.get_position(); fig.text(0.004,bb.y1,l,fontweight='bold',va='top',ha='left')
for lab,d in (('A','2026-11-11 12:00'),('B','2026-11-21 12:00'),('C','2026-12-09 12:00')):
    for ax in (ac,ar,aw): ax.axvline(pd.Timestamp(d),color=GREY,lw=0.6,ls=(0,(2,2)),zorder=0)
    ac.text(pd.Timestamp(d),61.6,lab,ha='center',va='bottom',fontweight='bold')
handles=[Line2D([],[],marker='o',ls='',ms=5,mfc=ORANGE,mec=ORANGE,label='video'),
         Line2D([],[],marker='o',ls='',ms=5,mfc=BLUE,mec=BLUE,label='node'),
         Line2D([],[],marker='o',ls='',ms=5,mfc=GREEN,mec=GREEN,label='WHOOP'),
         Line2D([],[],marker='o',ls='',ms=5,mfc=INK,mec=INK,label='check-in'),
         Line2D([],[],marker='o',ls='',ms=9,mfc='none',mec=RED,mew=1.2,label='beyond\nthreshold'),
         Line2D([],[],color=GREY,lw=0.8,label='baseline'),
         matplotlib.patches.Patch(facecolor='#D9D9D9',label='threshold')]
fig.legend(handles=handles,loc='upper left',bbox_to_anchor=(0.853,0.975),frameon=False,handlelength=1.2,handletextpad=0.5,labelspacing=0.55,borderaxespad=0)
fig.savefig('fig_daily.pdf'); fig.savefig('fig_daily.png',dpi=200); print('ok')
