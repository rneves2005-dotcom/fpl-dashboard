#!/usr/bin/env python3
"""FPL squad score: expected points per game over the next H gameweeks from all leading indicators.
Trained on DC-era seasons only. Usage: squad_score.py now [gw=19]   -> scores, buy/sell list, best transfers, wildcard squad
       add 'inplay' to count matches in progress as if players on the pitch finish them
       squad_score.py eval          -> out-of-season test and weights
Training data: tools/cache/fpl_2025-26 (vaastav archive). Advice only; never touches the FPL account."""
import csv,sys,os,json,time,math,collections,urllib.request,numpy as np,warnings;warnings.filterwarnings("ignore")
from concurrent.futures import ThreadPoolExecutor
from scipy.stats import spearmanr
HERE=os.path.dirname(os.path.abspath(__file__));csv.field_size_limit(10**9);H=5;ENTRY=37889
B="https://fantasy.premierleague.com/api/"
def get(p):
    for k in range(4):
        try:return json.loads(urllib.request.urlopen(urllib.request.Request(B+p,headers={"User-Agent":"Mozilla/5.0"}),timeout=25).read().decode())
        except Exception as x:er=x
    raise er
POS=dict(GK=1,GKP=1,DEF=2,MID=3,FWD=4)
class Season:
    def __init__(s):s.rows=collections.defaultdict(list);s.fx=[];s.pen=set();s.meta={}
    def finish(s):
        tx=collections.defaultdict(float);gof={}
        for h in s.rows.values():
            for r in h:tx[r['fix'],r['t']]+=r['xg']
        s.sched=collections.defaultdict(list);s.TR=collections.defaultdict(list)
        for f in s.fx:
            a,h,g=f['a'],f['h'],f['g']
            if g is None:continue
            s.sched[h].append((g,a,1,f['fh']));s.sched[a].append((g,h,0,f['fa']))
            if f['done']:s.TR[h].append((g,tx[f['id'],h],tx[f['id'],a]));s.TR[a].append((g,tx[f['id'],a],tx[f['id'],h]))
        for d in(s.sched,s.TR):
            for t in d:d[t].sort()
        s.mem={}
        for h in s.rows.values():h.sort(key=lambda r:(r['g'],r['ko']))
    def tm(s,t,g,i):
        k=(t,g,i)
        if k not in s.mem:
            r=[z[i] for z in s.TR[t] if z[0]<g];s.mem[k]=(.5*np.mean(r)+.5*np.mean(r[-6:])+0) if r else 1.45
        return s.mem[k]
def archive(D):
    s=Season();rd=lambda f:list(csv.DictReader(open(f"{D}/{f}.csv",encoding="utf-8",errors="replace")))
    F={x['id']:x for x in rd("fixtures")};M=rd("merged_gw");gof={x['fixture']:int(x['GW']) for x in M}
    s.fx=[dict(id=i,h=f['team_h'],a=f['team_a'],g=gof.get(i),fh=int(f['team_h_difficulty']),fa=int(f['team_a_difficulty']),done=True) for i,f in F.items()]
    s.pen={x['id'] for x in rd("players_raw") if x['penalties_order'] in('1','1.0')}
    for x in M:
        if x['position'] not in POS:continue
        f=F[x['fixture']];hm=x['was_home']=='True';fl=lambda k:float(x[k] or 0)
        s.rows[x['element']].append(dict(g=int(x['GW']),ko=x['kickoff_time'],fix=x['fixture'],p=POS[x['position']],n=x['name'],t=f['team_h'] if hm else f['team_a'],min=fl('minutes'),pts=fl('total_points'),tin=fl('transfers_in'),tout=fl('transfers_out'),sel=fl('selected'),price=fl('value')/10,xg=fl('expected_goals'),xgi=fl('expected_goal_involvements'),dc=fl('defensive_contribution'),sv=fl('saves')))
    s.finish();return s
def live():
    c=os.path.join(HERE,"cache","squad_score_live.json")
    if os.path.exists(c) and time.time()-os.path.getmtime(c)<600:b,fx,hs=json.load(open(c))
    else:
        b=get("bootstrap-static/");fx=get("fixtures/");ids=[e['id'] for e in b['elements'] if e['minutes']>0]
        hs=dict(zip(map(str,ids),ThreadPoolExecutor(14).map(lambda i:get(f"element-summary/{i}/")['history'],ids)));json.dump([b,fx,hs],open(c,"w"))
    s=Season();F={f['id']:f for f in fx};E={e['id']:e for e in b['elements']};s.b=b;s.E=E;s.T={t['id']:t['short_name'] for t in b['teams']}
    s.fx=[dict(id=f['id'],h=f['team_h'],a=f['team_a'],g=f['event'],fh=f['team_h_difficulty'],fa=f['team_a_difficulty'],done=f['finished_provisional']) for f in fx]
    s.pen={e['id'] for e in b['elements'] if e['penalties_order']==1}
    for i,h in hs.items():
        e=E[int(i)]
        for x in h:
            f=F[x['fixture']]
            if 'inplay' in sys.argv and f['started'] and not f['finished_provisional'] and x['minutes']>=f['minutes']-6:x=dict(x,minutes=90)
            if not f['finished_provisional'] and not('inplay' in sys.argv and f['started'] and x['minutes']>0):continue
            s.rows[int(i)].append(dict(g=x['round'],ko=x['kickoff_time'],fix=x['fixture'],p=e['element_type'],n=e['web_name'],t=f['team_h'] if x['was_home'] else f['team_a'],min=x['minutes'],pts=x['total_points'],tin=x['transfers_in'],tout=x['transfers_out'],sel=x['selected'],price=x['value']/10,xg=float(x['expected_goals']),xgi=float(x['expected_goal_involvements']),dc=x['defensive_contribution'],sv=x['saves']))
    s.finish();return s
dcpt=lambda r:2.0*((r['p']==2 and r['dc']>=10) or (r['p']>2 and r['dc']>=12))
PX={1:0,2:.09,3:.30,4:.42};PD={1:0,2:.7,3:.35,4:.05}
def feats(s,i,pr,G,t,tin,sel,price,outr=0.):
    p=pr[-1]['p'];L3=pr[-3:];L6=pr[-6:];ap=[r for r in pr if r['min']>0];M=sum(r['min'] for r in pr);M6=sum(r['min'] for r in L6);st=[r for r in pr if r['min']>=45]
    sc=[z for z in s.sched[t] if G<=z[0]<G+H]
    if not sc:return None
    lf=np.mean([s.tm(t,G,1)*s.tm(o,G,2)/1.45*(1.1 if h else .9) for g,o,h,d in sc]);la=[s.tm(o,G,1)*s.tm(t,G,2)/1.45*(.9 if h else 1.1) for g,o,h,d in sc]
    return dict(outr=outr,p=p,m1=pr[-1]['min'],m3=np.mean([r['min'] for r in L3]),m6=np.mean([r['min'] for r in L6]),tin=tin,own=sel,price=price,form=np.mean([r['pts'] for r in pr[-4:]]),ppg=(sum(r['pts'] for r in ap)+9)/(len(ap)+3),xgiS=(sum(r['xgi'] for r in pr)+3*PX[p])/(M/90+3),xgi6=(sum(r['xgi'] for r in L6)+2*PX[p])/(M6/90+2),dc=(sum(map(dcpt,st))+4*PD[p])/(len(st)+4),lf=lf,cs=np.mean([math.exp(-z) for z in la]),fdr=-np.mean([z[3] for z in sc]),pen=float(i in s.pen),fwd=float(p==4),sv=(sum(r['sv'] for r in pr)+3*2.7)/(M/90+3) if p==1 else 0)
COMMON=['m1','m3','m6','tin','own','price','form','ppg']
FS={1:COMMON+['cs','fdr','sv'],2:COMMON+['xgiS','xgi6','dc','cs','fdr'],3:COMMON+['xgiS','xgi6','dc','lf','cs','fdr','pen','fwd']};grp=lambda p:min(p,3)
def ranks(q):
    for gp in(1,2,3):
        z=[r for r in q if grp(r['p'])==gp]
        for k in('tin','own','outr'):
            v=np.sort([r[k] for r in z])
            for r in z:r[k]=float(np.searchsorted(v,r[k],side='left')/max(len(v)-1,1))
        for r in z:r['hs']=float(r['outr']>=.9 and r['own']>=.8)
def panel(s,last):
    P=[]
    for G in range(5,last+1):
        W=[]
        for i,h in s.rows.items():
            now=[r for r in h if r['g']==G];pr=[r for r in h if r['g']<G];fu=[r for r in h if G<=r['g']<G+H]
            if not now or len(pr)<3:continue
            if max(pr[-1]['min'],np.mean([r['min'] for r in pr[-3:]]))<45:continue
            f=feats(s,i,pr,G,now[0]['t'],now[0]['tin'],now[0]['sel'],now[0]['price'],now[0]['tout']/max(now[0]['sel'],2000))
            if f:f.update(G=G,i=i,n=now[0]['n'],y=np.mean([r['pts'] for r in fu]),y1=np.mean([r['pts'] for r in now]),full=G+H-1<=s.last);W.append(f)
        ranks(W);P+=W
    return P
def fit(P,lam=150):
    M={}
    for gp in(1,2,3):
        q=[r for r in P if grp(r['p'])==gp];X=np.array([[r[k] for k in FS[gp]] for r in q],float);mu,sd=X.mean(0),X.std(0)+1e-9;Z=(X-mu)/sd;y=np.array([r['y'] for r in q]);M[gp]=(mu,sd,np.linalg.solve(Z.T@Z+lam*np.eye(Z.shape[1]),Z.T@(y-y.mean())),y.mean())
    return M
def pred(M,q):
    for r in q:mu,sd,b,c=M[grp(r['p'])];r['s']=float(((np.array([r[k] for k in FS[grp(r['p'])]])-mu)/sd)@b+c)
if __name__=="__main__":
    A=archive(os.path.join(HERE,"cache","fpl_2025-26"));A.last=38;L=live();L.last=max(r['g'] for h in L.rows.values() for r in h)
    PA=panel(A,38-H+1);PL=[r for r in panel(L,L.last-H+1)];print("training rows 2025/26",len(PA),"| 2026/27",len(PL),"| 2026/27 weeks",sorted({r['G'] for r in PL}))
    if 'eval' in sys.argv:
        SG=['s','tin','outr','own','ppg','form','xgiS','price','fdr','m3']
        for nm,tr,te in(("train 25/26 -> test 26/27",PA,PL),("train 26/27 -> test 25/26",PL,PA)):
            pred(fit(tr),te);GW=sorted({r['G'] for r in te});print("\n==",nm,"weeks",len(GW))
            for gp,l in((0,"ALL"),(1,"GK"),(2,"DEF"),(3,"MID+FWD")):
                o=[]
                for k in SG:
                    v=[spearmanr([r[k] for r in te if r['G']==g and gp in(0,grp(r['p']))],[r['y'] for r in te if r['G']==g and gp in(0,grp(r['p']))])[0] for g in GW];o.append(f"{'SCORE' if k=='s' else k} {np.nanmean(v):+.2f}")
                print(f"  {l:8} next-{H} link: "+" ".join(o))
            q=sorted(te,key=lambda r:r['s']);n=len(q);print("  score decile -> actual pts/game:",[round(np.mean([r['y'] for r in q[n*d//10:n*(d+1)//10]]),2) for d in range(10)]," predicted:",[round(np.mean([r['s'] for r in q[n*d//10:n*(d+1)//10]]),2) for d in range(10)])
            sim=collections.defaultdict(list);bk=[]
            for g in GW:
                W=[r for r in te if r['G']==g];sq=[]
                for p,c in((1,2),(2,5),(3,5),(4,3)):sq+=sorted([r for r in W if r['p']==p],key=lambda r:-r['own'])[:c]
                ids={r['i'] for r in sq}
                for k in('s','tin','ppg','form','xgiS','own'):
                    z={p:(np.mean([r[k] for r in W if r['p']==p]),np.std([r[k] for r in W if r['p']==p])+1e-9) for p in(1,2,3,4)};best=[]
                    for o_ in sq:
                        c=[r for r in W if r['p']==o_['p'] and r['i'] not in ids and r['price']<=o_['price']+.5]
                        if c:i_=max(c,key=lambda r:r[k]);d=(i_[k]-o_[k]) if k=='s' else (i_[k]-o_[k])/z[o_['p']][1];best.append((d,H*(i_['y']-o_['y'])))
                    best.sort(reverse=True);sim[k]+=[best[0][1]];sim[k+' top3']+=[np.mean([b_[1] for b_ in best[:3]])]
                    if k=='s':bk+=best
                sim['random']+=[np.mean([H*(np.mean([r['y'] for r in W if r['p']==o_['p'] and r['i'] not in ids and r['price']<=o_['price']+.5])-o_['y']) for o_ in sq if any(r['p']==o_['p'] and r['i'] not in ids and r['price']<=o_['price']+.5 for r in W)])]
            print(f"  ONE TRANSFER from the template squad, gain over {H} GWs (mean, se):",{k:f"{np.mean(v):+.1f} ({np.std(v,ddof=1)/len(v)**.5:.1f})" for k,v in sim.items()})
            print("  by predicted gain over 5 GWs:",{f"{a}-{b_}":(f"n{len(v)}",f"{np.mean(v):+.1f}",f"{100*np.mean(np.array(v)>0):.0f}% positive") for a,b_ in((-20,0),(0,2),(2,4),(4,6),(6,30)) for v in[[y for d,y in bk if a<=H*d<b_]] if v})
        M=fit(PA+PL)
        for gp in(1,2,3):print("\nweights (pts/game per 1 SD)",{1:'GK',2:'DEF',3:'MID+FWD'}[gp],sorted(((k,round(float(w),2)) for k,w in zip(FS[gp],M[gp][2])),key=lambda z:-abs(z[1])))
    if 'now' in sys.argv:
        from scipy.optimize import milp,LinearConstraint,Bounds
        G0=int(next((a.split('=')[1] for a in sys.argv if a.startswith('gw=')),19));M=fit(PA+PL);b=L.b;E=L.E;T=L.T;Q=[]
        for i,h in L.rows.items():
            e=E[i]
            if len(h)<1 or e['status'] in('u','n'):continue
            f=feats(L,i,h,G0,e['team'],e['transfers_in_event'],float(e['selected_by_percent']),e['now_cost']/10,e['transfers_out_event']/max(float(e['selected_by_percent'])/100*b['total_players'],2000))
            if f:f.update(i=i,n=e['web_name'],club=T[e['team']],e=e,pool=max(f['m1'],f['m3'])>=45);Q.append(f)
        for gp in(1,2,3):
            z=[r for r in Q if grp(r['p'])==gp]
            for k in('tin','own','outr'):
                v=np.sort([r[k] for r in z if r['pool']])
                for r in z:r['raw_'+k]=r[k];r[k]=float(min(1,np.searchsorted(v,r[k])/max(len(v)-1,1)))
            for r in z:r['hs']=float(r.get('outr',0)>=.9 and r.get('own',0)>=.8)
        pred(M,Q);pool=[r for r in Q if r['pool']];mu,sd=np.mean([r['s'] for r in pool]),np.std([r['s'] for r in pool])
        for r in Q:
            c=r['e']['chance_of_playing_next_round'];r['av']=1 if c is None else c/100;r['x']=r['s']*(1 if r['av']>=1 else .5+.5*r['av'] if r['av']>0 else .4);r['score']=int(np.clip(round(50+17*(r['x']-mu)/sd),0,100))
        fxs=lambda t:" ".join(f"{T[o] if h else T[o].lower()}{d}" for g,o,h,d in L.sched[t] if G0<=g<G0+H)
        line=lambda r:f"{r['score']:3} {r['x']:.2f} {r['n'][:15]:15}{r['club']} £{r['price']:<4} m3 {r['m3']:3.0f} m1 {r['m1']:2.0f} form {r['form']:.1f} ppg {r['ppg']:.1f} xgi {r['xgi6']:.2f} DC {r['dc']:.2f} buy% {100*r['tin']:.0f} own {r['raw_own']:.0f}% sold% {100*r['outr']:.0f}{'*HEAVILY SOLD' if r['hs'] else ''} {'PEN ' if r['pen'] else ''}[{r['e']['status']}{'' if r['av']==1 else ' '+str(int(100*r['av']))}] {fxs(r['e']['team'])} {r['e']['news'][:40]}"
        print(f"\nAVERAGE REGULAR {mu:.2f} pts/game sd {sd:.2f}; score 50 = average, 17 per sd; GW{G0}-{G0+H-1}; UPPER=home")
        for p,n in((1,7),(2,14),(3,17),(4,10)):
            print("\n"+["","GK","DEF","MID","FWD"][p]);[print("  "+line(r)) for r in sorted([r for r in pool if r['p']==p],key=lambda r:-r['x'])[:n]]
        cur=next(e['id'] for e in b['events'] if e['is_current']);fh={c['event'] for c in get(f"entry/{ENTRY}/history/")['chips'] if c['name']=='freehit'};pk=get(f"entry/{ENTRY}/event/{cur-1 if cur in fh else cur}/picks/");tr=[t for t in get(f"entry/{ENTRY}/transfers/") if t['event'] not in fh];bank=pk['entry_history']['bank']/10;R={r['i']:r for r in Q};S=[]
        for q in pk['picks']:
            e=E[q['element']];ins=[t for t in tr if t['element_in']==e['id']];buy=max(ins,key=lambda t:t['time'])['element_in_cost'] if ins else e['now_cost']-e['cost_change_start'];sl=(e['now_cost'] if e['now_cost']<=buy else buy+(e['now_cost']-buy)//2)/10;r=R[e['id']];r['sell']=sl;S.append(r)
        print(f"\nYOUR SQUAD bank {bank} selling value {sum(r['sell'] for r in S):.1f}");[print("  "+f"sell £{r['sell']:.1f} "+line(r)) for r in sorted(S,key=lambda r:r['x'])]
        def best(sq):
            q=sorted(sq,key=lambda r:-r['x']);X=[next(r for r in q if r['p']==1)]
            for p,m in((2,3),(3,2),(4,1)):X+=[r for r in q if r['p']==p][:m]
            for r in q:
                if len(X)<11 and r['p']!=1 and not any(r is z for z in X):X.append(r)
            return X
        xv=lambda q:H*sum(r['x'] for r in best(q));xi0=xv(S)
        ids={r['i'] for r in S};cl=collections.Counter(r['club'] for r in S);W=[]
        for o in S:
            c=[r for r in pool if r['p']==o['p'] and r['i'] not in ids and r['price']<=o['sell']+bank+1e-6 and r['av']>=.75 and cl[r['club']]-(o['club']==r['club'])<3]
            for r in sorted(c,key=lambda r:-r['x'])[:3]:W.append((xv([z for z in S if z is not o]+[r])-xi0,H*(r['x']-o['x']),o['n'],r['n'],r['club'],round(r['price']-o['sell'],1)))
        print("\nBEST SINGLE TRANSFERS over 5 GWs: gain to your XI | player-to-player gap");[print(f"  XI {v:+.1f} | gap {d:+.1f}  {o} -> {n} {c} cost {k:+.1f}") for v,d,o,n,c,k in sorted(W,reverse=True)[:22]]
        z=[r for r in pool if r['av']>=.75]+[r for r in S if not r['pool']];n=len(z);x=np.array([r['x'] for r in z]);pr=np.array([r.get('sell',r['price']) for r in z]);bud=sum(r['sell'] for r in S)+bank
        def squad(maxch=None):
            A,lo,hi=[],[],[];O=np.zeros(n);I=np.ones(n)
            def add(a,s_,l,h):A.append(np.r_[a,s_]);lo.append(l);hi.append(h)
            add(pr,O,0,bud)
            for p,c,a,b_ in((1,2,1,1),(2,5,3,5),(3,5,2,5),(4,3,1,3)):k=np.array([float(r['p']==p) for r in z]);add(k,O,c,c);add(O,k,a,b_)
            for t in{r['club'] for r in z}:add(np.array([float(r['club']==t) for r in z]),O,0,3)
            add(O,I,11,11)
            for j in range(n):v=np.zeros(n);v[j]=1;add(-v,v,-1,0)
            if maxch is not None:add(np.array([float(r['i'] in ids) for r in z]),O,15-maxch,15)
            s_=milp(-np.r_[.12*x,.88*x],constraints=LinearConstraint(np.array(A),lo,hi),integrality=np.ones(2*n),bounds=Bounds(0,1),options=dict(time_limit=8,mip_rel_gap=.001)).x.round();return [z[j] for j in range(n) if s_[j]],[z[j] for j in range(n) if s_[n+j]]
        base=squad(0)[1];v0=sum(r['x'] for r in base)
        for m in(1,2,3,4,None):
            q,xi=squad(m);new=[r for r in q if r['i'] not in ids];out=[r for r in S if r['i'] not in {y['i'] for y in q}];print(f"\n{'WILDCARD' if m is None else str(m)+' MOVES'}: XI {sum(r['x'] for r in xi):.1f} pts/GW vs {v0:.1f} now ({H*(sum(r['x'] for r in xi)-v0):+.1f} over 5) cost {sum(r.get('sell',r['price']) for r in q):.1f}/{bud:.1f}\n   OUT {[r['n'] for r in out]}\n   IN  {[(r['n'],r['club'],r['price'],r['score']) for r in new]}")
            if m is None:print("   XI",[(r['n'],r['club'],r['score']) for r in sorted(xi,key=lambda r:r['p'])],"\n   BENCH",[(r['n'],r['club'],r['score']) for r in q if r not in xi])
