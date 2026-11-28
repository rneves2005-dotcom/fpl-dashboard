#!/usr/bin/env python3
"""Elite Playbook generator — distils the season-long lessons of the 27 (17 HoF + 10 strong-10)
into tools/elite_playbook.json, which the "Elite Playbook" panel on mag27.html renders.

SELF-CONTAINED: pulls the manager set from hof_manager_ids.json and fetches each one's current
squad (picks), season history and full transfer log directly from the FPL API — no cache needed,
so it can run unattended every deadline (local cron or the cloud routine) and commit the JSON.

Computes every run:
  - DISCIPLINE scoreboard (hits / zero-hit rate / bench waste, HoF vs S10) — why the top win
  - CAPTAINCY consensus this GW
  - HoF-vs-S10 DIVERGENCE (proven-edge names vs rival-crowded names)
  - This-GW transfer CLUSTERS (consensus buys/sells = front-run signal)
  - CHIP holding status
  - ARCHETYPE cards (top managers, style tagged from real squad shape + history)
  - the INVARIANT RULEBOOK (habits every top manager shares)

Run:  python3 tools/elite_playbook.py   ->  writes tools/elite_playbook.json
"""
import json, urllib.request, collections, concurrent.futures as cf, datetime, os

UA = {"User-Agent": "Mozilla/5.0"}
FPL = "https://fantasy.premierleague.com/api"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40))


def main():
    bs = get(f"{FPL}/bootstrap-static/")
    el = {e["id"]: e for e in bs["elements"]}
    sh = {t["id"]: t["short_name"] for t in bs["teams"]}
    nm = {e["id"]: e["web_name"] for e in bs["elements"]}
    tmof = {e["id"]: e["team"] for e in bs["elements"]}
    price = {(e["web_name"], sh[e["team"]]): e["now_cost"] / 10 for e in bs["elements"]}
    events = bs["events"]
    GW = next((e["id"] for e in events if e.get("is_current")),
              max((e["id"] for e in events if e.get("finished")), default=1))

    ids_file = json.load(open(os.path.join(ROOT, "hof_manager_ids.json")))
    roster = [(mid, "HoF", name) for name, mid in ids_file["verified"].items()]
    roster += [(mid, "S10", name) for name, mid in ids_file["strong10_last_year"].items() if name != "_note"]

    def pull(rec):
        mid, grp, name = rec
        try:
            hist = get(f"{FPL}/entry/{mid}/history/")
            trans = get(f"{FPL}/entry/{mid}/transfers/")
            try:
                pk = get(f"{FPL}/entry/{mid}/event/{GW}/picks/")
            except Exception:
                pk = get(f"{FPL}/entry/{mid}/event/{GW - 1}/picks/")
            squad = []
            for p in pk["picks"]:
                e = el.get(p["element"])
                if not e:
                    continue
                squad.append({"name": e["web_name"], "team": sh[e["team"]], "pos": POS[e["element_type"]],
                              "bench": p["position"] > 11, "cap": p["is_captain"]})
            return {"id": mid, "name": name, "group": grp, "squad": squad,
                    "hist": hist, "trans": trans}
        except Exception as ex:
            return {"id": mid, "name": name, "group": grp, "err": str(ex)}

    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        M = [m for m in ex.map(pull, roster) if "err" not in m]
    HOF = [m for m in M if m["group"] == "HoF"]
    S10 = [m for m in M if m["group"] == "S10"]
    nH, nS, nM = len(HOF), len(S10), len(M)

    # ---- ownership + captaincy + divergence (from current squads) ----
    ownH, ownS, own = collections.Counter(), collections.Counter(), collections.Counter()
    cap = collections.Counter()
    for m in M:
        for p in m["squad"]:
            k = (p["name"], p["team"], p["pos"])
            own[k] += 1
            (ownH if m["group"] == "HoF" else ownS)[k] += 1
            if p.get("cap"):
                cap[(p["name"], p["team"])] += 1
    captaincy = [{"name": n, "team": t, "n": c} for (n, t), c in cap.most_common(6)]
    div = []
    for k in set(ownH) | set(ownS):
        div.append(((ownH[k] / nH if nH else 0) - (ownS[k] / nS if nS else 0), k, ownH[k], ownS[k]))
    edge = [{"name": k[0], "team": k[1], "hof": h, "s10": s, "nH": nH, "nS": nS}
            for d, k, h, s in sorted(div, reverse=True)[:6] if d > 0.12]
    crowded = [{"name": k[0], "team": k[1], "hof": h, "s10": s, "nH": nH, "nS": nS}
               for d, k, h, s in sorted(div)[:6] if d < -0.12]
    template = [{"name": k[0], "team": k[1], "n": own[k]} for k in sorted(own, key=lambda k: -own[k])[:12]]

    # ---- positional template (structure, spend, sweet-spot archetype, league-edge) ----
    SWEET = {"GK": "Budget glue (Kinsky) or pay up for a premium #1",
             "DEF": "Attacking full-back + a cheap DefCon monster",
             "MID": "Mid-price do-it-all (goals + pens + DefCon)",
             "FWD": "Haaland anchor + two mid-price strikers"}
    SHAPE = {"GK": "1 + rotation bench", "DEF": "{} at the back",
             "MID": "{} across the middle", "FWD": "{} up top"}
    positional = []
    for pos in ("GK", "DEF", "MID", "FWD"):
        st, sH, sS = collections.Counter(), collections.Counter(), collections.Counter()
        formc, spend = collections.Counter(), []
        for m in M:
            line = [p for p in m["squad"] if p["pos"] == pos]
            starters = [p for p in line if not p["bench"]]
            formc[len(starters)] += 1
            spend.append(sum(price.get((p["name"], p["team"]), 0) for p in starters))
            for p in starters:   # edge = a name worth STARTING, so count starters only
                k = (p["name"], p["team"])
                st[k] += 1
                (sH if m["group"] == "HoF" else sS)[k] += 1
        modal = formc.most_common(1)[0][0] if formc else 0
        top = [{"name": k[0], "team": k[1], "n": c} for k, c in st.most_common(3)]
        edge = None
        for d, k in sorted(((sH[k] / nH if nH else 0) - (sS[k] / nS if nS else 0), k) for k in st)[::-1]:
            if d > 0.12 and st[k] >= 3:
                edge = {"name": k[0], "team": k[1], "hof": sH[k], "s10": sS[k]}
                break
        positional.append({"line": pos, "shape": SHAPE[pos].format(modal), "sweet": SWEET[pos],
                           "spend": round(sum(spend) / len(spend), 1) if spend else 0,
                           "top": top, "edge": edge, "nH": nH, "nS": nS})

    CHIP = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost", "3xc": "Triple Cap"}

    def agg(cur):
        return dict(hits=sum(r["event_transfers_cost"] for r in cur),
                    bench=sum(r["points_on_bench"] for r in cur),
                    tf=sum(r["event_transfers"] for r in cur),
                    roll=sum(1 for r in cur if r["event_transfers"] == 0))
    stats = {m["id"]: agg(m["hist"]["current"]) for m in M}
    chips_by = {m["id"]: {c["name"]: c["event"] for c in m["hist"].get("chips", [])} for m in M}

    def disc(group):
        hits = [stats[m["id"]]["hits"] for m in group]
        bench = [stats[m["id"]]["bench"] for m in group]
        n = len(group) or 1
        return dict(n=len(group), avg_hits=round(sum(hits) / n, 1),
                    zero_hit=sum(1 for v in hits if v == 0), avg_bench=round(sum(bench) / n))
    discipline = {"HoF": disc(HOF), "S10": disc(S10), "all": disc(M)}

    holding_fire = sum(1 for m in M if not any(c["event"] >= GW - 2 for c in m["hist"].get("chips", [])))

    # ---- this-GW transfer clusters ----
    buy, sell = collections.Counter(), collections.Counter()
    for m in M:
        for tr in m["trans"]:
            if tr["event"] == GW:
                buy[tr["element_in"]] += 1
                sell[tr["element_out"]] += 1

    def lbl(pid):
        return {"name": nm.get(pid, "?"), "team": sh.get(tmof.get(pid), "?")}
    clusters = {"buys": [{**lbl(p), "n": c} for p, c in buy.most_common(6) if c >= 2],
                "sells": [{**lbl(p), "n": c} for p, c in sell.most_common(6) if c >= 2]}

    # ---- archetype cards ----
    def card(m):
        cur = m["hist"]["current"]
        sq = m["squad"]
        thresh = max(14, nM // 2)
        tmpl = sum(1 for p in sq if own[(p["name"], p["team"], p["pos"])] >= thresh)
        diffs = [p["name"] for p in sq if own[(p["name"], p["team"], p["pos"])] <= 6 and not p["bench"]]
        wc = chips_by.get(m["id"], {}).get("wildcard")
        form = collections.Counter(p["pos"] for p in sq if not p["bench"])
        capn = next((p["name"] for p in sq if p.get("cap")), "—")
        return {"name": m["name"], "group": m["group"], "or": cur[-1]["overall_rank"],
                "pts": cur[-1]["total_points"], "hits": stats[m["id"]]["hits"], "rolls": stats[m["id"]]["roll"],
                "wc": f"GW{wc}" if wc else "—", "template": tmpl, "diffs": diffs[:3],
                "style": "Template-safe" if tmpl >= 9 else "Differential", "captain": capn,
                "formation": f"{form.get('DEF',0)}-{form.get('MID',0)}-{form.get('FWD',0)}"}
    ranked = sorted(M, key=lambda m: m["hist"]["current"][-1]["overall_rank"])
    archetypes = [card(m) for m in ranked[:3]]
    top_s10 = next((card(m) for m in ranked if m["group"] == "S10"), None)
    if top_s10 and top_s10["name"] not in [a["name"] for a in archetypes]:
        archetypes.append(top_s10)

    rulebook = [
        {"rule": "Never take a hit", "detail": f"HoF avg {discipline['HoF']['avg_hits']} hit-pts vs your league's {discipline['S10']['avg_hits']}. {discipline['all']['zero_hit']}/{nM} took ZERO all season. Bank transfers, strike with two."},
        {"rule": "Exit dying teams early — on process, not after the collapse", "detail": "All three top managers purged Man Utd at GW4, eight weeks before 19th. Judge the team, not the name."},
        {"rule": "Front-run the template one cluster early", "detail": "The winners bought Jackson (GW9), De Cuyper (GW4-6), Tavernier (GW7), Wirtz (GW12) before the crowd completed the cluster."},
        {"rule": "Sell faders on form, not reputation", "detail": "João Pedro and Palmer dumped the week their underlying died — big names, no mercy."},
        {"rule": "Chips early & structural", "detail": "Bench Boost GW1, Triple Captain GW3, Wildcard GW4 (or held to GW9 for the mid-season reset). Then pure management."},
        {"rule": "Captain Haaland by default — hold through blanks", "detail": "The top-5 rode Haaland through three straight 2-pt blanks. Pivot only when 4-5 elites move together on a bad fixture. Don't win rank on the armband."},
        {"rule": "Don't churn", "detail": "The clearest 'what not to do' in the data: flip-flopping (sell-buy-sell the same player) cost points every time. Be decisive, then sit still."},
        {"rule": "Template spine + 2-3 believed differentials", "detail": "~10/15 consensus names, then a couple of concentrated punts you actually trust. Not a cowboy, not pure template."},
    ]

    out = {"generated": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
           "gw": GW, "n": nM, "nH": nH, "nS": nS,
           "discipline": discipline, "captaincy": captaincy,
           "divergence": {"edge": edge, "crowded": crowded}, "template": template,
           "clusters": clusters, "holding_fire": holding_fire,
           "positional": positional, "archetypes": archetypes, "rulebook": rulebook}
    path = os.path.join(HERE, "elite_playbook.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote {path}  (GW{GW} · {nM} managers [{nH} HoF + {nS} S10] · {len(archetypes)} cards)")
    print(f"  discipline HoF {discipline['HoF']['avg_hits']} vs S10 {discipline['S10']['avg_hits']} hits · {discipline['all']['zero_hit']}/{nM} zero-hit · holding {holding_fire}")
    print(f"  clusters buys={[b['name'] for b in clusters['buys']]} sells={[s['name'] for s in clusters['sells']]}")
    print(f"  archetypes: {[(a['name'], a['style'], 'OR'+format(a['or'],',')) for a in archetypes]}")


if __name__ == "__main__":
    main()
