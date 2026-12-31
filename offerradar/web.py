"""本地 Web 面板：岗位列表、筛选、匹配理由、截止提醒、投递队列。"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict
from urllib.parse import parse_qs, urlparse

PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>offerradar · 校招雷达</title>
<style>
 body{font-family:system-ui,"Microsoft YaHei",sans-serif;margin:24px;background:#f7f8fa;color:#1f2328}
 h1{font-size:20px;margin:0 0 4px}
 .sub{color:#666;font-size:13px;margin-bottom:12px}
 .filters{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;background:#fff;padding:10px 12px;border-radius:8px;margin-bottom:12px;font-size:13px}
 .filters label{display:flex;align-items:center;gap:4px}
 .filters input[type=text],.filters input[type=number],.filters select{padding:3px 6px;border:1px solid #ccc;border-radius:5px}
 table{border-collapse:collapse;width:100%;background:#fff;border-radius:8px;overflow:hidden}
 th,td{padding:8px 10px;border-bottom:1px solid #eee;vertical-align:top;font-size:13px;text-align:left}
 th{background:#f0f2f5}
 .score{font-weight:700;color:#0a7}
 .reasons{color:#2a6;font-size:12px}
 .gaps{color:#a60;font-size:12px}
 a{color:#06c}
 button{padding:4px 10px;border:1px solid #ccc;border-radius:6px;background:#fff;cursor:pointer}
 .tabs{display:flex;gap:8px;margin-bottom:10px}
 .tabs button.active{background:#06c;color:#fff;border-color:#06c}
 select{padding:3px 6px;border:1px solid #ccc;border-radius:5px}
</style>
</head>
<body>
<h1>offerradar · 校招雷达</h1>
<div class="sub">你的阶段：{{STAGE}} · 数据来自 jobradar；匹配理由与待核实项由本地画像规则生成。</div>
<div class="tabs">
  <button id="tab-jobs" class="active" onclick="showTab('jobs')">岗位列表</button>
  <button id="tab-apps" onclick="showTab('apps')">投递记录</button>
</div>
<div id="view-jobs">
<div class="filters">
  <label>最低分 <input id="min" type="number" value="55" style="width:56px"></label>
  <label>城市 <input id="city" type="text" placeholder="广州" style="width:64px"></label>
  <label>类型
    <select id="type">
      <option value="">全部</option>
      <option value="intern">实习</option>
      <option value="campus">校招</option>
    </select>
  </label>
  <label>专业 <select id="major">{{MAJOR_OPTIONS}}</select></label>
  <label><input id="major_core" type="checkbox"> 只看专业核心词</label>
  <label>技能 <input id="skill" type="text" placeholder="Python / 数据分析" style="width:110px"></label>
  <label>标题关键词 <input id="keyword" type="text" placeholder="前端 / 算法" style="width:100px"></label>
  <label>截止≤ <input id="days" type="number" placeholder="天" style="width:56px"></label>
  <label><input id="require_skill" type="checkbox"> 只看技能命中</label>
  <label><input id="grad_year_known" type="checkbox"> 只看届次明确</label>
  <label><input id="deadline_known" type="checkbox"> 只看有截止日</label>
  <button onclick="load()">应用筛选</button>
  <button onclick="scan()">重新扫描</button>
</div>
<div id="jobcount" class="sub"></div>
<table id="t">
<thead><tr><th>分数</th><th>公司 / 岗位</th><th>城市</th><th>类型</th><th>截止</th><th>匹配理由</th><th>待核实</th><th>操作</th></tr></thead>
<tbody></tbody>
</table>
</div>
<div id="view-apps" style="display:none">
  <div class="sub">投递记录：改了状态会自动保存，用于跟踪「投了哪个、进展到哪一步」。</div>
  <table id="at">
  <thead><tr><th>公司 / 岗位</th><th>状态</th><th>渠道</th><th>时间</th><th>备注</th><th>链接</th></tr></thead>
  <tbody></tbody>
  </table>
</div>
<script>
function val(id){return document.getElementById(id).value.trim()}
function checked(id){return document.getElementById(id).checked}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
var STATUS=[['opened','已打开（待人工提交）'],['sent','已发送'],['submitted','已提交'],['written_test','笔试'],['interview','面试'],['offer','Offer'],['rejected','未通过'],['withdrawn','已撤回'],['error','出错']];
function showTab(name){
  document.getElementById('view-jobs').style.display = name==='jobs' ? '' : 'none';
  document.getElementById('view-apps').style.display = name==='apps' ? '' : 'none';
  document.getElementById('tab-jobs').className = name==='jobs' ? 'active' : '';
  document.getElementById('tab-apps').className = name==='apps' ? 'active' : '';
  if(name==='apps') loadApps();
}
async function loadApps(){
  const r=await fetch('/api/applications');
  const data=await r.json();
  const tb=document.querySelector('#at tbody');
  tb.innerHTML='';
  if(!data.length){
    tb.innerHTML='<tr><td colspan="6">还没有投递记录。岗位列表里的「投递」按钮只是预演；用命令行的 apply --yes 或在下面的状态里手动标记。</td></tr>';
    return;
  }
  for(const a of data){
    const tr=document.createElement('tr');
    const name=(a.company||'（岗位快照已清）')+' · '+(a.title||a.job_id);
    const link=a.url ? '<a target="_blank" href="'+esc(a.url)+'">'+esc(name)+'</a>' : esc(name);
    let opts='';
    let known=false;
    for(const [v,l] of STATUS){ if(a.status===v) known=true; opts+='<option value="'+v+'"'+(a.status===v?' selected':'')+'>'+l+'</option>'; }
    if(!known && a.status) opts='<option value="'+esc(a.status)+'" selected>'+esc(a.status)+'</option>'+opts;
    tr.innerHTML='<td>'+link+'</td>'+
      '<td><select onchange="setStatus(this, \\''+esc(a.job_id)+'\\', this.value)">'+opts+'</select></td>'+
      '<td>'+esc(a.channel||'')+'</td>'+
      '<td>'+esc(a.applied_at||'')+'</td>'+
      '<td>'+esc(a.note||'')+'</td>'+
      '<td>'+(a.url?'<a target="_blank" href="'+esc(a.url)+'">打开</a>':'')+'</td>';
    tb.appendChild(tr);
  }
}
async function setStatus(sel, jobId, status){
  const r=await fetch('/api/applications/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({job_id:jobId,status:status})});
  if(!r.ok){ alert('更新失败'); }
  loadApps();
}
async function load(){
  const p=new URLSearchParams();
  p.set('min_score', val('min')||'0');
  if(val('city')) p.set('city', val('city'));
  if(val('type')) p.set('type', val('type'));
  if(val('major')) p.set('major', val('major'));
  if(checked('major_core')) p.set('major_core','1');
  if(val('skill')) p.set('skill', val('skill'));
  if(val('keyword')) p.set('keyword', val('keyword'));
  if(val('days')) p.set('days', val('days'));
  if(checked('require_skill')) p.set('require_skill','1');
  if(checked('grad_year_known')) p.set('grad_year_known','1');
  if(checked('deadline_known')) p.set('deadline_known','1');
  const r=await fetch('/api/jobs?'+p.toString());
  const data=await r.json();
  const tb=document.querySelector('#t tbody');
  tb.innerHTML='';
  for(const j of data){
    const tr=document.createElement('tr');
    const dl=j.apply_end? (j.apply_end+' ('+(j.days_to_deadline??'?')+'天)') : '未标注';
    const ty={intern:'实习',campus:'校招',social:'社招'}[j.recruit_type]||j.recruit_type||'';
    tr.innerHTML='<td class="score">'+j.score+'</td>'+
      '<td><a target="_blank" href="'+j.url+'">'+j.company+' · '+j.title+'</a></td>'+
      '<td>'+((j.cities||[]).join('、'))+'</td>'+
      '<td>'+ty+'</td>'+
      '<td>'+dl+'</td>'+
      '<td class="reasons">'+(j.reasons||[]).join('<br>')+'</td>'+
      '<td class="gaps">'+(j.gaps||[]).join('<br>')+'</td>'+
      '<td><button onclick="applyOne(\\''+j.id.replace(/'/g,"")+'\\')">投递</button></td>';
    tb.appendChild(tr);
  }
  document.getElementById('jobcount').textContent='共 '+data.length+' 条（已应用筛选） · 数据来自 jobradar';
}
async function scan(){
  const r=await fetch('/api/scan',{method:'POST'});
  const d=await r.json();
  alert('扫描完成：'+JSON.stringify(d));
  load();
}
async function applyOne(id){
  const r=await fetch('/api/apply',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:[id],channel:'browser',dry_run:true})});
  const d=await r.json();
  alert('预演：'+JSON.stringify(d.results||d));
}
load();
</script>
</body>
</html>
"""


def _bool(q: Dict[str, Any], key: str) -> bool:
    v = (q.get(key) or [""])[0]
    return v in ("1", "true", "True", "yes", "on")


def serve(
    store: Any,
    config: Dict[str, Any],
    profile: Dict[str, Any],
    scan_fn: Callable[[], Dict[str, Any]] | None = None,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    from .apply import apply_batch
    from .majors import list_majors
    from .matcher import stage_for

    profile_major = profile.get("major") or ""
    opts = ['<option value="">全部</option>']
    for m in list_majors():
        sel = " selected" if m == profile_major else ""
        opts.append(f'<option value="{m}"{sel}>{m}</option>')
    gy = profile.get("grad_year")
    stage = f"{gy} 届 · {stage_for(gy)}" if gy else "未填届次"
    page = PAGE.replace("{{MAJOR_OPTIONS}}", "".join(opts)).replace("{{STAGE}}", stage)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/jobs"):
                q = parse_qs(urlparse(self.path).query)

                def one(key: str, default: str = "") -> str:
                    return (q.get(key) or [default])[0]

                min_score = int(one("min_score", "0") or 0)
                days_s = one("days")
                days = int(days_s) if days_s else None
                jobs = store.list_jobs(
                    min_score=min_score,
                    days=days,
                    city=one("city") or None,
                    skill=one("skill") or None,
                    rtype=one("type") or None,
                    keyword=one("keyword") or None,
                    require_skill=_bool(q, "require_skill"),
                    grad_year_known=_bool(q, "grad_year_known"),
                    deadline_known=_bool(q, "deadline_known"),
                    major=one("major") or None,
                    major_core=_bool(q, "major_core"),
                )
                body = json.dumps(jobs, ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            elif self.path.startswith("/api/applications"):
                body = json.dumps(store.applications_with_jobs(), ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            else:
                self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                data = {}
            if self.path.startswith("/api/scan"):
                try:
                    res = scan_fn() if scan_fn else {"error": "scan unavailable"}
                    self._send(200, json.dumps(res, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
                except Exception as exc:  # noqa: BLE001
                    self._send(500, json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            elif self.path.startswith("/api/apply"):
                ids = data.get("ids") or []
                jobs = [store.get_job(i) for i in ids]
                jobs = [j for j in jobs if j]
                res = apply_batch(jobs, profile, config, store, channel=data.get("channel", "browser"), dry_run=bool(data.get("dry_run", True)))
                self._send(200, json.dumps({"results": res}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            elif self.path.startswith("/api/applications/status"):
                job_id = str(data.get("job_id") or "")
                status = str(data.get("status") or "")
                if not job_id or not status:
                    self._send(400, json.dumps({"error": "缺少 job_id 或 status"}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
                    return
                store.set_application_status(job_id, status, data.get("note"))
                self._send(200, json.dumps({"ok": True, "job_id": job_id, "status": status}, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f"offerradar 面板：http://{host}:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
