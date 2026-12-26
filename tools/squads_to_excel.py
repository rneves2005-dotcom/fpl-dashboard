#!/usr/bin/env python3
"""
squads.db  ->  Squads_Data.xlsx   (the external data file your Excel pivots read)

This NEVER touches Squads_2026_v2.xlsm — so your pivots, slicers, shirt filters
and macros can't break. It only (re)writes the dumb data file that a Power Query
in the workbook loads from. Column layout matches the Players5 table on Sheet1
exactly, so the Power Query maps 1:1.

Run:  python3 tools/squads_to_excel.py
Then in Excel:  Data > Refresh All
"""
import os, sqlite3
import xlsxwriter

DB  = os.environ.get("SQUADS_DB",
        os.path.expanduser("~/Library/CloudStorage/OneDrive-Personal/Claude/DB/squads.db"))
# Export files go to a LOCAL (non-OneDrive) folder ON PURPOSE. Excel is sandboxed,
# and reading Power Query sources from ~/Library/CloudStorage (OneDrive FileProvider)
# makes a refresh take MINUTES, while the identical files on a local path load in
# seconds (proven 2026-12-22). squads.db stays in OneDrive — it's the source of
# truth and is only read at Sync time, never during an Excel refresh.
OUT = os.environ.get("SQUADS_XLSX",
        os.path.expanduser("~/SquadsData/Squads_Data.xlsx"))

# sheet name -> (headers, SQL).  Headers match the workbook's internal tables.
SHEETS = {
    "Players":   (["ID","Shirt","Player","Age","Clubs","Country","Division",
                   "Goals","Games","International","Shirt Int","Previous Club"],
                  """SELECT id,shirt,player,age,club,country,division,
                            goals,games,international,shirt_int,previous_club
                       FROM players ORDER BY club, CAST(shirt AS INTEGER), player"""),
    "Clubs":     (["ID","Clubs"],     "SELECT id,name FROM clubs     ORDER BY name"),
    "Countries": (["ID","Countries"], "SELECT id,name FROM countries ORDER BY name"),
    "Division":  (["ID","Division"],  "SELECT id,name FROM divisions ORDER BY name"),
}

def _as_int(v):
    """Stored as TEXT in the DB; write real numbers so Excel/pivots sort numerically.
    Blanks stay blank; anything non-numeric is left untouched."""
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    try:
        return int(s)
    except ValueError:
        return v

def _clean(v):
    """Flatten dirty text: strip embedded newlines, carriage returns and the literal
    '_x000D_' Excel/Access CR artifact, then collapse whitespace to single spaces.
    Embedded newlines inside quoted CSV fields make Mac Power Query's CSV parser
    pathologically slow (multi-minute refresh on a 17k-row file), so every exported
    field must be a single line. Non-strings pass through untouched."""
    if not isinstance(v, str):
        return v
    v = v.replace("_x000D_", " ").replace("\r", " ").replace("\n", " ")
    return " ".join(v.split())

# Players columns (0-based) that must be numeric in the output: Shirt, Age, Shirt Int
PLAYERS_INT_COLS = (1, 3, 10)

def run():
    """Write squads.db -> Squads_Data.xlsx. Reads SQUADS_DB/SQUADS_XLSX from the
    environment each call (so it works in-process from the editor and as a script).
    Returns {'out': path, 'counts': {sheet: nrows}}."""
    db  = os.environ.get("SQUADS_DB", DB)
    out = os.environ.get("SQUADS_XLSX", OUT)
    os.makedirs(os.path.dirname(out), exist_ok=True)   # local export folder
    c = sqlite3.connect(db); c.row_factory = sqlite3.Row
    # Write the lookup sheets with xlsxwriter, NOT openpyxl. xlsxwriter emits a REAL
    # Excel structure — a shared-strings table and a proper <dimension> used-range —
    # which Mac Power Query's Excel.Workbook reader parses in ~2s. openpyxl's
    # write_only output omits <dimension> and uses inline strings, which made PQ
    # CRAWL for minutes on this SAME tiny data (the dashboard's always-stuck "Clubs"
    # query). Players stays CSV only (below) — the big table never goes in the xlsx.
    tmp = out + ".tmp"
    wb = xlsxwriter.Workbook(tmp, {"constant_memory": False, "strings_to_numbers": False})
    counts = {}
    for sheet,(headers,sql) in SHEETS.items():
        if sheet == "Players":
            continue
        ws = wb.add_worksheet(sheet)
        ws.write_row(0, 0, headers)
        rownum = 1
        for r in c.execute(sql):
            ws.write_row(rownum, 0, [_clean(r[k]) for k in r.keys()])
            rownum += 1
        counts[sheet] = rownum - 1
    wb.close()
    os.replace(tmp, out)               # atomic: never leaves a half-written file

    # Also emit a CSV for the big Players table. Mac Power Query parses CSV far
    # faster than the ~7MB inline-string .xlsx Players sheet, so the dashboard
    # repoints ONLY its Players query to this file; the small tables stay on the xlsx.
    import csv as _csv
    csv_out = os.environ.get("SQUADS_PLAYERS_CSV", os.path.join(os.path.dirname(out), "Squads_Players.csv"))
    ph, psql = SHEETS["Players"]
    tmpcsv = csv_out + ".tmp"
    pn = 0
    with open(tmpcsv, "w", newline="", encoding="utf-8") as f:  # no BOM; M uses Encoding=65001
        w = _csv.writer(f)
        w.writerow(ph)
        for r in c.execute(psql):
            vals = [_clean(r[k]) for k in r.keys()]
            for i in PLAYERS_INT_COLS:
                vals[i] = _as_int(vals[i])
            w.writerow(["" if v is None else v for v in vals])
            pn += 1
    os.replace(tmpcsv, csv_out)
    counts["Players"] = pn
    c.close()
    return {"out": out, "counts": counts, "csv": csv_out}

def main():
    res = run()
    print("wrote", res["out"])
    for s,n in res["counts"].items(): print(f"  {s}: {n} rows")

if __name__ == "__main__":
    main()
