#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
akashic 面板：一份 HTML，两种模式。

    python panel.py report   生成自包含 HTML（离线可看，可发给别人）
    python panel.py serve    起本地服务（页面自动切到在线模式，能改排除清单）

在线模式会把改动写回真实的 .akashicignore，静态模式只读。
"""

import argparse
import datetime
import json
import os
import re
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import akashic  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def reveal_in_explorer(path):
    """在系统文件管理器里定位并选中这个文件。只接受笔记目录内的真实文件。"""
    import subprocess
    path = os.path.abspath(path)
    if sys.platform.startswith("win"):
        subprocess.Popen(["explorer", "/select," + path])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


def raw_rules(notes):
    """返回清单文件的原始行（路径类 / 会话类分开），供界面显示与精确删除。"""
    p = os.path.join(notes, akashic.IGNORE_FILE)
    paths, sids = [], []
    if not os.path.exists(p):
        return paths, sids
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            raw = line.rstrip("\n").rstrip("\r")
            body = raw.lstrip("\ufeff")
            if "#" in body:
                body = body.split("#", 1)[0]
            body = body.strip()
            if not body:
                continue
            if body.lower().startswith("sid:"):
                sids.append(body[4:])
            else:
                paths.append(body)
    return paths, sids


def _read_flow_tail(path, limit=8):
    """取流水文件最后几条记录，只要标题和时间"""
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    for line in reversed(lines):
        m = re.match(r"^## (\d{1,2}:\d{2})\s*·\s*(.+)$", line.strip())
        if m:
            out.append({"ts": m.group(1), "title": m.group(2)[:60]})
            if len(out) >= limit:
                break
    return out


def build_state(notes, sessions_dir=None):
    path_rules, sid_rules = akashic.load_ignore(notes)

    notes_list = []
    for name in sorted(os.listdir(notes), reverse=True):
        if not name.endswith(".md") or name.startswith("_"):
            continue
        if name in ("INDEX.md", akashic.IDEA_VIEW):
            continue
        p = os.path.join(notes, name)
        if akashic.is_ignored_path(p, path_rules):
            continue
        info = akashic.read_front_matter(p)
        notes_list.append({
            "file": name,
            "title": info["标题"] or name[:-3],
            "value": info["一句话"],
            "date": info["日期"] or (re.match(r"(\d{4}-\d{2}-\d{2})", name).group(1)
                                     if re.match(r"(\d{4}-\d{2}-\d{2})", name) else ""),
        })

    raw_paths, raw_sids = raw_rules(notes)

    ideas = akashic._load_ideas(notes)
    flow_dir = os.path.join(notes, akashic.FLOW)
    flow_files = [f for f in os.listdir(flow_dir) if f.endswith(".md")] if os.path.isdir(flow_dir) else []

    recent = []
    for fn in flow_files:
        recent += _read_flow_tail(os.path.join(flow_dir, fn), 3)
    recent.sort(key=lambda x: x["ts"], reverse=True)
    recent = recent[:10]

    sessions, gap = [], 0
    if sessions_dir and os.path.isdir(os.path.expanduser(sessions_dir)):
        root = os.path.expanduser(sessions_dir)
        parsed_all = []
        for p in akashic.iter_session_files(root):
            parsed = akashic.parse_session(p)
            if not parsed or not parsed["turns"]:
                continue
            parsed_all.append(parsed)
        # 每个会话的轮数，用来判断分叉继承了多少
        turn_map = {}
        for parsed in parsed_all:
            sid_key = re.sub(r"^session-", "", str(parsed["meta"].get("id") or ""))
            turn_map[sid_key] = len(parsed["turns"])

        for parsed in parsed_all:
            meta = parsed["meta"]
            sid = re.sub(r"^session-", "", str(meta.get("id") or ""))
            if str(meta.get("origin", "")).lower() == "subagent":
                continue
            parent = str(meta.get("parentSession") or "").replace("session-", "")
            expected = len(parsed["turns"])
            if parent and parent in turn_map:
                expected = max(0, expected - turn_map[parent])
                if expected == 0:
                    continue  # 纯分叉副本，历史记在父会话里
            sid8 = sid[:8]
            flow = akashic.resolve_flow(flow_dir, sid8)
            have = akashic.count_flow_entries(flow) if flow else 0
            ignored = akashic.is_ignored_sid(meta.get("id"), sid_rules)
            g = max(0, expected - have)
            if not ignored:
                gap += g
            sessions.append({"sid8": sid8, "turns": expected, "have": have,
                             "gap": g, "ignored": ignored})
        sessions.sort(key=lambda s: (-s["gap"], s["sid8"]))

    return {
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "notes": notes,
        "counts": {
            "沉淀": len(notes_list),
            "流水": len(flow_files),
            "想法": len(ideas),
            "缺口": gap,
        },
        "recent": recent,
        "ideas": ideas,
        "notes_list": notes_list[:30],
        "sessions": sessions,
        "ignore": {"paths": raw_paths, "sids": raw_sids},
    }


PAGE = """<!doctype html>
<html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>akashic 面板</title>
<style>
:root{--bg:#12141c;--card:#181b26;--line:#262a38;--fg:#e8eaf0;--dim:#7b8296;--acc:#5b5bd6;--ok:#3fb27f;--warn:#d08b3f}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.6 "Microsoft YaHei UI",-apple-system,"PingFang SC",sans-serif}
.wrap{max-width:1080px;margin:0 auto;padding:28px 22px 60px}
header{display:flex;align-items:baseline;gap:12px;margin-bottom:22px}
h1{font-size:20px;margin:0;letter-spacing:.5px}
.sub{color:var(--dim);font-size:12px}
.live{margin-left:auto;font-size:12px;padding:3px 9px;border-radius:20px;border:1px solid var(--line)}
.live.on{color:var(--ok);border-color:#274a3a}
.live.off{color:var(--dim)}
.grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:22px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.stat b{display:block;font-size:26px;font-weight:600;line-height:1.2}
.stat span{color:var(--dim);font-size:12px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:14px}
.card h2{font-size:13px;color:var(--dim);margin:0 0 12px;font-weight:600;letter-spacing:.4px}
.row{display:flex;gap:10px;padding:7px 0;border-bottom:1px dashed rgba(255,255,255,.05);align-items:flex-start}
.row:last-child{border-bottom:none}
.t{color:var(--dim);font-family:Consolas,monospace;font-size:12px;min-width:44px}
.tag{font-size:11px;color:var(--acc);border:1px solid #33336b;border-radius:4px;padding:0 6px;margin-left:6px}
.st{font-size:11px;padding:0 6px;border-radius:4px;background:#22262f;color:var(--dim)}
.st.排期{background:#2b2b52;color:#a9a9ff}.st.完成{background:#22392f;color:#79d3a6}
.mono{font-family:Consolas,monospace;font-size:12px}
.empty{color:var(--dim);font-size:13px;padding:10px 0}
.clickable{cursor:pointer;border-radius:6px;margin:0 -6px;padding-left:6px;padding-right:6px}
.clickable:hover{background:rgba(91,91,214,.12)}
.clue{color:var(--dim);font-size:11px;margin-left:8px;font-weight:400}
input,button{font:inherit;color:var(--fg);background:#0f1118;border:1px solid var(--line);border-radius:7px;padding:7px 10px}
input{flex:1}
button{cursor:pointer;padding:7px 12px}
button:hover{border-color:var(--acc)}
button:disabled{opacity:.45;cursor:not-allowed}
.del{color:var(--dim);border-color:transparent;padding:2px 8px}
.del:hover{color:#ff8a8a;border-color:#5a2b2b}
.li{display:flex;align-items:center;gap:8px;padding:6px 0;border-bottom:1px dashed rgba(255,255,255,.05)}
.li .k{flex:1;font-family:Consolas,monospace;font-size:12px;word-break:break-all}
.warnbox{color:var(--warn);font-size:12px;margin-top:10px}
@media(max-width:820px){.cols{grid-template-columns:1fr}.grid{grid-template-columns:repeat(2,1fr)}}
</style></head><body><div class="wrap">
<header>
  <h1>akashic</h1>
  <span class="sub" id="gen"></span>
  <span class="live off" id="mode">静态快照</span>
</header>

<div class="grid" id="stats"></div>

<div class="cols">
  <div>
    <div class="card"><h2>最近活动</h2><div id="recent"></div></div>
    <div class="card"><h2>想法</h2><div id="ideas"></div></div>
  </div>
  <div>
    <div class="card"><h2>最近沉淀<span class="clue" id="notehint"></span></h2><div id="notes"></div></div>
    <div class="card"><h2>会话 · 对账</h2><div id="sessions"></div></div>
  </div>
</div>

<div class="card">
  <h2>排除清单 · 阿卡夏不读也不写的东西</h2>
  <div id="ignpath"></div>
  <div id="ignsid" style="margin-top:12px"></div>
  <div class="row" style="margin-top:12px;border:none">
    <input id="newrule" placeholder="加一条：D:/work/客户/**   或   sid:2c6fd5b0">
    <button id="addbtn">添加</button>
  </div>
  <div class="warnbox" id="ignhint"></div>
</div>

</div>
<script>
const EMBEDDED = __DATA__;
const LIVE = __LIVE__;
let state = EMBEDDED;

const $ = id => document.getElementById(id);
const esc = s => (s ?? '').toString().replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));

function render() {
  $('gen').textContent = state.generated;
  const m = $('mode');
  m.textContent = LIVE ? '在线 · 可修改' : '静态快照';
  m.className = 'live ' + (LIVE ? 'on' : 'off');

  const c = state.counts || {};
  $('stats').innerHTML = ['沉淀','流水','想法','缺口'].map(k =>
    `<div class="stat"><b>${c[k] ?? 0}</b><span>${k}</span></div>`).join('');

  $('recent').innerHTML = (state.recent || []).length
    ? state.recent.map(r => `<div class="row"><span class="t">${r.ts}</span><span>${esc(r.title)}</span></div>`).join('')
    : '<div class="empty">还没有流水</div>';

  $('ideas').innerHTML = (state.ideas || []).length
    ? state.ideas.slice(-12).reverse().map(i => {
        const tags = (i.tags || []).map(t => `<span class="tag">#${esc(t)}</span>`).join('');
        return `<div class="row"><span class="st ${i.status}">${i.status}</span><span>${esc(i.text)}${tags}</span></div>`;
      }).join('')
    : '<div class="empty">想法库是空的</div>';

  $('notes').innerHTML = (state.notes_list || []).length
    ? state.notes_list.slice(0, 12).map(n =>
        `<div class="row ${LIVE ? 'clickable' : ''}" ${LIVE ? `onclick="reveal('${esc(n.file)}')"` : ''}><span class="t">${esc((n.date||'').slice(5)) || '—'}</span><span>${esc(n.title)}<br><span class="sub">${esc(n.value)}</span></span></div>`).join('')
    : '<div class="empty">还没有沉淀</div>';

  const ss = (state.sessions || []).filter(s => !s.ignored).slice(0, 10);
  $('sessions').innerHTML = ss.length
    ? ss.map(s => `<div class="row"><span class="mono">${s.sid8}</span>
        <span>${s.turns} 轮 · 已记 ${s.have}${s.gap > 0 ? ` · <span style="color:var(--warn)">缺 ${s.gap}</span>` : ''}</span>
        ${LIVE ? `<button class="del" onclick="addRule('sid:${s.sid8}')">排除</button>` : ''}</div>`).join('')
    : '<div class="empty">没给 --sessions，或没有会话</div>';

  const paths = (state.ignore && state.ignore.paths) || [];
  const sids = (state.ignore && state.ignore.sids) || [];
  $('ignpath').innerHTML = paths.length
    ? paths.map(r => `<div class="li"><span class="k">${esc(r)}</span>${LIVE ? `<button class="del" onclick="delRule('${esc(r)}')">移除</button>` : ''}</div>`).join('')
    : '<div class="empty">没有路径规则</div>';
  $('ignsid').innerHTML = sids.length
    ? sids.map(r => `<div class="li"><span class="k">sid:${esc(r)}</span>${LIVE ? `<button class="del" onclick="delRule('sid:${esc(r)}')">移除</button>` : ''}</div>`).join('')
    : '<div class="empty">没有会话规则</div>';

  $('notehint').textContent = LIVE ? '点一条 → 在文件夹里定位' : '';
  $('ignhint').textContent = LIVE ? '改动会立刻写进 .akashicignore' : '静态模式只读；用 akashic.py serve 打开才能修改';
  $('addbtn').disabled = !LIVE;
  $('newrule').disabled = !LIVE;
}

async function api(path, body) {
  const r = await fetch(path, {method: 'POST', headers: {'content-type': 'application/json'},
                               body: JSON.stringify(body)});
  const j = await r.json();
  if (!r.ok) { alert(j.error || '失败'); return; }
  state = j.state; render();
}

async function reveal(file) {
  if (!LIVE) return;
  try {
    const r = await fetch('/api/reveal', {method: 'POST', headers: {'content-type': 'application/json'},
                                          body: JSON.stringify({file})});
    const j = await r.json();
    if (!r.ok) alert(j.error || '打不开');
  } catch (e) { alert('打不开：' + e); }
}
function addRule(rule) { if (LIVE) api('/api/ignore/add', {rule}); }
function delRule(rule) { if (LIVE) api('/api/ignore/remove', {rule}); }

if (LIVE) {
  $('addbtn').onclick = () => {
    const v = $('newrule').value.trim();
    if (v) { $('newrule').value = ''; addRule(v); }
  };
  $('newrule').onkeydown = e => { if (e.key === 'Enter') $('addbtn').click(); };
  setInterval(async () => {
    try { const r = await fetch('/api/state'); state = await r.json(); render(); } catch (e) {}
  }, 5000);
}
render();
</script></body></html>
"""


def render(state, live):
    # 用 replace 而不是 format：模板里有大量 CSS 花括号
    return (PAGE.replace("__DATA__", json.dumps(state, ensure_ascii=False))
                .replace("__LIVE__", "true" if live else "false"))


def cmd_report(args):
    notes = os.path.abspath(getattr(args, "notes_dir", None) or args.dir or akashic.DEFAULT_DIR)
    state = build_state(notes, args.sessions)
    out = os.path.abspath(args.out or os.path.join(os.getcwd(), "akashic-report.html"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(render(state, live=False))
    print("已生成：{}（{:.0f} KB）".format(out, os.path.getsize(out) / 1024))
    print("双击打开即可；想能修改排除清单，用 akashic.py serve")
    return 0


def cmd_serve(args):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    notes = os.path.abspath(getattr(args, "notes_dir", None) or args.dir or akashic.DEFAULT_DIR)
    port = args.port

    def snapshot():
        return build_state(notes, args.sessions)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, code, body, ctype="application/json; charset=utf-8"):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.startswith("/api/state"):
                self._send(200, json.dumps(snapshot(), ensure_ascii=False))
                return
            self._send(200, render(snapshot(), live=True), "text/html; charset=utf-8")

        def do_POST(self):
            n = int(self.headers.get("content-length") or 0)
            try:
                payload = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                self._send(400, json.dumps({"error": "坏的 JSON"}, ensure_ascii=False))
                return
            rule = (payload.get("rule") or "").strip()
            ign = os.path.join(notes, akashic.IGNORE_FILE)
            try:
                if self.path == "/api/ignore/add":
                    if not rule:
                        raise ValueError("规则为空")
                    path_rules, sid_rules = akashic.load_ignore(notes)
                    exists = (rule[4:] in sid_rules) if rule.lower().startswith("sid:") else \
                             any(r == os.path.abspath(rule).replace("\\\\", "/") for r, _ in path_rules)
                    if not exists:
                        with open(ign, "a", encoding="utf-8") as f:
                            f.write(rule + "\n")
                elif self.path == "/api/ignore/remove":
                    if not os.path.exists(ign):
                        raise ValueError("没有清单文件")
                    keep = []
                    with open(ign, encoding="utf-8") as f:
                        for line in f:
                            if line.split("#", 1)[0].strip() == rule:
                                continue
                            keep.append(line)
                    with open(ign, "w", encoding="utf-8") as f:
                        f.writelines(keep)
                elif self.path == "/api/reveal":
                    rel = (payload.get("file") or "").strip()
                    target = os.path.abspath(os.path.join(notes, os.path.basename(rel)))
                    if not rel or not os.path.exists(target):
                        raise ValueError("文件不存在：%s" % rel)
                    if not target.replace("\\", "/").startswith(notes.replace("\\", "/")):
                        raise ValueError("只能定位笔记目录内的文件")
                    reveal_in_explorer(target)
                    self._send(200, json.dumps({"ok": True}, ensure_ascii=False))
                    return
                else:
                    self._send(404, json.dumps({"error": "no route"}, ensure_ascii=False))
                    return
                self._send(200, json.dumps({"ok": True, "state": snapshot()}, ensure_ascii=False))
            except Exception as exc:  # noqa: BLE001
                self._send(400, json.dumps({"error": str(exc)}, ensure_ascii=False))

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:{}/".format(port)
    print("面板已启动：{}".format(url))
    print("只监听本机回环地址；Ctrl+C 结束。")
    if args.open:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="panel", description="akashic 图形面板")
    ap.add_argument("--dir", dest="dir", help="笔记目录")
    ap.add_argument("--notes", dest="notes_dir", help="笔记目录（同 --dir）")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("report", help="生成自包含 HTML（离线可看）")
    p.add_argument("--out", help="输出路径，默认 ./akashic-report.html")
    p.add_argument("--sessions", help="会话日志目录（可选，用于对账区块）")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("serve", help="起本地服务（可在线修改）")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--open", action="store_true", help="启动后自动打开浏览器")
    p.add_argument("--sessions", help="会话日志目录（可选）")
    p.set_defaults(func=cmd_serve)

    args = ap.parse_args()
    if not getattr(args, "func", None):
        ap.print_help()
        return 0
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
