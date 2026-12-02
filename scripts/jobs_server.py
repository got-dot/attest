# -*- coding: utf-8 -*-
"""本地任务面板（http://127.0.0.1:8765）。样式对齐 sky-client。"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scripts.jobs import discover

PORT = 8765

PAGE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>任务面板</title>
<style>
:root{--bg:#0d1117;--card:#161b22;--line:#242c37;--fg:#e6edf3;--dim:#8b949e;
--ok:#3fb950;--warn:#d29922;--err:#f85149;--accent1:#38bdf8;--accent2:#a78bfa}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--fg)}
body{font:13px/1.45 "Segoe UI","Microsoft YaHei",sans-serif;padding:16px 18px}
header{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:14px}
h1{font-size:14px;font-weight:600;margin:0}
#t{color:var(--dim);font-size:11px}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin-bottom:10px}
.title{font-size:13px;font-weight:600;margin-bottom:4px}
.meta{color:var(--dim);font-size:11px;margin-bottom:10px}
.bar{height:6px;background:#0b0f14;border-radius:4px;overflow:hidden}
.fill{height:100%;background:linear-gradient(90deg,var(--accent1),var(--accent2));width:0;transition:width .4s}
.row{display:flex;justify-content:space-between;margin-top:7px;font-size:12px}
.eta{color:var(--warn)}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--ok);margin-right:6px;box-shadow:0 0 6px rgba(63,185,80,.6)}
.cmd{color:#5b6472;font-size:11px;margin-top:8px;word-break:break-all}
.empty{color:var(--dim);text-align:center;padding:28px}
</style></head><body>
<header><h1>后台任务面板</h1><div id="t">加载中…</div></header>
<div id="m"></div>
<script>
function fmt(s){if(s==null)return '—';s=Math.max(0,Math.round(s));const h=(s/3600|0),m=((s%3600)/60|0),x=s%60;
  return h?`${h}小时${m}分`:(m?`${m}分${x}秒`:`${x}秒`)}
async function tick(){
  try{
    const d=await (await fetch('/api/jobs?ts='+Date.now())).json();
    document.getElementById('t').textContent='更新于 '+d.generated+' · 3 秒刷新';
    const m=document.getElementById('m');
    if(!d.jobs.length){m.innerHTML='<div class="empty">当前没有正在运行的任务</div>';return}
    m.innerHTML=d.jobs.map(j=>{
      const p=j.progress,pct=p?Math.min(100,Math.round(p.done/p.total*100)):0;
      return `<div class="card">
        <div class="title"><span class="dot"></span>${j.title}</div>
        <div class="meta">PID ${j.pid} · 已运行 ${fmt(j.elapsed)} · 内存 ${j.memory_mb} MB</div>
        <div class="bar"><div class="fill" style="width:${pct}%"></div></div>
        <div class="row"><span>${p?p.done+' / '+p.total+' '+p.unit:'进度未知'}</span>
        <span class="eta">剩余 ${p?fmt(p.eta_seconds):'—'}</span></div>
        <div class="cmd">${j.cmd.replace(/</g,'&lt;')}</div></div>`}).join('');
  }catch(e){document.getElementById('t').textContent='连接失败：'+e}
}
tick();setInterval(tick,3000);
</script></body></html>
"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/api/jobs"):
            body = json.dumps(discover(), ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        else:
            body = PAGE.encode("utf-8")
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print("http://127.0.0.1:%d" % PORT)
    srv.serve_forever()


if __name__ == "__main__":
    main()
