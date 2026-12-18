#!/usr/bin/env python3
"""Build world_scorers.json — a cross-league top-scorers board (LEAGUE GOALS ONLY).

ESPN serves top-25 scorers per competition, but as $ref links, so every row
needs the athlete + team dereferenced. That's thousands of fetches across all
leagues — far too heavy for the browser. This script does it server-side
(parallelised, deduped) and writes a single flat JSON the page loads instantly.

Run:  python3 tools/build_world_scorers.py          (write JSON only)
      python3 tools/build_world_scorers.py --push    (also commit+push the JSON)
Output: ../world_scorers.json   (one row per scorer, globally ranked by season league goals)
Scheduled daily (launchd com.fpl.world-scorers) to keep "new goals" fresh.
"""
import json, os, re, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "world_scorers.json"))
CORE = "https://sports.core.api.espn.com/v2/sports/soccer"
FLAG = "https://a.espncdn.com/i/teamlogos/countries/500/{}.png"

# ~25 major men's leagues: (slug, display name, country, country flag code)
LEAGUES = [
    ("eng.1", "Premier League",   "England",      "eng"),
    ("esp.1", "LaLiga",           "Spain",        "esp"),
    ("ita.1", "Serie A",          "Italy",        "ita"),
    ("ger.1", "Bundesliga",       "Germany",      "ger"),
    ("fra.1", "Ligue 1",          "France",       "fra"),
    ("por.1", "Liga Portugal",    "Portugal",     "por"),
    ("ned.1", "Eredivisie",       "Netherlands",  "ned"),
    ("eng.2", "Championship",     "England",      "eng"),
    ("sco.1", "Premiership",      "Scotland",     "sco"),
    ("bel.1", "Pro League",       "Belgium",      "bel"),
    ("tur.1", "Super Lig",        "Turkiye",      "tur"),
    ("gre.1", "Super League",     "Greece",       "gre"),
    ("aut.1", "Bundesliga",       "Austria",      "aut"),
    ("sui.1", "Super League",     "Switzerland",  "sui"),
    ("den.1", "Superliga",        "Denmark",      "den"),
    ("nor.1", "Eliteserien",      "Norway",       "nor"),
    ("swe.1", "Allsvenskan",      "Sweden",       "swe"),
    ("rus.1", "Premier League",   "Russia",       "rus"),
    ("usa.1", "MLS",              "USA",          "usa"),
    ("mex.1", "Liga MX",          "Mexico",       "mex"),
    ("bra.1", "Brasileirao",      "Brazil",       "bra"),
    ("arg.1", "Liga Profesional", "Argentina",    "arg"),
    ("ksa.1", "Saudi Pro League", "Saudi Arabia", "ksa"),
    ("jpn.1", "J1 League",        "Japan",        "jpn"),
    ("aus.1", "A-League",         "Australia",    "aus"),
]
SEASONS = [2026, 2025]   # try current, fall back one year (calendar-year leagues)

def getj(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(r, timeout=25) as f:
                return json.load(f)
        except Exception:
            if i == tries - 1:
                return None
            time.sleep(0.4)
    return None

def leaders(slug):
    """Return (season, [(goals, athleteRef, teamRef), ...]) for a league's goal leaders."""
    for yr in SEASONS:
        d = getj(f"{CORE}/leagues/{slug}/seasons/{yr}/types/1/leaders")
        if not d:
            continue
        for c in d.get("categories", []):
            if c.get("name") == "goals":
                rows = []
                for e in c.get("leaders", []):
                    g = e.get("value")
                    a = (e.get("athlete") or {}).get("$ref")
                    t = (e.get("team") or {}).get("$ref")
                    if g and a:
                        rows.append((g, a, t))
                if rows:
                    return yr, rows
    return None, []

def idof(ref):
    m = re.search(r"/(?:athletes|teams)/(\d+)", ref or "")
    return m.group(1) if m else ref

# 1) pull leaders for every league
print("Fetching league leaders...")
per_league = {}
for slug, name, country, fc in LEAGUES:
    yr, rows = leaders(slug)
    per_league[slug] = rows
    print(f"  {slug:7} {name:16} -> {len(rows):>2} scorers (season {yr})")

# 2) collect unique athlete + team refs, fetch in parallel (deduped)
ath_refs, team_refs = set(), set()
for rows in per_league.values():
    for _, a, t in rows:
        if a: ath_refs.add(a)
        if t: team_refs.add(t)
print(f"\nEnriching {len(ath_refs)} athletes + {len(team_refs)} teams (parallel)...")

def fetch(ref): return ref, getj(ref)
athletes, teams = {}, {}
with ThreadPoolExecutor(max_workers=10) as ex:
    for ref, d in ex.map(fetch, ath_refs):
        athletes[ref] = d or {}
    for ref, d in ex.map(fetch, team_refs):
        teams[ref] = d or {}

# 3) build rows
rows = []
for slug, name, country, fc in LEAGUES:
    for goals, aref, tref in per_league.get(slug, []):
        a = athletes.get(aref, {})
        t = teams.get(tref, {})
        if not a:
            continue
        rows.append({
            "shirt":       a.get("jersey") or "",
            "player":      a.get("displayName") or a.get("fullName") or "?",
            "playerId":    idof(aref),
            "club":        t.get("displayName") or t.get("shortDisplayName") or "",
            "league":      name,
            "leagueSlug":  slug,
            "country":     country,
            "countryFlag": FLAG.format(fc),
            "nationality": a.get("citizenship") or "",
            "natFlag":     (a.get("flag") or {}).get("href") or "",
            "pos":         (a.get("position") or {}).get("abbreviation") or "",
            "goals":       int(goals),
        })

# 4) global rank by season league goals (desc), then name
rows.sort(key=lambda r: (-r["goals"], r["player"]))
for i, r in enumerate(rows, 1):
    r["rank"] = i

out = {
    "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "metric": "league goals only",
    "count": len(rows),
    "leagues": [{"slug": s, "name": n, "country": c, "flag": FLAG.format(fc)} for s, n, c, fc in LEAGUES],
    "rows": rows,
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print(f"\nWrote {OUT}: {len(rows)} scorers across {len(LEAGUES)} leagues.")
top = rows[0] if rows else None
if top:
    print(f"Top: {top['player']} ({top['club']}, {top['league']}) {top['goals']}G")

# --- optional auto commit+push (the daily launchd agent passes --push) ---
# Mirrors tools/poll_transfers.py: commits ONLY world_scorers.json, never crashes on git error.
if "--push" in sys.argv:
    import subprocess
    root = os.path.dirname(HERE)   # repo root (parent of tools/)
    try:
        subprocess.run(["git", "add", "world_scorers.json"], cwd=root, check=False)
        if subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=root).returncode == 0:
            print("git: no scorer change to commit")
        else:
            stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
            subprocess.run(["git", "commit", "-m", f"auto: world scorers {stamp}"], cwd=root, check=False)
            push = subprocess.run(["git", "push"], cwd=root, capture_output=True, text=True)
            print("git: pushed" if push.returncode == 0
                  else f"git: PUSH FAILED (commit is local) — {push.stderr.strip()[:200]}")
    except Exception as e:
        print(f"git: error — {e}", file=sys.stderr)
