#!/usr/bin/env python3
"""Blend backtest — validates the recency weight used by expPPG (process.html / transfer_suggest.py).

For each past GW, predicts every player's per-90 output from PRIOR data only, at a sweep of
season/last-5 blend weights, and scores each against what they actually did next (points + xGI rate).
Finding (GW12): heavy recency HURTS rate prediction and is a wash on points; optimum weight ~0.20.
That is why the engine default is 0.20 (toggle 0.35). Re-run as the season grows to re-tune.

Usage: python3 tools/blend_backtest.py
"""
import json,urllib.request,concurrent.futures as cf
UA={'User-Agent':'Mozilla/5.0'}
def get(u): return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40))
FPL='https://fantasy.premierleague.com/api'
bs=get(f'{FPL}/bootstrap-static/')
etype={e['id']:e['element_type'] for e in bs['elements']}
played=sorted({f['event'] for f in get(f'{FPL}/fixtures/') if f['event'] and (f['finished'] or f['started'])})
def live(g):
    try: return g,get(f'{FPL}/event/{g}/live/')
    except: return g,None
with cf.ThreadPoolExecutor(max_workers=12) as ex: L=dict(ex.map(live,played))
# per-player series: {pid: {gw:(xg,xa,min,pts)}}
S={}
for g in played:
    d=L.get(g)
    if not d: continue
    for x in d['elements']:
        s=x['stats']; mn=float(s.get('minutes',0) or 0)
        S.setdefault(x['id'],{})[g]=(float(s.get('expected_goals',0) or 0),float(s.get('expected_assists',0) or 0),mn,s.get('total_points',0))
def spearman(xs,ys):
    n=len(xs)
    def ranks(v):
        order=sorted(range(n),key=lambda i:v[i]); r=[0]*n; i=0
        while i<n:
            j=i
            while j+1<n and v[order[j+1]]==v[order[i]]: j+=1
            avg=(i+j)/2+1
            for k in range(i,j+1): r[order[k]]=avg
            i=j+1
        return r
    rx,ry=ranks(xs),ranks(ys)
    mx=sum(rx)/n; my=sum(ry)/n
    num=sum((a-mx)*(b-my) for a,b in zip(rx,ry))
    den=(sum((a-mx)**2 for a in rx)*sum((b-my)**2 for b in ry))**0.5
    return num/den if den else 0
WEIGHTS=[0.0,0.2,0.35,0.5,0.65,0.8,1.0]
TESTGWS=[g for g in played if g>=6]
# build prediction/actual pairs per weight; target = actual points in GW t (started, min>=60)
pts_pairs={w:[] for w in WEIGHTS}; xgi_pairs={w:[] for w in WEIGHTS}
N=0
for t in TESTGWS:
    for pid,ser in S.items():
        if t not in ser: continue
        xg_t,xa_t,mn_t,pts_t=ser[t]
        if mn_t<60: continue                       # clean forward observation
        prior=[(g,ser[g]) for g in sorted(ser) if g<t]
        tot_min=sum(v[2] for _,v in prior)
        if len(prior)<4 or tot_min<270: continue    # need real history
        season=(sum(v[0]+v[1] for _,v in prior)/tot_min*90)
        last5=prior[-5:]; m5=sum(v[2] for _,v in last5)
        if m5<90: continue
        recent=(sum(v[0]+v[1] for _,v in last5)/m5*90)
        actual_xgi90=(xg_t+xa_t)/mn_t*90
        N+=1
        for w in WEIGHTS:
            pred=(1-w)*season+w*recent
            pts_pairs[w].append((pred,pts_t)); xgi_pairs[w].append((pred,actual_xgi90))
print(f"Backtest: {len(TESTGWS)} test GWs {TESTGWS}, {N} player-GW observations (min>=60, >=4 prior apps)\n")
print(f"{'blend w':>8} {'ρ vs next-GW pts':>18} {'ρ vs next-GW xGI90':>20}")
print(f"{'(0=season)':>8}")
best_p=max(WEIGHTS,key=lambda w:spearman([a for a,_ in pts_pairs[w]],[b for _,b in pts_pairs[w]]))
for w in WEIGHTS:
    rp=spearman([a for a,_ in pts_pairs[w]],[b for _,b in pts_pairs[w]])
    rx=spearman([a for a,_ in xgi_pairs[w]],[b for _,b in xgi_pairs[w]])
    tag=' <= best (pts)' if w==best_p else (' (season-only)' if w==0 else (' (default 0.35)' if w==0.35 else (' (last-5 toggle)' if w==0.65 else '')))
    print(f"{w:>8.2f} {rp:>18.4f} {rx:>20.4f}{tag}")
