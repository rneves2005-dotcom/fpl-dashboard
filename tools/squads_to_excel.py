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
from openpyxl import Workbook

DB  = os.environ.get("SQUADS_DB",
        os.path.expanduser("~/Library/CloudStorage/OneDrive-Personal/Claude/DB/squads.db"))
OUT = os.environ.get("SQUADS_XLSX",
        os.path.expanduser("~/Library/CloudStorage/OneDrive-Personal/Claude/DB/Squads_Data.xlsx"))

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

def main():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    wb = Workbook(write_only=True)
    counts = {}
    for sheet,(headers,sql) in SHEETS.items():
        ws = wb.create_sheet(sheet)
        ws.append(headers)
        n = 0
        for r in c.execute(sql):
            ws.append([r[k] for k in r.keys()])
            n += 1
        counts[sheet] = n
    c.close()
    tmp = OUT + ".tmp"
    wb.save(tmp)
    os.replace(tmp, OUT)               # atomic: never leaves a half-written file
    print("wrote", OUT)
    for s,n in counts.items(): print(f"  {s}: {n} rows")

if __name__ == "__main__":
    main()
