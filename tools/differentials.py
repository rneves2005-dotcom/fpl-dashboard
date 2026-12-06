#!/usr/bin/env python3
"""Differential finder for a classic-league CHASE -- TOP-5 LEVERAGE edition.

The question that matters when you're chasing from 14th isn't "is this player
low-owned?" -- it's "do the managers AHEAD of me already have him?" A haul from
a player your top-5 don't own gains you points on all of them at once; a haul
from a player they all own changes nothing.

So this ranks PRIMARILY by top-5 ownership (fewer = better), NOT by an overall
ownership ceiling. Overall own% and whole-league ownership are shown as context,
because a pick owned by 0 of the top-5 but half the mid-pack is double-edged:
it catches the leaders but doesn't spring you clear of the chasers.

BUT leverage is worthless if the player won't deliver. Two hard gates come first:
 - RECENT minutes (not season aggregate): must have played last completed GW and
   be nailed over the last 4 -- catches role collapses a season total hides
   (e.g. an 11-minute cameo after a run of starts).
 - TEAM CONTEXT: the player's club must be in shape to actually produce points --
   recent form (pts/goals last 5) + the next-5 fixture run. A great xGI/90 on a
   broken, badly-scheduled team is hollow (system/team context BEFORE stats).
   Survives a weak-form team only if its fixtures are strongly easing (regression buy).

Tiers (by how many of the top-5 own the player):
  SPRING CLEAR   top5_own==0 AND league_start low  -> gains on ~everyone
  CATCH LEADERS  top5_own==0 AND league_start high  -> gains on top-5, shared w/ pack
  PARTIAL        top5_own==1                        -> gains on 4 of 5
  (top5_own>=2 kept in JSON but not boarded -- little leverage left)

Within a tier, rank by DELIVER = team-context (0.4) + player-quality (0.4) +
recent-minutes security (0.2). Player-quality blends xGI/90 + form (GK: form only).

Self-contained (FPL public API). League 940453, you = entry 37889.
Writes tools/differentials.json and prints a tiered board.  Report-only."""
import json, os, urllib.request, time, datetime, statistics
from collections import Counter

UA={'User-Agent':'Mozilla/5.0'}
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEAGUE=940453; ME=37889
TOPN=5              # the cohort you're chasing = league's top-5
NEXT=5             # fixture-swing horizon
PACK_HEAVY=8       # league_start >= this => "pack-heavy" (double-edged) tag
REC_N=4            # recent-minutes window (completed GWs)
REC_NAILED=3       # must have >=60' in this many of the last REC_N
FORM_N=5           # team-form window (completed GWs)
TEAM_FLOOR=-0.35   # drop players whose team-context z is below this ...
FIX_RESCUE=0.8     # ... unless next-5 fixtures are easing hard (fixture z above this)

def get(u):
    for _ in range(6):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=30))
        except Exception as e: last=e; time.sleep(1.3)
    raise RuntimeError('fetch failed: '+u+' :: '+str(last))

boot=get('https://fantasy.premierleague.com/api/bootstrap-static/')
EL={e['id']:e for e in boot['elements']}
TEAM={t['id']:t['short_name'] for t in boot['teams']}
POS={1:'GK',2:'DEF',3:'MID',4:'FWD'}
cur=[e['id'] for e in boot['events'] if e['is_current']]
gw=cur[0] if cur else max([e['id'] for e in boot['events'] if e['finished']] or [1])

# ---- fixture swing: avg difficulty of each team's next NEXT fixtures ----
fx=get('https://fantasy.premierleague.com/api/fixtures/')
upc={tid:[] for tid in TEAM}
for f in sorted([f for f in fx if f.get('event') and not f['finished'] and f['event']>=gw],
                key=lambda f:f['event']):
    upc[f['team_h']].append(f['team_h_difficulty'])
    upc[f['team_a']].append(f['team_a_difficulty'])
fdr={tid:(statistics.mean(v[:NEXT]) if v[:NEXT] else 3.0) for tid,v in upc.items()}

# ---- team form: pts/goals over the last FORM_N completed league GWs ----
tf={tid:{'pts':[],'gf':[],'ga':[]} for tid in TEAM}
fin=sorted([f for f in fx if f['finished'] and f.get('event') and f['event']<gw],
           key=lambda f:f['event'])
winlo=[f for f in fin if f['event']>=gw-FORM_N]
for f in winlo:
    h,a=f['team_h'],f['team_a']; hs,as_=f['team_h_score'],f['team_a_score']
    if hs is None: continue
    tf[h]['gf'].append(hs); tf[h]['ga'].append(as_)
    tf[a]['gf'].append(as_); tf[a]['ga'].append(hs)
    tf[h]['pts'].append(3 if hs>as_ else 1 if hs==as_ else 0)
    tf[a]['pts'].append(3 if as_>hs else 1 if hs==as_ else 0)
team_ppg={tid:(statistics.mean(v['pts']) if v['pts'] else 1.0) for tid,v in tf.items()}
team_gf ={tid:(sum(v['gf']) if v['gf'] else 0) for tid,v in tf.items()}

# ---- standings -> top-5 cohort + whole-league & top-5 ownership ----
st=[]; page=1
while True:
    d=get(f'https://fantasy.premierleague.com/api/leagues-classic/{LEAGUE}/standings/?page_standings={page}')
    for r in d['standings']['results']: st.append((r['entry'],r['entry_name'],r['rank']))
    if not d['standings']['has_next']: break
    page+=1; time.sleep(0.2)
st.sort(key=lambda x:x[2])
TOP5={s[0] for s in st[:TOPN]}
TOP5NAMES=[s[1] for s in st[:TOPN]]
def squad(eid):
    try: return {x['element'] for x in get(f'https://fantasy.premierleague.com/api/entry/{eid}/event/{gw}/picks/')['picks']}
    except Exception: return set()
mine=squad(ME); time.sleep(0.05)
top5own=Counter(); leaguestart=Counter()
for eid,tn,rk in st:
    s=squad(eid)
    for e in s: leaguestart[e]+=1
    if eid in TOP5:
        for e in s: top5own[e]+=1
    time.sleep(0.03)

# ---- Elite-17 (HoF) persistent ownership NOW and 3 GWs ago (front-run signal) ----
# Spine = HoF consensus (rank protection); rising cluster = front-run edge.
ids=json.load(open(os.path.join(ROOT,'hof_manager_ids.json')))
HOF=list(ids['verified'].values()); NHOF=len(HOF)
PREV=max(1,gw-3)
elite_now=Counter(); elite_prev=Counter()
for mid in HOF:
    try:
        p1=get(f'https://fantasy.premierleague.com/api/entry/{mid}/event/1/picks/')
        sq=set(x['element'] for x in p1['picks'])
    except Exception:
        sq=set()
    try: hist=get(f'https://fantasy.premierleague.com/api/entry/{mid}/history/')
    except Exception: hist={'chips':[]}
    fh=set(c['event'] for c in hist.get('chips',[]) if c['name']=='freehit')
    try: trs=sorted(get(f'https://fantasy.premierleague.com/api/entry/{mid}/transfers/'),
                    key=lambda t:(t['event'],t.get('time','')))
    except Exception: trs=[]
    byev={}
    for t in trs:
        if t['event'] in fh: continue
        byev.setdefault(t['event'],[]).append((t['element_in'],t['element_out']))
    curset=set(sq)
    for g in range(1,gw+1):
        for ein,eout in byev.get(g,[]): curset.discard(eout); curset.add(ein)
        if g==PREV:
            for e in curset: elite_prev[e]+=1
    for e in curset: elite_now[e]+=1
    time.sleep(0.03)

# ---- recent minutes: live for the last REC_N completed GWs ----
REC_GWS=[g for g in range(max(1,gw-REC_N),gw)]        # e.g. 8,9,10,11
recmin={}
for g in REC_GWS:
    L=get(f'https://fantasy.premierleague.com/api/event/{g}/live/')['elements']
    for x in L: recmin.setdefault(x['id'],{})[g]=x['stats']['minutes']
    time.sleep(0.08)
def last_mins(eid): return [recmin.get(eid,{}).get(g,0) for g in REC_GWS]

# ---- team-context z over the 20 teams (form + goals + fixture ease) ----
teams=list(TEAM)
def tz(fn):
    v=[fn(t) for t in teams]; return statistics.mean(v),(statistics.pstdev(v) or 1.0)
PPGm,PPGs=tz(lambda t:team_ppg[t]); GFm,GFs=tz(lambda t:team_gf[t]); FXm,FXs=tz(lambda t:5-fdr[t])
def team_ctx(t):
    zp=(team_ppg[t]-PPGm)/PPGs; zg=(team_gf[t]-GFm)/GFs; zx=((5-fdr[t])-FXm)/FXs
    return 0.45*zp+0.25*zg+0.30*zx, zx

# ---- position-normalised player quality (xGI/90, form) ----
def f90(e,key): return float(e.get(key,0) or 0)
def avail(e):
    if e['status'] in ('i','s','u'): return False
    c=e.get('chance_of_playing_next_round')
    return not (c is not None and c<75)
pool=[e for e in boot['elements'] if e['minutes']>=450]
by={1:[],2:[],3:[],4:[]}
for e in pool: by[e['element_type']].append(e)
def zs(lst,fn):
    v=[fn(e) for e in lst]; m=statistics.mean(v); s=statistics.pstdev(v) or 1.0; return m,s
XGI={pt:zs(by[pt],lambda e:f90(e,'expected_goal_involvements_per_90')) for pt in by}
FORM={pt:zs(by[pt],lambda e:f90(e,'form')) for pt in by}

cands=[]; cut_mins=0; cut_team=0
for e in boot['elements']:
    pt=e['element_type']; tid=e['team']
    if e['minutes']<200: continue
    if not avail(e): continue
    if e['id'] in mine: continue
    lm=last_mins(e['id'])
    if lm[-1]<45 or sum(1 for m in lm if m>=60)<REC_NAILED:            # RECENT xMin gate
        cut_mins+=1; continue
    ctx,fixz=team_ctx(tid)
    if ctx<TEAM_FLOOR and fixz<FIX_RESCUE:                             # TEAM-context gate
        cut_team+=1; continue
    xgi90=f90(e,'expected_goal_involvements_per_90')
    zu=(xgi90-XGI[pt][0])/XGI[pt][1]
    zf=(f90(e,'form')-FORM[pt][0])/FORM[pt][1]
    playerq=zf if pt==1 else (0.65*zu+0.35*zf)
    recsec=(statistics.mean(lm)/90.0)                                 # 0..1 nailed-ness
    e17=elite_now.get(e['id'],0); e17d=e17-elite_prev.get(e['id'],0)  # HoF-17 spine + 3-GW cluster
    elite_factor=e17/(NHOF or 1)+0.15*max(0,e17d)                     # consensus + front-run signal
    elite_aligned=(e17>=5 or e17d>=2)
    deliver=0.40*ctx+0.40*playerq+0.20*(recsec*2-1)+0.60*elite_factor # align with smart money
    t5=top5own.get(e['id'],0); lg=leaguestart.get(e['id'],0)
    if t5==0: tier='SPRING CLEAR' if lg<PACK_HEAVY else 'CATCH LEADERS'
    elif t5==1: tier='PARTIAL'
    else: tier='LOW-LEVERAGE'
    cands.append({
        'name':e['web_name'],'team':TEAM[tid],'pos':POS[pt],'price':e['now_cost']/10,
        'own':float(e['selected_by_percent']),'league_start':lg,'top5_own':t5,'tier':tier,
        'pack_heavy':lg>=PACK_HEAVY,'minutes':e['minutes'],'starts':e['starts'],
        'last4_min':lm,'team_ppg5':round(team_ppg[tid],2),'team_gf5':team_gf[tid],
        'team_ctx':round(ctx,2),'xgi90':round(xgi90,2),'form':float(e['form']),
        'ppg':float(e['points_per_game']),'pts':e['total_points'],
        'next5_fdr':round(fdr[tid],2),'elite_own':e17,'elite_add3':e17d,
        'elite_aligned':elite_aligned,'deliver':round(deliver,2)})

TIER_ORDER={'SPRING CLEAR':0,'CATCH LEADERS':1,'PARTIAL':2,'LOW-LEVERAGE':3}
cands.sort(key=lambda c:(TIER_ORDER[c['tier']],-c['deliver']))

out={'generated':datetime.datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'),'gw':gw,
     'league':LEAGUE,'me':ME,'topn':TOPN,'top5_names':TOP5NAMES,'next':NEXT,
     'rec_n':REC_N,'rec_nailed':REC_NAILED,'form_n':FORM_N,'team_floor':TEAM_FLOOR,
     'pack_heavy':PACK_HEAVY,'rec_gws':REC_GWS,'nhof':NHOF,'candidates':cands}
json.dump(out,open(os.path.join(ROOT,'tools','differentials.json'),'w'),ensure_ascii=False,indent=1)

def board(tier,n=8):
    rows=[c for c in cands if c['tier']==tier][:n]
    if not rows:
        print(f"\n=== {tier} === (none cleared the minutes+team gates)"); return
    note={'SPRING CLEAR':'top-5 own 0 + light in your league -> gains on ~everyone',
          'CATCH LEADERS':'top-5 own 0 but pack-heavy -> catches leaders, shared with chasers',
          'PARTIAL':'owned by 1 of the top-5 -> gains on the other 4'}[tier]
    print(f"\n=== {tier} === ({note})")
    print(f"  {'player':<13}{'tm':<4}{'pos':<4}{'£':>5} {'lg':>3}{'t5':>3} {'E17':>4}{'Δ3':>4} {'teamPPG':>7} {'fdr5':>5} {'xGI90':>6} {'form':>5} {'DELIV':>6}")
    for c in rows:
        ph='*' if c['pack_heavy'] else ' '
        star='★' if c['elite_aligned'] else ' '
        print(f"  {c['name']:<13}{c['team']:<4}{c['pos']:<4}{c['price']:>5} {c['league_start']:>3}{c['top5_own']:>3}{ph}{star}{c['elite_own']:>2}{c['elite_add3']:>+4} {c['team_ppg5']:>7} {c['next5_fdr']:>5} {c['xgi90']:>6} {c['form']:>5} {c['deliver']:>6}")

print(f"GW{gw} · LEVERAGE+ELITE finder · chasing top-{TOPN}: {TOP5NAMES}")
print(f"gates: avail + played last GW + {REC_NAILED}/{REC_N} recent 60'+ · team-context>={TEAM_FLOOR} (or easing fixtures)")
print(f"cut {cut_mins} recent-mins, {cut_team} weak-team · E17=HoF-17 own /{NHOF}, Δ3=3-GW cluster, ★=elite-aligned(>=5 or +2), *=pack-heavy")
for t in ('SPRING CLEAR','CATCH LEADERS','PARTIAL'): board(t)
print(f"\nwrote tools/differentials.json · {len(cands)} candidates across tiers")
