#!/usr/bin/env python3
"""
Squads DB Editor — a zero-install, Access-style editor for squads.db.
Pure stdlib (http.server + sqlite3). Edit players/goals in the browser,
pick Club/Country/Division from dropdowns (no typos), Add/Delete rows,
sort by Goals or Club/Shirt, and Export the ranked data to the dashboard.
/squads is the local Squads page: same page as the online one, but read straight
from the database and refreshed after every save. Publishing online stays manual.

Run:   python3 tools/squads_editor.py
Then open http://127.0.0.1:8799  in your browser.
"""
import json, sqlite3, http.server, socketserver, urllib.parse, os, re, webbrowser, threading, datetime

DB  = os.environ.get("SQUADS_DB", os.path.expanduser("~/Library/CloudStorage/OneDrive-Personal/Claude/DB/squads.db"))
REPO= os.environ.get("SQUADS_REPO", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXPORT = os.path.join(REPO, "historical_scorers.json")
SQUADS_JSON = os.path.join(REPO, "squads.json")   # per-club roster+goals feed for squadgoals.html
SQUADS_PAGE = os.path.join(REPO, "squadgoals.html")  # served locally at /squads
BACKUPS = os.environ.get("SQUADS_BACKUPS", os.path.expanduser("~/Squads_Backups"))  # outside OneDrive on purpose
PORT= int(os.environ.get("SQUADS_PORT", "8799"))
_WRITE = threading.Lock()    # one database write at a time (the server is threaded)
_PUBLISH = threading.Lock()  # one publish at a time
_BACKUP = threading.Lock()

def _sq_clean(v):
    if not isinstance(v, str): return v
    return " ".join(v.replace("_x000D_"," ").replace("\r"," ").replace("\n"," ").split())

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

def log_error(msg):
    try: open("/tmp/squads_editor_error.log","a",encoding="utf-8").write(msg+"\n")
    except Exception: pass

def db_version():
    """Changes whenever the database file changes, so open pages know when to refresh."""
    st=os.stat(DB); return f"{st.st_mtime_ns}-{st.st_size}"

def squads_payload(generated=None):
    """Every club's full roster + career goals (feeds squadgoals.html, online and local)."""
    def _as_int(v):
        try: return int(float(v))
        except (TypeError, ValueError): return 0
    if generated is None:
        generated=datetime.datetime.fromtimestamp(os.stat(DB).st_mtime).isoformat(timespec="seconds")
    c=db(); sq=[]
    try:
        for r in c.execute("""SELECT player,club,country,division,goals,shirt,age
                               FROM players
                               WHERE TRIM(COALESCE(club,''))<>'' AND TRIM(COALESCE(player,''))<>''
                               ORDER BY club, goals DESC, player"""):
            sq.append({"player":_sq_clean(r["player"]),"club":_sq_clean(r["club"]),
                       "league":_sq_clean(r["division"]) or "","country":_sq_clean(r["country"]) or "",
                       "goals":_as_int(r["goals"]),"shirt":_sq_clean(r["shirt"]) or "","age":_sq_clean(r["age"]) or ""})
    finally: c.close()
    return json.dumps({"generated":generated,"count":len(sq),"players":sq},ensure_ascii=False,separators=(",",":"))

_BK_RE = re.compile(r"^squads-(\d{8})-\d{6}\.db$")
def list_backups():
    try: return sorted(f for f in os.listdir(BACKUPS) if _BK_RE.match(f))
    except OSError: return []

def backup_db():
    """Copy the database to BACKUPS if it changed since the last copy. Keeps the newest 30,
    plus the last copy of each of the 60 most recent days. Returns '' if fine, else the error."""
    with _BACKUP:
        tmp=None
        try:
            os.makedirs(BACKUPS,exist_ok=True)
            have=list_backups(); m=os.stat(DB).st_mtime_ns   # a copy carries the time of the data it holds
            if have and os.stat(os.path.join(BACKUPS,have[-1])).st_mtime_ns>=m: return ""
            name=datetime.datetime.now().strftime("squads-%Y%m%d-%H%M%S.db"); tmp=os.path.join(BACKUPS,name+".part")
            src=sqlite3.connect(DB); dst=sqlite3.connect(tmp)
            try:
                src.backup(dst)
                ok=dst.execute("PRAGMA quick_check").fetchone()[0]
            finally: dst.close(); src.close()
            if ok!="ok": raise RuntimeError("copy failed its check: "+str(ok)[:80])
            os.utime(tmp,ns=(m,m)); os.replace(tmp,os.path.join(BACKUPS,name))
            have=list_backups(); daily={}
            for f in have: daily[_BK_RE.match(f).group(1)]=f      # last copy of each day wins
            keep=set(have[-30:])|{daily[d] for d in sorted(daily)[-60:]}
            for f in have:
                if f not in keep: os.remove(os.path.join(BACKUPS,f))
            return ""
        except Exception as e:
            log_error("backup failed: "+repr(e))
            try:
                if tmp and os.path.exists(tmp): os.remove(tmp)
            except OSError: pass
            return str(e) or type(e).__name__

def backup_status():
    have=list_backups()
    if not have: return "no backup yet"
    d=datetime.datetime.strptime(have[-1],"squads-%Y%m%d-%H%M%S.db")
    return f"last backup {d:%m/%d %H:%M} · {len(have)} kept"

_SCHEMA_OK = False
def ensure_schema(c):
    """Self-healing: add the per-row 'updated_at' edit-stamp column if a
    (re-seeded) DB lacks it. Runs the PRAGMA once per process."""
    global _SCHEMA_OK
    if _SCHEMA_OK: return
    try:
        cols = [r[1] for r in c.execute("PRAGMA table_info(players)")]
        if "updated_at" not in cols:
            c.execute("ALTER TABLE players ADD COLUMN updated_at TEXT"); c.commit()
    except Exception:
        pass
    _SCHEMA_OK = True

PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<title>Squads DB Editor</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
  :root{--bg:#0e1117;--card:#161b22;--line:#273040;--ink:#e6edf3;--mut:#8b98a9;--acc:#f5c518;--grn:#2ea043;--red:#da3633}
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 'Barlow',-apple-system,system-ui,sans-serif}
  header{padding:14px 20px;border-bottom:1px solid var(--line);display:flex;align-items:baseline;gap:14px;flex-wrap:wrap}
  h1{font:700 20px 'Oswald',sans-serif;margin:0;letter-spacing:.5px}
  .sub{color:var(--mut);font-size:12px}
  .bar{position:sticky;top:0;z-index:5;background:var(--bg);padding:12px 20px;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  input,select{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:7px;padding:7px 9px;font:13px 'Barlow',sans-serif}
  input:focus,select:focus{outline:none;border-color:var(--acc)}
  button{cursor:pointer;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:7px;padding:7px 12px;font:600 13px 'Barlow',sans-serif}
  button:hover{border-color:var(--acc)}
  .b-add{border-color:var(--grn);color:#9be3ab}
  .b-saveall{border-color:var(--grn);background:var(--grn);color:#04210d;font-weight:700}
  .b-saveall:hover{background:#3fb950;border-color:#3fb950}
  .b-reset{border-color:#8b98a9;color:#c9d4e0}.b-reset:hover{border-color:#e6edf3}
  .b-exp{border-color:var(--acc);color:var(--acc)}
  .b-loc{border-color:#1f6feb;color:#79b8ff}
  .b-loc:hover{border-color:#79b8ff}
  .b-bulk{border-color:#a371f7;color:#d2b8ff}.b-bulk:hover{border-color:#d2b8ff}
  .wrap{padding:10px 20px 80px}
  table{width:100%;border-collapse:collapse}
  th{text-align:left;color:var(--mut);font:600 11px 'Barlow';text-transform:uppercase;letter-spacing:.5px;padding:8px 6px;border-bottom:1px solid var(--line);position:sticky;top:57px;background:var(--bg)}
  td{padding:4px 6px;border-bottom:1px solid #1c2330;vertical-align:middle}
  td input,td select{width:100%;padding:5px 6px}
  td.num input{width:70px;text-align:right}
  td.rk{color:var(--acc);font:700 13px 'Oswald';width:44px}
  td.ed{color:var(--mut);font-size:12px;white-space:nowrap;text-align:center}
  .b-save{padding:5px 9px;border-color:var(--grn);color:#9be3ab}
  .b-del{padding:5px 9px;border-color:var(--red);color:#f3a7a3}
  tr.dirty td{background:#1a1f14}
  #toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--grn);color:#021;padding:10px 18px;border-radius:8px;font-weight:700;opacity:0;transition:.3s;pointer-events:none}
  #toast.show{opacity:1}
  .count{color:var(--mut);font-size:12px;margin-left:auto}
</style></head><body>
<header><h1>⚽ Squads DB Editor</h1><span class="sub" id="dbpath"></span><span class="sub" id="bkp" title="Automatic copies, kept in the Squads_Backups folder in your home folder"></span></header>
<div class="bar">
  <input id="q" placeholder="🔎 Search player…" style="width:180px">
  <select id="fdiv"><option value="">All Leagues</option></select>
  <select id="fcty"><option value="">All Countries</option></select>
  <input id="fclub" list="clubfilter" placeholder="All Clubs" style="width:150px">
  <select id="sortby"><option value="goals">Sort ▸ Goals</option><option value="club">Sort ▸ Club / Shirt</option><option value="recent">Sort ▸ Recently edited</option><option value="blanks">Sort ▸ Blanks on top</option></select>
  <button class="b-add" onclick="addRow()">＋ Add Player</button>
  <button class="b-saveall" onclick="saveAll()">💾 Save All</button>
  <button class="b-reset" onclick="resetView()" title="Clear filters & show blank rows on top to add players">↺ Reset</button>
  <label class="sub" title="After a save that leaves nothing unsaved, auto-clear filters and show blanks on top — ready to search the next team/club" style="display:inline-flex;align-items:center;gap:5px;cursor:pointer"><input type="checkbox" id="resetonsave" checked style="width:16px;height:16px;padding:0;margin:0;accent-color:var(--acc)"> ↻ after Save</label>
  <button class="b-loc" onclick="openSquads()" title="Your Squads page on this Mac. It updates by itself after every save.">🏟 Local Squads</button>
  <button class="b-exp" onclick="exportJson()" title="Send the current data to the online page">⬆ Publish to Live</button>
  <span class="bulkbar" style="display:flex;gap:6px;align-items:center;border-left:1px solid var(--line);padding-left:10px">
    <span class="sub">Bulk set</span>
    <select id="bulkfield"><option value="division">League</option><option value="country">Country</option><option value="club">Club</option></select>
    <span class="sub">→</span>
    <input id="bulkval" list="bulkvallist" placeholder="value…" style="width:140px">
    <button class="b-bulk" onclick="bulkApply()">Apply to shown</button>
  </span>
  <span class="count" id="count"></span>
</div>
<div class="wrap">
<table><thead><tr>
  <th>#</th><th style="width:52px">Shirt</th><th style="min-width:160px">Player</th><th style="min-width:150px">Club</th>
  <th style="width:150px">Country</th><th style="width:170px">League</th>
  <th style="width:80px">Goals</th><th style="width:70px">Games</th><th style="width:60px">Age</th><th style="width:76px" title="Date this row was last edited">Edited</th><th style="width:120px"></th>
</tr></thead><tbody id="rows"></tbody></table>
</div>
<div id="toast"></div>
<datalist id="clublist"></datalist>
<datalist id="clubfilter"></datalist>
<datalist id="bulkvallist"></datalist>
<script>
let LK={clubs:[],countries:[],divisions:[]};
const $=s=>document.querySelector(s);
function toast(m,ok=true){const t=$('#toast');t.textContent=m;t.style.background=ok?'var(--grn)':'var(--red)';t.classList.add('show');setTimeout(()=>t.classList.remove('show'),1800)}
async function boot(){
  const r=await fetch('/api/lookups').then(x=>x.json());LK=r;$('#dbpath').textContent=r.dbpath;$('#bkp').textContent='🛟 '+(r.backup||'');
  $('#clublist').innerHTML=LK.clubs.map(c=>`<option value="${esc(c)}">`).join('');
  $('#fdiv').innerHTML+=LK.divisions.map(d=>`<option>${esc(d)}</option>`).join('');
  $('#fcty').innerHTML+=LK.countries.map(c=>`<option>${esc(c)}</option>`).join('');
  await refreshClubs();
  fillBulkList();
  load();
}
async function refreshClubs(){
  const p=new URLSearchParams({division:$('#fdiv').value,country:$('#fcty').value});
  const clubs=await fetch('/api/clubs?'+p).then(x=>x.json());
  $('#clubfilter').innerHTML=clubs.map(c=>`<option value="${esc(c)}">`).join('');
}
function esc(s){return (s==null?'':String(s)).replace(/"/g,'&quot;').replace(/</g,'&lt;')}
function fmtEdited(s){const m=String(s==null?'':s).match(/^(\d{4})-(\d{2})-(\d{2})/);return m?`${m[2]}/${m[3]}/${m[1].slice(2)}`:'';}
function opts(list,sel){return list.map(x=>`<option${x===sel?' selected':''}>${esc(x)}</option>`).join('')}
function registerClub(name){ // slot an auto-created club into the live Club dropdown (no reload needed)
  if(name && !LK.clubs.includes(name)){
    LK.clubs.push(name); LK.clubs.sort();
    $('#clublist').innerHTML=LK.clubs.map(c=>`<option value="${esc(c)}">`).join('');
  }
}
async function load(){
  const p=new URLSearchParams({q:$('#q').value,division:$('#fdiv').value,country:$('#fcty').value,club:$('#fclub').value,sort:$('#sortby').value,limit:400});
  const rows=await fetch('/api/players?'+p).then(x=>x.json());
  $('#count').textContent=rows.length+' shown (max 400 — filter to see more)';
  $('#rows').innerHTML=rows.map(rowHtml).join('');
  updateDirty();
}
function rowHtml(r){
  return `<tr data-id="${r.id}">
   <td class="rk">${r.rk||''}</td>
   <td class="num"><input value="${esc(r.shirt)}" data-f="shirt" style="width:44px"></td>
   <td><input value="${esc(r.player)}" data-f="player"></td>
   <td><input list="clublist" value="${esc(r.club)}" data-f="club"></td>
   <td><select data-f="country"><option value=""></option>${opts(LK.countries,r.country)}</select></td>
   <td><select data-f="division"><option value=""></option>${opts(LK.divisions,r.division)}</select></td>
   <td class="num"><input type="number" value="${r.goals??0}" data-f="goals"></td>
   <td class="num"><input type="number" value="${r.games??''}" data-f="games"></td>
   <td class="num"><input type="number" value="${r.age??''}" data-f="age"></td>
   <td class="ed" title="${esc(r.updated_at||'')}">${fmtEdited(r.updated_at)}</td>
   <td><button class="b-save" onclick="save(this)">Save</button> <button class="b-del" onclick="del(this)">✕</button></td></tr>`;
}
function addRow(){
  const tr=document.createElement('tr');tr.dataset.id='';tr.innerHTML=rowHtml({id:'',shirt:'',player:'',club:'',country:'',division:$('#fdiv').value,goals:0,games:'',age:''}).replace(/^<tr[^>]*>|<\/tr>$/g,'');
  tr.classList.add('dirty');$('#rows').prepend(tr);tr.querySelector('[data-f=shirt]').focus();
}
function collect(btn){const tr=btn.closest('tr');const o={id:tr.dataset.id||null};tr.querySelectorAll('[data-f]').forEach(e=>o[e.dataset.f]=e.value);return {tr,o}}
async function save(btn){
  const {tr,o}=collect(btn);
  if(!o.player.trim()){toast('Player name required',false);return}
  const r=await fetch('/api/save',{method:'POST',body:JSON.stringify(o)}).then(x=>x.json());
  if(r.ok){tr.dataset.id=r.id;tr.classList.remove('dirty');updateDirty();if(r.newclub)registerClub(r.newclub);if(!maybeResetAfterSave())toast(r.newclub?`Saved ✓ · ＋club "${r.newclub}"`:'Saved ✓');}else toast('Error: '+r.error,false);
}
function unsaved(){return document.querySelectorAll('tr.dirty').length}
function updateDirty(){const n=unsaved();const b=document.querySelector('.b-saveall');if(b){b.textContent=n?`💾 Save All (${n})`:'💾 Save All';b.style.opacity=n?'1':'.55';}}
async function saveAll(){
  const dirty=[...document.querySelectorAll('tr.dirty')];
  if(!dirty.length){toast('Nothing to save');return;}
  let ok=0,noname=0,err=0,lastErr='';
  for(const tr of dirty){
    const o={id:tr.dataset.id||null};tr.querySelectorAll('[data-f]').forEach(e=>o[e.dataset.f]=e.value);
    if(!(o.player||'').trim()){noname++;continue;}
    try{const r=await fetch('/api/save',{method:'POST',body:JSON.stringify(o)}).then(x=>x.json());
      if(r.ok){tr.dataset.id=r.id;tr.classList.remove('dirty');if(r.newclub)registerClub(r.newclub);ok++;}
      else{err++;lastErr=r.error||'save failed';}}catch(e){err++;lastErr=String(e);}
  }
  updateDirty();
  const fail=noname+err;
  if(fail){
    const parts=[`Saved ${ok}`];
    if(noname)parts.push(`${noname} skipped (need a name)`);
    if(err)parts.push(`${err} failed: ${lastErr}`);
    toast(parts.join(' · '), false);
  } else if(!maybeResetAfterSave(`Saved ${ok} ✓ · ready for the next team`))
    toast(`Saved ${ok} ✓`);
}
async function doReset(focusSel){
  $('#q').value='';$('#fdiv').value='';$('#fcty').value='';$('#fclub').value='';
  $('#sortby').value='blanks';
  await refreshClubs();
  await load();
  if(focusSel){const el=$(focusSel);if(el)el.focus();}
}
async function resetView(){
  if(!guardDiscard())return;
  await doReset();
  toast('Reset · filters cleared, blank rows on top');
}
function maybeResetAfterSave(msg){
  const t=$('#resetonsave');
  if(t&&t.checked&&unsaved()===0){
    doReset('#fclub');
    toast(msg||'Saved ✓ · ready for the next team');
    return true;
  }
  return false;
}
function BULK_LABEL(f){return {division:'League',country:'Country',club:'Club'}[f]||f;}
function fillBulkList(){
  const f=$('#bulkfield').value;
  const src=f==='division'?LK.divisions:f==='country'?LK.countries:LK.clubs;
  $('#bulkvallist').innerHTML=src.map(x=>`<option value="${esc(x)}">`).join('');
}
function bulkApply(){
  const f=$('#bulkfield').value, v=$('#bulkval').value.trim();
  if(!v){toast('Type or pick a value first',false);return;}
  const rows=[...document.querySelectorAll('#rows tr')];
  if(!rows.length){toast('No rows shown',false);return;}
  let n=0;
  rows.forEach(tr=>{const el=tr.querySelector('[data-f="'+f+'"]');if(el&&el.value!==v){el.value=v;tr.classList.add('dirty');n++;}});
  updateDirty();
  toast(n?`${BULK_LABEL(f)} → ${v} on ${n} row${n==1?'':'s'} · review & Save All`:'Already set on all shown',n>0);
}
async function del(btn){
  const {tr,o}=collect(btn);
  if(!o.id){tr.remove();return}
  if(!confirm('Delete '+o.player+'?'))return;
  const r=await fetch('/api/delete',{method:'POST',body:JSON.stringify({id:o.id})}).then(x=>x.json());
  if(r.ok){tr.remove();toast('Deleted')}else toast('Error',false);
}
async function exportJson(){
  toast('Publishing…');
  const r=await fetch('/api/export',{method:'POST'}).then(x=>x.json()).catch(e=>({ok:false,error:String(e)}));
  if(r.backup)$('#bkp').textContent='🛟 '+r.backup;
  if(r.ok)toast(r.count+' scorers · '+(r.published||'saved')+(r.backup_error?' · backup failed: '+r.backup_error:''), !r.backup_error&&!/fail|error/.test(r.published||''));
  else toast('Publish failed'+(r.error?': '+r.error:''),false);
}
function openSquads(){ // own window inside the app; a browser tab otherwise
  if(window.pywebview&&window.pywebview.api&&window.pywebview.api.open_squads)window.pywebview.api.open_squads();
  else window.open('/squads','squadslocal');
}
function guardDiscard(){return unsaved()>0 ? confirm(unsaved()+' unsaved change(s) will be lost. Discard them?') : true;}
let t;$('#q').addEventListener('input',()=>{clearTimeout(t);t=setTimeout(()=>{if(guardDiscard())load();},300)});
$('#fdiv').addEventListener('change',async()=>{if(!guardDiscard())return;$('#fclub').value='';await refreshClubs();load();});
$('#fcty').addEventListener('change',async()=>{if(!guardDiscard())return;$('#fclub').value='';await refreshClubs();load();});
$('#fclub').addEventListener('input',()=>{clearTimeout(t);t=setTimeout(()=>{if(guardDiscard())load();},300)});
$('#sortby').addEventListener('change',()=>{if(guardDiscard())load();});
$('#bulkfield').addEventListener('change',fillBulkList);
document.addEventListener('input',e=>{const tr=e.target.closest('tr');if(tr){tr.classList.add('dirty');updateDirty();}});
window.addEventListener('beforeunload',e=>{if(unsaved()>0){e.preventDefault();e.returnValue='';}});
boot();
</script></body></html>"""

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _send(self,code,body,ctype="application/json"):
        b=body.encode() if isinstance(body,str) else body
        self.send_response(code);self.send_header("Content-Type",ctype)
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        try:
            return self._do_GET()
        except Exception as e:
            import traceback
            try: open("/tmp/squads_editor_error.log","a",encoding="utf-8").write(traceback.format_exc()+"\n")
            except Exception: pass
            return self._send(200,json.dumps({"error":str(e),"type":type(e).__name__}))
    def _do_GET(self):
        u=urllib.parse.urlparse(self.path);qs=urllib.parse.parse_qs(u.query)
        if u.path=="/":
            return self._send(200,PAGE,"text/html; charset=utf-8")
        if u.path in("/squads","/squadgoals.html"):
            return self._send(200,open(SQUADS_PAGE,encoding="utf-8").read(),"text/html; charset=utf-8")
        if u.path=="/squads.json":
            return self._send(200,squads_payload())
        if u.path=="/api/version":
            return self._send(200,json.dumps({"v":db_version()}))
        if u.path=="/api/lookups":
            c=db()
            out={"clubs":[r[0] for r in c.execute("SELECT name FROM clubs WHERE name IS NOT NULL ORDER BY name")],
                 "countries":[r[0] for r in c.execute("SELECT name FROM countries WHERE name IS NOT NULL ORDER BY name")],
                 "divisions":[r[0] for r in c.execute("SELECT name FROM divisions WHERE name IS NOT NULL ORDER BY name")],
                 "dbpath":DB,"backup":backup_status()}
            c.close();return self._send(200,json.dumps(out))
        if u.path=="/api/clubs":
            dv=qs.get("division",[""])[0];ct=qs.get("country",[""])[0]
            w=["club IS NOT NULL AND club<>''"];p=[]
            if dv:w.append("division=?");p.append(dv)
            if ct:w.append("country=?");p.append(ct)
            sql="SELECT DISTINCT club FROM players WHERE "+" AND ".join(w)+" ORDER BY club"
            c=db();clubs=[r[0] for r in c.execute(sql,p)];c.close()
            return self._send(200,json.dumps(clubs))
        if u.path=="/api/players":
            q=qs.get("q",[""])[0].strip();dv=qs.get("division",[""])[0];ct=qs.get("country",[""])[0]
            cl=qs.get("club",[""])[0].strip();sort=qs.get("sort",["goals"])[0]
            lim=int(qs.get("limit",["400"])[0])
            w=[];p=[]
            if q: w.append("player LIKE ?");p.append("%"+q+"%")
            if dv:w.append("division=?");p.append(dv)
            if ct:w.append("country=?");p.append(ct)
            if cl:w.append("club=?");p.append(cl)
            where=(" WHERE "+" AND ".join(w)) if w else ""
            if sort=="club":     order="club, CAST(shirt AS INTEGER), player"
            elif sort=="blanks": order="(player IS NULL OR TRIM(player)='') DESC, club, CAST(shirt AS INTEGER), player"
            elif sort=="recent": order="(updated_at IS NULL), updated_at DESC, player"
            else:                order="goals DESC, player"
            sql=f"""SELECT id,shirt,player,club,country,division,goals,games,age,updated_at,
                    RANK() OVER (ORDER BY goals DESC) rk FROM players {where}
                    ORDER BY {order} LIMIT ?"""
            c=db();ensure_schema(c);rows=[dict(r) for r in c.execute(sql,p+[lim])];c.close()
            return self._send(200,json.dumps(rows))
        return self._send(404,"{}")
    def do_POST(self):
        with (_PUBLISH if self.path.startswith("/api/export") else _WRITE):
            return self._do_POST()
    def _do_POST(self):
        ln=int(self.headers.get("Content-Length",0));raw=self.rfile.read(ln).decode() if ln else "{}"
        try:body=json.loads(raw or "{}")
        except:body={}
        u=urllib.parse.urlparse(self.path)
        try:
            if u.path=="/api/save":
                c=db();ensure_schema(c);cur=c.cursor()
                now=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                def iv(x):
                    try:return int(float(x))
                    except:return None
                fields=dict(shirt=(str(body.get("shirt")) if body.get("shirt") not in (None,"") else None),
                            player=body.get("player"),club=body.get("club") or None,
                            country=body.get("country") or None,division=body.get("division") or None,
                            goals=iv(body.get("goals")) or 0,games=iv(body.get("games")),age=iv(body.get("age")))
                newtuple=(fields["shirt"],fields["player"],fields["club"],fields["country"],
                          fields["division"],fields["goals"],fields["games"],fields["age"])
                if body.get("id"):
                    # Only bump the edit-stamp when the row's content actually changed,
                    # so "Edited" stays a truthful last-change date (a no-op Save won't move it).
                    old=cur.execute("SELECT shirt,player,club,country,division,goals,games,age FROM players WHERE id=?",
                                    (body["id"],)).fetchone()
                    if old is None or tuple(old)!=newtuple:
                        cur.execute("UPDATE players SET shirt=?,player=?,club=?,country=?,division=?,goals=?,games=?,age=?,updated_at=? WHERE id=?",
                            newtuple+(now,body["id"]))
                    nid=body["id"]
                else:
                    nid=(cur.execute("SELECT COALESCE(MAX(id),0)+1 FROM players").fetchone()[0])
                    cur.execute("INSERT INTO players(id,shirt,player,club,country,division,goals,games,age,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (nid,)+newtuple+(now,))
                # Auto-register a brand-new club in the master Clubs lookup (clubs ONLY,
                # per Rui — countries/divisions stay manual). Keeps the per-row Club
                # dropdown in sync with new entries.
                newclub=None
                if fields["club"]:
                    if not cur.execute("SELECT 1 FROM clubs WHERE name=? LIMIT 1",(fields["club"],)).fetchone():
                        ncid=cur.execute("SELECT COALESCE(MAX(id),0)+1 FROM clubs").fetchone()[0]
                        cur.execute("INSERT INTO clubs(id,name) VALUES(?,?)",(ncid,fields["club"]))
                        newclub=fields["club"]
                c.commit();c.close();return self._send(200,json.dumps({"ok":True,"id":nid,"newclub":newclub}))
            if u.path=="/api/delete":
                c=db();c.execute("DELETE FROM players WHERE id=?",(body.get("id"),));c.commit();c.close()
                return self._send(200,json.dumps({"ok":True}))
            if u.path=="/api/export":
                backup_error=backup_db()   # never blocks the publish; the toast reports a failure
                c=db()
                rows=[dict(r) for r in c.execute("""
                    SELECT player,club,country,division,goals,games,age,shirt,
                      RANK() OVER (ORDER BY goals DESC) rk_overall,
                      RANK() OVER (PARTITION BY division ORDER BY goals DESC) rk_league,
                      RANK() OVER (PARTITION BY country  ORDER BY goals DESC) rk_country
                    FROM players WHERE goals>0 ORDER BY goals DESC""")]
                c.close()
                import subprocess  # datetime is imported at module level
                payload={"generated":datetime.datetime.now().isoformat(timespec="seconds"),
                         "metric":"historical career league goals","count":len(rows),"rows":rows}
                open(EXPORT,"w",encoding="utf-8").write(json.dumps(payload,ensure_ascii=False))
                # --- squads.json: every club's full roster + career goals (feeds squadgoals.html) ---
                # Best-effort: a problem here must NEVER block the scorers publish + git push below.
                try:
                    feed=squads_payload(payload["generated"])
                    open(SQUADS_JSON,"w",encoding="utf-8").write(feed)
                except Exception as _sqe:
                    log_error("squads.json export failed: "+repr(_sqe))
                published="saved locally"
                try:
                    def git(*a): return subprocess.run(["git","-C",REPO,*a],capture_output=True,text=True,timeout=90)
                    git("add","historical_scorers.json","squads.json","squadgoals.html")
                    stamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                    cm=git("commit","-m",f"auto: squads data + scorers update {stamp}")
                    blob=((cm.stdout or '')+(cm.stderr or '')).lower()
                    if cm.returncode!=0 and "nothing to commit" in blob:
                        published="no changes since last publish"
                    elif cm.returncode!=0:
                        published="commit failed: "+((cm.stderr or cm.stdout) or '').strip()[:120]
                    else:
                        pu=git("push")
                        published="pushed live \u2713" if pu.returncode==0 else "committed, push failed: "+(pu.stderr or '').strip()[:120]
                except Exception as e:
                    published="git error: "+str(e)
                return self._send(200,json.dumps({"ok":True,"count":len(rows),"published":published,
                                                  "backup":backup_status(),"backup_error":backup_error}))
        except Exception as e:
            return self._send(200,json.dumps({"ok":False,"error":str(e)}))
        return self._send(404,"{}")

class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True      # a browser holding a connection open can't freeze the editor

def make_server():
    """Back up the database, then return the (not yet running) server."""
    backup_db()
    return Server(("127.0.0.1",PORT),H)

if __name__=="__main__":
    if not os.path.exists(DB):
        raise SystemExit("DB not found: "+DB)
    with make_server() as srv:
        url=f"http://127.0.0.1:{PORT}"
        print(f"Squads DB Editor running → {url}")
        print(f"DB: {DB}")
        try: threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        except: pass
        srv.serve_forever()
