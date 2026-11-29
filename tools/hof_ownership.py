#!/usr/bin/env python3
"""Build tools/hof_ownership.json — HoF OWNERSHIP EVOLUTION matrix.

Rows = players (most-owned first). Columns = gameweeks. Each cell is the running
count of the 17 HoF managers who own that player that week. When a manager ADDS
a player in a week, that week records the adder's name (and drops are recorded
too), so you can read how the template built, week by week.

Persistent ownership: a manager's squad = GW1 starting XI+bench, plus every
PERMANENT transfer applied in order. Free-Hit weeks are excluded (that squad
reverts, so it never changes persistent ownership). Wildcards are kept.

Self-contained (FPL API via hof_manager_ids.json), mirrors tools/hof_matrix.py."""
import json, os, urllib.request, time, datetime

UA={'User-Agent':'Mozilla/5.0'}
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PEAK_MIN=5   # a player appears if it was ever owned by >=5 of the 17 (template-ish)

def get(u):
    for _ in range(5):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=30))
        except Exception: time.sleep(1.5)
    raise RuntimeError('fetch failed: '+u)

ids=json.load(open(os.path.join(ROOT,'hof_manager_ids.json')))
HOF=ids['verified']                       # 17 HoF
SHORT={mid:name.split()[-1] for name,mid in HOF.items()}
MINE_ENTRY=37889                          # Rui's classic entry (Rui Comeback Team)
POS={1:'GK',2:'DEF',3:'MID',4:'FWD'}

boot=get('https://fantasy.premierleague.com/api/bootstrap-static/')
EL={e['id']:(e['web_name'],e['team'],e['element_type']) for e in boot['elements']}
# public (whole-field) signal: overall ownership % + this-GW net transfers (the chase)
OWN={e['id']:(float(e['selected_by_percent']),
              int(e.get('transfers_in_event',0))-int(e.get('transfers_out_event',0)))
     for e in boot['elements']}
TEAM={t['id']:t['short_name'] for t in boot['teams']}
CUR=max([e['id'] for e in boot['events'] if e['is_current']] or [e['id'] for e in boot['events'] if e['finished']] or [1])
GWS=list(range(1,CUR+1))

# Rui's current squad (to mark which template players he already owns)
mine=set(); mine_ok=False
try:
    mp=get(f'https://fantasy.premierleague.com/api/entry/{MINE_ENTRY}/event/{CUR}/picks/')
    mine=set(x['element'] for x in mp['picks']); mine_ok=True
except Exception:
    pass

# per-manager persistent squad timeline
owns={mid:{} for mid in HOF.values()}
for mid in HOF.values():
    try:
        p1=get(f'https://fantasy.premierleague.com/api/entry/{mid}/event/1/picks/')
        squad=set(x['element'] for x in p1['picks'])
    except Exception:
        squad=set()
    hist=get(f'https://fantasy.premierleague.com/api/entry/{mid}/history/')
    fh=set(c['event'] for c in hist.get('chips',[]) if c['name']=='freehit')
    trs=sorted(get(f'https://fantasy.premierleague.com/api/entry/{mid}/transfers/'),
               key=lambda t:(t['event'],t.get('time','')))
    byev={}
    for t in trs:
        if t['event'] in fh: continue     # FH transfers revert -> ignore for persistent ownership
        byev.setdefault(t['event'],[]).append((t['element_in'],t['element_out']))
    cur=set(squad)
    for gw in GWS:
        for ein,eout in byev.get(gw,[]):
            cur.discard(eout); cur.add(ein)
        owns[mid][gw]=set(cur)
    time.sleep(0.05)

# add/drop attribution from NET week-to-week change (ignores within-week churn)
adds={}   # (elid, gw) -> [manager short]
drops={}  # (elid, gw) -> [manager short]
for mid in owns:
    for gw in GWS:
        if gw==1: continue                # GW1 = starting squads, not attributed
        gained=owns[mid][gw]-owns[mid][gw-1]
        lost=owns[mid][gw-1]-owns[mid][gw]
        for e in gained: adds.setdefault((e,gw),[]).append(SHORT[mid])
        for e in lost: drops.setdefault((e,gw),[]).append(SHORT[mid])

# ownership count per player per gw
allp=set()
for mid in owns:
    for gw in GWS: allp|=owns[mid][gw]
RECENT=GWS[-3:]                            # last 3 gameweeks (for emerging/trend)
players=[]
for e in allp:
    counts=[sum(1 for mid in owns if e in owns[mid][gw]) for gw in GWS]
    peak=max(counts); curc=counts[-1]
    # emerging = had a 3+ consensus add in any of the last 3 GWs (front-run target, even if total still low)
    emerging=any(len(adds.get((e,gw),[]))>=3 for gw in RECENT)
    if peak<PEAK_MIN and not emerging: continue
    w,tm,pt=EL.get(e,('?',0,0))
    A={str(gw):adds[(e,gw)] for gw in GWS if (e,gw) in adds}
    D={str(gw):drops[(e,gw)] for gw in GWS if (e,gw) in drops}
    trend=curc-(counts[-4] if len(counts)>=4 else counts[0])   # net ownership change over last 3 GWs
    ow,pnet=OWN.get(e,(0.0,0))                                  # public ownership % + this-GW net transfers
    players.append({'name':w,'team':TEAM.get(tm,'?'),'pos':POS.get(pt,'?'),'mine':e in mine,
                    'cur':curc,'peak':peak,'trend':trend,'rising':emerging,'own':round(ow,1),'pnet':pnet,
                    'counts':counts,'adds':A,'drops':D})
# most-owned now at top; tiebreak peak, then name
players.sort(key=lambda p:(-p['cur'],-p['peak'],p['name']))

out={'generated':datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'),
     'gw':CUR,'n':len(HOF),'gws':GWS,'peak_min':PEAK_MIN,
     'mine_entry':MINE_ENTRY,'mine_ok':mine_ok,'players':players}
json.dump(out,open(os.path.join(ROOT,'tools','hof_ownership.json'),'w'),ensure_ascii=False)
print(f"wrote tools/hof_ownership.json · {len(players)} players (peak>={PEAK_MIN}) · GW1..{CUR}")
# threshold preview for choosing PEAK_MIN
for t in (4,5,6,7,8,10):
    n=sum(1 for e in allp if max(sum(1 for mid in owns if e in owns[mid][gw]) for gw in GWS)>=t)
    print(f"  peak>={t}: {n} players")
print("top 8 now:", [(p['name'],p['cur'],'peak',p['peak']) for p in players[:8]])
