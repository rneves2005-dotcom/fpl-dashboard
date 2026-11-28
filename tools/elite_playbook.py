#!/usr/bin/env python3
"""Elite Playbook generator — distils the season-long lessons of the 27 (17 HoF + 10 strong-10)
into tools/elite_playbook.json, which the "Elite Playbook" panel on mag27.html renders.

Computes, every run:
  - DISCIPLINE scoreboard (hits / zero-hit rate / bench waste, HoF vs S10) — why the top win
  - CAPTAINCY consensus this GW
  - HoF-vs-S10 DIVERGENCE (proven-edge names vs rival-crowded names)
  - This-GW transfer CLUSTERS (consensus buys/sells = front-run signal)
  - CHIP status (who is holding fire)
  - ARCHETYPE cards (top managers, style tagged from their actual squad shape + history)
  - the INVARIANT RULEBOOK (the habits every top manager shares)

Reuses tools/mag27_data.json for the current squads/captaincy/ownership (kept fresh by the
Mag 27 task); fetches each manager's history + transfers for the season-level stats.
Run:  python3 tools/elite_playbook.py   ->  writes tools/elite_playbook.json
"""
import json, urllib.request, collections, concurrent.futures as cf, datetime, os

UA = {"User-Agent": "Mozilla/5.0"}
FPL = "https://fantasy.premierleague.com/api"
HERE = os.path.dirname(os.path.abspath(__file__))


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40))


def main():
    bs = get(f"{FPL}/bootstrap-static/")
    nm = {e["id"]: e["web_name"] for e in bs["elements"]}
    tmof = {e["id"]: e["team"] for e in bs["elements"]}
    sh = {t["id"]: t["short_name"] for t in bs["teams"]}
    cache = json.load(open(os.path.join(HERE, "mag27_data.json")))
    GW = cache["gw"]
    M = [m for m in cache["managers"] if m.get("group") in ("HoF", "S10")]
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
        hp, sp = ownH[k] / nH, ownS[k] / nS
        div.append((hp - sp, k, ownH[k], ownS[k]))
    edge = [{"name": k[0], "team": k[1], "hof": h, "s10": s, "nH": nH, "nS": nS}
            for d, k, h, s in sorted(div, reverse=True)[:6] if d > 0.12]
    crowded = [{"name": k[0], "team": k[1], "hof": h, "s10": s, "nH": nH, "nS": nS}
               for d, k, h, s in sorted(div)[:6] if d < -0.12]
    template = [{"name": k[0], "team": k[1], "n": own[k]}
                for k in sorted(own, key=lambda k: -own[k])[:12]]

    # ---- fetch history + transfers for the 27 ----
    def pull(m):
        try:
            return m, get(f"{FPL}/entry/{m['id']}/history/"), get(f"{FPL}/entry/{m['id']}/transfers/")
        except Exception:
            return m, None, None
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        season = [r for r in ex.map(pull, M) if r[1]]

    CHIP = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost",
            "3xc": "Triple Cap", "manager": "Asst Mgr"}

    def agg(cur):
        return dict(hits=sum(r["event_transfers_cost"] for r in cur),
                    bench=sum(r["points_on_bench"] for r in cur),
                    tf=sum(r["event_transfers"] for r in cur),
                    roll=sum(1 for r in cur if r["event_transfers"] == 0))

    stats = {m["id"]: agg(h["current"]) for m, h, t in season}
    chips_by = {m["id"]: {c["name"]: c["event"] for c in h.get("chips", [])} for m, h, t in season}

    def disc(group):
        sub = [m for m in group if m["id"] in stats]
        hits = [stats[m["id"]]["hits"] for m in sub]
        bench = [stats[m["id"]]["bench"] for m in sub]
        return dict(n=len(sub), avg_hits=round(sum(hits) / len(sub), 1),
                    zero_hit=sum(1 for v in hits if v == 0), avg_bench=round(sum(bench) / len(sub)))
    discipline = {"HoF": disc(HOF), "S10": disc(S10), "all": disc(M)}

    # ---- chip timing (first-half usage) + holding-fire count ----
    chipgw = collections.defaultdict(lambda: collections.Counter())
    used_any_recent = 0
    for m, h, t in season:
        for c in h.get("chips", []):
            chipgw[c["name"]][c["event"]] += 1
        if any(c["event"] >= GW - 2 for c in h.get("chips", [])):
            used_any_recent += 1
    chip_timing = []
    for ch in ("wildcard", "freehit", "bboost", "3xc"):
        if chipgw[ch]:
            gws = sorted(chipgw[ch].items())
            chip_timing.append({"chip": CHIP[ch], "total": sum(chipgw[ch].values()),
                                "peak": f"GW{gws[0][0]}" if gws else "",
                                "spread": ", ".join(f"GW{g}:{c}" for g, c in gws)})

    # ---- this-GW transfer clusters (consensus buys/sells) ----
    buy, sell = collections.Counter(), collections.Counter()
    for m, h, t in season:
        for tr in t:
            if tr["event"] == GW:
                buy[tr["element_in"]] += 1
                sell[tr["element_out"]] += 1

    def lbl(pid):
        return {"name": nm.get(pid, "?"), "team": sh.get(tmof.get(pid), "?")}
    clusters = {
        "buys": [{**lbl(p), "n": c} for p, c in buy.most_common(6) if c >= 2],
        "sells": [{**lbl(p), "n": c} for p, c in sell.most_common(6) if c >= 2],
    }

    # ---- archetype cards (top managers, style tagged) ----
    def card(m):
        h = next((hh for mm, hh, tt in season if mm["id"] == m["id"]), None)
        if not h:
            return None
        cur = h["current"]
        sq = m["squad"]
        tmpl = sum(1 for p in sq if own[(p["name"], p["team"], p["pos"])] >= max(14, nM // 2))
        diffs = [p["name"] for p in sq if own[(p["name"], p["team"], p["pos"])] <= 6 and not p["bench"]]
        ch = chips_by.get(m["id"], {})
        wc = ch.get("wildcard")
        style = "Template-safe" if tmpl >= 9 else "Differential"
        form = collections.Counter(p["pos"] for p in sq if not p["bench"])
        capn = next((p["name"] for p in sq if p.get("cap")), "—")
        return {"name": m["name"], "group": m["group"], "or": cur[-1]["overall_rank"],
                "pts": cur[-1]["total_points"], "hits": stats[m["id"]]["hits"],
                "rolls": stats[m["id"]]["roll"], "wc": f"GW{wc}" if wc else "—",
                "template": tmpl, "diffs": diffs[:3], "style": style, "captain": capn,
                "formation": f"{form.get('DEF',0)}-{form.get('MID',0)}-{form.get('FWD',0)}"}
    ranked = sorted([m for m in M if m["id"] in stats],
                    key=lambda m: next(hh for mm, hh, tt in season if mm["id"] == m["id"])["current"][-1]["overall_rank"])
    archetypes = [c for c in (card(m) for m in ranked[:3]) if c]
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

    out = {
        "generated": datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "gw": GW, "n": nM, "nH": nH, "nS": nS,
        "discipline": discipline, "captaincy": captaincy,
        "divergence": {"edge": edge, "crowded": crowded}, "template": template,
        "clusters": clusters, "chip_timing": chip_timing, "holding_fire": nM - used_any_recent,
        "archetypes": archetypes, "rulebook": rulebook,
    }
    path = os.path.join(HERE, "elite_playbook.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote {path}  (GW{GW} · {nM} managers · {len(archetypes)} archetype cards)")
    print(f"  discipline HoF {discipline['HoF']['avg_hits']} vs S10 {discipline['S10']['avg_hits']} hits · {discipline['all']['zero_hit']}/{nM} zero-hit")
    print(f"  clusters buys={[b['name'] for b in clusters['buys']]} sells={[s['name'] for s in clusters['sells']]}")
    print(f"  archetypes: {[(a['name'], a['style'], 'OR'+format(a['or'],',')) for a in archetypes]}")


if __name__ == "__main__":
    main()
