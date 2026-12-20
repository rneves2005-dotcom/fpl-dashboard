#!/usr/bin/env python3
"""
Squads DB Editor — a zero-install, Access-style editor for squads.db.
Pure stdlib (http.server + sqlite3). Edit players/goals in the browser,
pick Club/Country/Division from dropdowns (no typos), Add/Delete rows,
sort by Goals or Club/Shirt, and Export the ranked data to the dashboard.

Run:   python3 tools/squads_editor.py
Then open http://127.0.0.1:8799  in your browser.
"""
import json, sqlite3, http.server, socketserver, urllib.parse, os, webbrowser, threading

DB  = os.environ.get("SQUADS_DB", os.path.expanduser("~/Library/CloudStorage/OneDrive-Personal/Claude/DB/squads.db"))
REPO= os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPORT = os.path.join(REPO, "historical_scorers.json")
PORT= 8799

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row; return c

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
  .b-exp{border-color:var(--acc);color:var(--acc)}
  .b-xls{border-color:#1f6feb;color:#79b8ff}
  .b-xls:hover{border-color:#79b8ff}
  .wrap{padding:10px 20px 80px}
  table{width:100%;border-collapse:collapse}
  th{text-align:left;color:var(--mut);font:600 11px 'Barlow';text-transform:uppercase;letter-spacing:.5px;padding:8px 6px;border-bottom:1px solid var(--line);position:sticky;top:57px;background:var(--bg)}
  td{padding:4px 6px;border-bottom:1px solid #1c2330;vertical-align:middle}
  td input,td select{width:100%;padding:5px 6px}
  td.num input{width:70px;text-align:right}
  td.rk{color:var(--acc);font:700 13px 'Oswald';width:44px}
  .b-save{padding:5px 9px;border-color:var(--grn);color:#9be3ab}
  .b-del{padding:5px 9px;border-color:var(--red);color:#f3a7a3}
  tr.dirty td{background:#1a1f14}
  #toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:var(--grn);color:#021;padding:10px 18px;border-radius:8px;font-weight:700;opacity:0;transition:.3s;pointer-events:none}
  #toast.show{opacity:1}
  .count{color:var(--mut);font-size:12px;margin-left:auto}
</style></head><body>
<header><h1>⚽ Squads DB Editor</h1><span class="sub" id="dbpath"></span></header>
<div class="bar">
  <input id="q" placeholder="🔎 Search player…" style="width:180px">
  <select id="fdiv"><option value="">All Leagues</option></select>
  <select id="fcty"><option value="">All Countries</option></select>
  <input id="fclub" list="clubfilter" placeholder="All Clubs" style="width:150px">
  <select id="sortby"><option value="goals">Sort ▸ Goals</option><option value="club">Sort ▸ Club / Shirt</option></select>
  <button class="b-add" onclick="addRow()">＋ Add Player</button>
  <button class="b-saveall" onclick="saveAll()">💾 Save All</button>
  <button class="b-exp" onclick="exportJson()">⬆ Publish to Live</button>
  <button class="b-xls" onclick="toExcel()">📊 Sync to Excel</button>
  <span class="count" id="count"></span>
</div>
<div class="wrap">
<table><thead><tr>
  <th>#</th><th style="width:52px">Shirt</th><th style="min-width:160px">Player</th><th style="min-width:150px">Club</th>
  <th style="width:150px">Country</th><th style="width:170px">League</th>
  <th style="width:80px">Goals</th><th style="width:70px">Games</th><th style="width:60px">Age</th><th style="width:120px"></th>
</tr></thead><tbody id="rows"></tbody></table>
</div>
<div id="toast"></div>
<datalist id="clublist"></datalist>
<datalist id="clubfilter"></datalist>
<script>
let LK={clubs:[],countries:[],divisions:[]};
const $=s=>document.querySelector(s);
function toast(m,ok=true){const t=$('#toast');t.textContent=m;t.style.background=ok?'var(--grn)':'var(--red)';t.classList.add('show');setTimeout(()=>t.classList.remove('show'),1800)}
async function boot(){
  const r=await fetch('/api/lookups').then(x=>x.json());LK=r;$('#dbpath').textContent=r.dbpath;
  $('#clublist').innerHTML=LK.clubs.map(c=>`<option value="${esc(c)}">`).join('');
  $('#fdiv').innerHTML+=LK.divisions.map(d=>`<option>${esc(d)}</option>`).join('');
  $('#fcty').innerHTML+=LK.countries.map(c=>`<option>${esc(c)}</option>`).join('');
  await refreshClubs();
  load();
}
async function refreshClubs(){
  const p=new URLSearchParams({division:$('#fdiv').value,country:$('#fcty').value});
  const clubs=await fetch('/api/clubs?'+p).then(x=>x.json());
  $('#clubfilter').innerHTML=clubs.map(c=>`<option value="${esc(c)}">`).join('');
}
function esc(s){return (s==null?'':String(s)).replace(/"/g,'&quot;').replace(/</g,'&lt;')}
function opts(list,sel){return list.map(x=>`<option${x===sel?' selected':''}>${esc(x)}</option>`).join('')}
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
  if(r.ok){tr.dataset.id=r.id;tr.classList.remove('dirty');updateDirty();toast('Saved ✓')}else toast('Error: '+r.error,false);
}
function unsaved(){return document.querySelectorAll('tr.dirty').length}
function updateDirty(){const n=unsaved();const b=document.querySelector('.b-saveall');if(b){b.textContent=n?`💾 Save All (${n})`:'💾 Save All';b.style.opacity=n?'1':'.55';}}
async function saveAll(){
  const dirty=[...document.querySelectorAll('tr.dirty')];
  if(!dirty.length){toast('Nothing to save');return;}
  let ok=0,fail=0;
  for(const tr of dirty){
    const o={id:tr.dataset.id||null};tr.querySelectorAll('[data-f]').forEach(e=>o[e.dataset.f]=e.value);
    if(!(o.player||'').trim()){fail++;continue;}
    try{const r=await fetch('/api/save',{method:'POST',body:JSON.stringify(o)}).then(x=>x.json());
      if(r.ok){tr.dataset.id=r.id;tr.classList.remove('dirty');ok++;}else fail++;}catch(e){fail++;}
  }
  updateDirty();toast(`Saved ${ok}${fail?' · '+fail+' skipped (need a name)':''} ✓`, !fail);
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
  const r=await fetch('/api/export',{method:'POST'}).then(x=>x.json()).catch(()=>({ok:false}));
  if(r.ok)toast(r.count+' scorers · '+(r.published||'saved'), !/fail|error/.test(r.published||''));
  else toast('Publish failed',false);
}
async function toExcel(){
  toast('Writing Squads_Data.xlsx…');
  const r=await fetch('/api/toexcel',{method:'POST'}).then(x=>x.json()).catch(()=>({ok:false}));
  toast(r.ok ? (r.msg||'Excel updated')+' — now Refresh in Excel' : 'Excel sync failed'+(r.msg?': '+r.msg:''), !!r.ok);
}
function guardDiscard(){return unsaved()>0 ? confirm(unsaved()+' unsaved change(s) will be lost. Discard them?') : true;}
let t;$('#q').addEventListener('input',()=>{clearTimeout(t);t=setTimeout(()=>{if(guardDiscard())load();},300)});
$('#fdiv').addEventListener('change',async()=>{if(!guardDiscard())return;$('#fclub').value='';await refreshClubs();load();});
$('#fcty').addEventListener('change',async()=>{if(!guardDiscard())return;$('#fclub').value='';await refreshClubs();load();});
$('#fclub').addEventListener('input',()=>{clearTimeout(t);t=setTimeout(()=>{if(guardDiscard())load();},300)});
$('#sortby').addEventListener('change',()=>{if(guardDiscard())load();});
document.addEventListener('input',e=>{const tr=e.target.closest('tr');if(tr){tr.classList.add('dirty');updateDirty();}});
window.addEventListener('beforeunload',e=>{if(unsaved()>0){e.preventDefault();e.returnValue='';}});
boot();
</script></body></html>"""

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def _send(self,code,body,ctype="application/json"):
        b=body.encode() if isinstance(body,str) else body
        self.send_response(code);self.send_header("Content-Type",ctype)
        self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):
        u=urllib.parse.urlparse(self.path);qs=urllib.parse.parse_qs(u.query)
        if u.path=="/":
            return self._send(200,PAGE,"text/html; charset=utf-8")
        if u.path=="/api/lookups":
            c=db()
            out={"clubs":[r[0] for r in c.execute("SELECT name FROM clubs WHERE name IS NOT NULL ORDER BY name")],
                 "countries":[r[0] for r in c.execute("SELECT name FROM countries WHERE name IS NOT NULL ORDER BY name")],
                 "divisions":[r[0] for r in c.execute("SELECT name FROM divisions WHERE name IS NOT NULL ORDER BY name")],
                 "dbpath":DB}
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
            order="club, CAST(shirt AS INTEGER), player" if sort=="club" else "goals DESC, player"
            sql=f"""SELECT id,shirt,player,club,country,division,goals,games,age,
                    RANK() OVER (ORDER BY goals DESC) rk FROM players {where}
                    ORDER BY {order} LIMIT ?"""
            c=db();rows=[dict(r) for r in c.execute(sql,p+[lim])];c.close()
            return self._send(200,json.dumps(rows))
        return self._send(404,"{}")
    def do_POST(self):
        ln=int(self.headers.get("Content-Length",0));raw=self.rfile.read(ln).decode() if ln else "{}"
        try:body=json.loads(raw or "{}")
        except:body={}
        u=urllib.parse.urlparse(self.path)
        try:
            if u.path=="/api/save":
                c=db();cur=c.cursor()
                def iv(x):
                    try:return int(float(x))
                    except:return None
                fields=dict(shirt=(str(body.get("shirt")) if body.get("shirt") not in (None,"") else None),
                            player=body.get("player"),club=body.get("club") or None,
                            country=body.get("country") or None,division=body.get("division") or None,
                            goals=iv(body.get("goals")) or 0,games=iv(body.get("games")),age=iv(body.get("age")))
                if body.get("id"):
                    cur.execute("UPDATE players SET shirt=?,player=?,club=?,country=?,division=?,goals=?,games=?,age=? WHERE id=?",
                        (fields["shirt"],fields["player"],fields["club"],fields["country"],fields["division"],fields["goals"],fields["games"],fields["age"],body["id"]))
                    nid=body["id"]
                else:
                    nid=(cur.execute("SELECT COALESCE(MAX(id),0)+1 FROM players").fetchone()[0])
                    cur.execute("INSERT INTO players(id,shirt,player,club,country,division,goals,games,age) VALUES(?,?,?,?,?,?,?,?,?)",
                        (nid,fields["shirt"],fields["player"],fields["club"],fields["country"],fields["division"],fields["goals"],fields["games"],fields["age"]))
                c.commit();c.close();return self._send(200,json.dumps({"ok":True,"id":nid}))
            if u.path=="/api/delete":
                c=db();c.execute("DELETE FROM players WHERE id=?",(body.get("id"),));c.commit();c.close()
                return self._send(200,json.dumps({"ok":True}))
            if u.path=="/api/toexcel":
                import subprocess, sys
                script=os.path.join(os.path.dirname(os.path.abspath(__file__)),"squads_to_excel.py")
                r=subprocess.run([sys.executable,script],capture_output=True,text=True,timeout=180)
                if r.returncode==0:
                    pl=next((l.strip() for l in (r.stdout or '').splitlines() if l.strip().lower().startswith("players")),"")
                    return self._send(200,json.dumps({"ok":True,"msg":pl or "updated"}))
                return self._send(200,json.dumps({"ok":False,"msg":(r.stderr or '').strip()[-160:]}))
            if u.path=="/api/export":
                c=db()
                rows=[dict(r) for r in c.execute("""
                    SELECT player,club,country,division,goals,games,age,shirt,
                      RANK() OVER (ORDER BY goals DESC) rk_overall,
                      RANK() OVER (PARTITION BY division ORDER BY goals DESC) rk_league,
                      RANK() OVER (PARTITION BY country  ORDER BY goals DESC) rk_country
                    FROM players WHERE goals>0 ORDER BY goals DESC""")]
                c.close()
                import datetime, subprocess
                payload={"generated":datetime.datetime.now().isoformat(timespec="seconds"),
                         "metric":"historical career league goals","count":len(rows),"rows":rows}
                open(EXPORT,"w").write(json.dumps(payload,ensure_ascii=False))
                published="saved locally"
                try:
                    def git(*a): return subprocess.run(["git","-C",REPO,*a],capture_output=True,text=True,timeout=90)
                    git("add","historical_scorers.json")
                    stamp=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                    cm=git("commit","-m",f"auto: squads scorers update {stamp}")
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
                return self._send(200,json.dumps({"ok":True,"count":len(rows),"published":published}))
        except Exception as e:
            return self._send(200,json.dumps({"ok":False,"error":str(e)}))
        return self._send(404,"{}")

if __name__=="__main__":
    if not os.path.exists(DB):
        raise SystemExit("DB not found: "+DB)
    socketserver.TCPServer.allow_reuse_address=True
    with socketserver.TCPServer(("127.0.0.1",PORT),H) as srv:
        url=f"http://127.0.0.1:{PORT}"
        print(f"Squads DB Editor running → {url}")
        print(f"DB: {DB}")
        try: threading.Timer(0.6, lambda: webbrowser.open(url)).start()
        except: pass
        srv.serve_forever()
