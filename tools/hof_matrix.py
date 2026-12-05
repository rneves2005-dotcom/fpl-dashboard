#!/usr/bin/env python3
"""Build tools/hof_matrix.json — the 17 HoF managers' weekly transfers IN
(players ADDED), gameweek by gameweek, for the Elite 27 Tracker page.

Free-Hit weeks are excluded (those transfers revert the next week, so they are
noise). Wildcard weeks are kept and flagged (permanent squad changes). Players
3+ HoF managers brought in the same week are the consensus ('cluster') buys.

Self-contained: pulls each manager's history + transfers from the FPL API using
hof_manager_ids.json. Mirrors tools/elite_playbook.py so the deadline task can
run both and commit the JSON for GitHub Pages to serve."""
import json, os, urllib.request, time, datetime

UA={'User-Agent':'Mozilla/5.0'}
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def get(u):
    for _ in range(5):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=30))
        except Exception: time.sleep(1.5)
    raise RuntimeError('fetch failed: '+u)

ids=json.load(open(os.path.join(ROOT,'hof_manager_ids.json')))
HOF=ids['verified']                       # 17 HoF: name -> entry id
MARK={'Tom Dollimore':'🧭','Ben Crellin':'⏰'}
CHIPLABEL={'wildcard':'WC','freehit':'FH','bboost':'BB','3xc':'TC','manager':'AM'}
chipcnt={}                                # gw -> {label: count} across the 17

boot=get('https://fantasy.premierleague.com/api/bootstrap-static/')
EL={e['id']:(e['web_name'],e['team']) for e in boot['elements']}
TEAM={t['id']:t['short_name'] for t in boot['teams']}
fin=[e['id'] for e in boot['events'] if e['finished']]
curl=[e['id'] for e in boot['events'] if e['is_current']]
CUR=max(curl or fin or [1])
GWS=list(range(2,CUR+1))                  # GW1 = initial squad, no transfers

managers=[]
for name,mid in HOF.items():
    hist=get(f'https://fantasy.premierleague.com/api/entry/{mid}/history/')
    fh=sorted(c['event'] for c in hist.get('chips',[]) if c['name']=='freehit')
    wc=sorted(c['event'] for c in hist.get('chips',[]) if c['name']=='wildcard')
    for c in hist.get('chips',[]):        # tally every chip by GW (for the chips strip)
        lbl=CHIPLABEL.get(c['name'],c['name'].upper())
        chipcnt.setdefault(c['event'],{})
        chipcnt[c['event']][lbl]=chipcnt[c['event']].get(lbl,0)+1
    trs=get(f'https://fantasy.premierleague.com/api/entry/{mid}/transfers/')
    cells={}
    for t in trs:
        gw=t['event']
        if gw in fh: continue             # drop Free-Hit week transfers (they revert)
        w,tm=EL.get(t['element_in'],('?',0))
        cells.setdefault(str(gw),[]).append([w,TEAM.get(tm,'?')])
    tot=sum(len(v) for v in cells.values())
    managers.append({'name':name,'short':name.split()[-1],'mark':MARK.get(name,''),
                     'fh':fh,'wc':wc,'tot':tot,'cells':cells})
    time.sleep(0.05)

# weekly cluster counts, split conviction vs wildcard.
# Free-Hit transfers are already dropped (they revert). A transfer made in a
# manager's WILDCARD week is a structural rebuild pick (weaker signal); a
# transfer in a non-chip week is a CONVICTION buy (they paid a hit / spent a FT).
# Each cluster entry: [web_name, team, total, conviction, wildcard].
clusters={}
for gw in GWS:
    cnt={}                                          # k -> [total, conviction, wildcard]
    for m in managers:
        onwc = gw in m['wc']
        for w,tm in m['cells'].get(str(gw),[]):
            k=(w,tm); a=cnt.setdefault(k,[0,0,0])
            a[0]+=1
            if onwc: a[2]+=1
            else:    a[1]+=1
    lst=[[w,tm,c[0],c[1],c[2]] for (w,tm),c in cnt.items()]
    lst.sort(key=lambda x:(-x[3],-x[2]))            # conviction first, then total
    clusters[str(gw)]=[x for x in lst if x[2]>=2]   # keep 2+ total (3+ = highlighted consensus)

managers.sort(key=lambda m:(m['tot'],m['name']))     # most disciplined on top

# chips in play each week: {gw:{FH,WC,BB,TC,clean}} across the N managers.
# A high Free-Hit count means that week's ACTUAL picks are temporary (revert next
# week) -> read the ownership row, not raw picks, on those weeks.
N=len(managers)
CHIPS={}
for gw in range(1,CUR+1):
    cc=dict(chipcnt.get(gw,{}))
    cc['clean']=N-sum(cc.values())
    CHIPS[str(gw)]=cc

out={'generated':datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'),
     'gw':CUR,'n':len(managers),'gws':GWS,'managers':managers,'clusters':clusters,'chips':CHIPS}
p=os.path.join(ROOT,'tools','hof_matrix.json')
json.dump(out,open(p,'w'),ensure_ascii=False)
print(f'wrote {p} · {len(managers)} HoF · GW2..{CUR}')
cw=CHIPS[str(CUR)]; print(f'  GW{CUR} chips: '+' · '.join(f'{v} {k}' for k,v in cw.items() if v))
big=[(gw,[x for x in clusters[str(gw)] if x[2]>=3]) for gw in GWS]
for gw,top in big:
    if top: print(f'  GW{gw}: '+', '.join(f'{w}({tm}) x{c} [{cv} conv+{wc} wc]' for w,tm,c,cv,wc in top))
