#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
akashic · 单文件零依赖的命令行工具

四个命令：
    python akashic.py init            建目录、写索引、打印接入说明
    python akashic.py log "做了什么"   往当前会话的流水里追加一条（也可从 stdin 读）
    python akashic.py scan            找出自上次扫描后新增/改动的文件
    python akashic.py index           重建 INDEX.md

设计原则：
- 只操作本地文件，不联网、不上传、不装依赖
- 任何时候中断都不损坏已有数据
- 认环境变量 AKASHIC_DIR 作为笔记目录，默认 ./session-notes
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DEFAULT_DIR = os.environ.get("AKASHIC_DIR") or os.path.join(os.getcwd(), "session-notes")
FLOW = "_流水"
META = ".akashic"
STATE = os.path.join(META, "scan-state.json")
# 流水文件名的会话号长度。log 和 reconcile 必须用同一个值，
# 否则会「按 12 位写、按 8 位找」，所有流水都认不出来（见 issue #1）。
SID_LEN = 8

INDEX_HEADER = """# 会话沉淀索引

> 每写一份沉淀文件，在下面加一行。新会话先读这里。
> 格式：`- 日期 · 标题 · 一句话价值 · 文件`

"""


def now():
    return datetime.datetime.now()


def ensure_layout(root):
    for sub in (FLOW, META):
        os.makedirs(os.path.join(root, sub), exist_ok=True)
    index = os.path.join(root, "INDEX.md")
    if not os.path.exists(index):
        with open(index, "w", encoding="utf-8") as f:
            f.write(INDEX_HEADER)


def session_name(explicit=None):
    """会话标识：优先环境变量，其次当天日期。长度统一用 SID_LEN，别在别处再截。"""
    for key in ("SESSION_ID", "DSH_SESSION_ID", "CLAUDE_SESSION_ID", "TERM_SESSION_ID"):
        v = os.environ.get(key)
        if v:
            v = re.sub(r"^session-", "", v)
            return re.sub(r"[^A-Za-z0-9_-]", "", v)[:SID_LEN] or "session"
    return explicit or now().strftime("%Y%m%d")


def resolve_flow(flow_dir, sid_key):
    """找到某个会话对应的流水文件。

    先精确匹配，再按前缀找——这样既兼容历史上用别的长度命名的文件，
    也不会因为改了截断长度就把旧流水认不出来。
    """
    if not os.path.isdir(flow_dir):
        return None
    exact = os.path.join(flow_dir, sid_key + ".md")
    if os.path.exists(exact):
        return exact
    try:
        for fn in sorted(os.listdir(flow_dir)):
            if fn.endswith(".md") and fn[:-3].startswith(sid_key):
                return os.path.join(flow_dir, fn)
    except OSError:
        pass
    return None


# ------------------------------------------------------------------ ignore
# 「阿卡夏不能读的内容清单」。格式学 .gitignore：
#   绝对路径 / 相对笔记目录的路径 / 目录加 ** / 会话号用 sid: 前缀
# 出口（发给外部服务）必须 fail-closed：命中就中止，不是警告。

IGNORE_FILE = ".akashicignore"


def _norm(p):
    return os.path.abspath(p).replace("\\", "/").rstrip("/")


def _rule_to_regex(pattern):
    """把 glob 转正则：** → 任意层，* → 单层内任意，? → 单字符"""
    out, i = [], 0
    pattern = pattern.replace("\\", "/")
    while i < len(pattern):
        c = pattern[i]
        if c == "*":
            if pattern[i:i + 2] == "**":
                out.append(".*")
                i += 2
                continue
            out.append("[^/]*")
            i += 1
            continue
        if c == "?":
            out.append("[^/]")
            i += 1
            continue
        out.append(re.escape(c))
        i += 1
    return re.compile("^" + "".join(out) + "$")


def load_ignore(root):
    """返回 (path_rules, sid_rules)。path_rules 里是 (原文, 正则)"""
    p = os.path.join(root, IGNORE_FILE)
    path_rules, sid_rules = [], []
    if not os.path.exists(p):
        return path_rules, sid_rules
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.lstrip("\ufeff").split("#", 1)[0].strip()
            if not line:
                continue
            if line.lower().startswith("sid:"):
                sid_rules.append(re.sub(r"^session-", "", line[4:].strip()))
                continue
            if line.endswith("/"):
                line = line.rstrip("/") + "/**"
            if not os.path.isabs(line.replace("/", os.sep)):
                line = _norm(os.path.join(root, line))
            else:
                line = line.replace("\\", "/")
            path_rules.append((line, _rule_to_regex(line)))
    return path_rules, sid_rules


def is_ignored_path(path, rules):
    if not rules:
        return False
    target = _norm(path)
    for _raw, rx in rules:
        if rx.match(target):
            return True
    return False


def is_ignored_sid(sid, sid_rules):
    if not sid_rules:
        return False
    s = re.sub(r"^session-", "", str(sid))
    return any(s == r.rstrip("*") or s.startswith(r.rstrip("*")) for r in sid_rules)


def cmd_ignore(args):
    root = os.path.abspath(getattr(args, "notes_dir", None) or args.dir or DEFAULT_DIR)
    os.makedirs(root, exist_ok=True)
    path_rules, sid_rules = load_ignore(root)
    p = os.path.join(root, IGNORE_FILE)

    if args.add:
        line = args.add.strip()
        with open(p, "a", encoding="utf-8") as f:
            if os.path.getsize(p) == 0 if os.path.exists(p) else True:
                f.write("# 阿卡夏不读不写的内容清单（格式学 .gitignore）\n"
                        "# 绝对路径 / 相对本目录的路径 / 目录加 ** / 会话号用 sid:\n")
            f.write(line + "\n")
        print("已加入：{}".format(line))
        return 0

    if not path_rules and not sid_rules:
        print("清单是空的：{}".format(p))
        print("加一条：akashic.py ignore --add \"D:/work/客户项目/**\"")
        print("        akashic.py ignore --add \"sid:2c6fd5b0\"")
        return 0

    print("清单：{}\n".format(p))
    if path_rules:
        print("路径规则：")
        for raw, _rx in path_rules:
            print("  {}".format(raw))
    if sid_rules:
        print("会话规则：")
        for s in sid_rules:
            print("  sid:{}".format(s))
    print("\n生效范围：scan / index / assets / reconcile / log / idea 全部跳过；")
    print("agnes_feed 在发送前拦截（fail-closed）。")
    return 0


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_front_matter(path):
    """读文件开头的 --- 块，取 标题 / 一句话 / 日期；没有就用文件名"""
    info = {"标题": "", "一句话": "", "日期": ""}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = f.read(2000)
    except OSError:
        return info
    head = head.lstrip("\ufeff")          # 去掉 BOM，Windows 下常见
    head = head.replace("\r\n", "\n")     # 统一换行
    if not head.startswith("---"):
        return info
    end = head.find("\n---", 3)
    block = head[3:end] if end > 0 else ""
    for line in block.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            k, v = k.strip(), v.strip()
            if k in info:
                info[k] = v
    return info


def cmd_init(args):
    root = os.path.abspath(args.dir or DEFAULT_DIR)
    ensure_layout(root)
    print("已建好：{}".format(root))
    print("  INDEX.md        索引")
    print("  {}/      每轮流水的目录".format(FLOW))
    print("  {}/        扫描状态".format(META))
    print("""
下一步（三选一）：

1. 懒人模式：把 templates/提示词-会话沉淀.md 的内容贴进 AI 对话
2. 半自动：把 templates/AGENTS-片段.md 追加到项目的 AGENTS.md
3. 命令行：
     python akashic.py log "做了 X，结论是 Y"
     python akashic.py scan
     python akashic.py index
""")


def cmd_log(args):
    root = os.path.abspath(args.dir or DEFAULT_DIR)
    ensure_layout(root)
    text = args.text
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read()
    text = (text or "").strip()
    if not text:
        print("没内容可记：给我一句话，或者从 stdin 管道传入。")
        return 2

    sid = session_name(args.session)
    flow_dir = os.path.join(root, FLOW)
    # 已有流水（不管历史上是几位命名）就续写它，别另起一个新文件把历史劈成两半
    path = resolve_flow(flow_dir, sid) or os.path.join(flow_dir, sid + ".md")
    _rules, _ = load_ignore(root)
    if is_ignored_path(path, _rules):
        print("这个位置在排除清单里，拒绝写入：{}".format(path))
        return 3
    stamp = now().strftime("%H:%M")
    first, _, rest = text.partition("\n")
    lines = ["", "## {} · {}".format(stamp, first.strip())]
    if rest.strip():
        for ln in rest.strip().splitlines():
            lines.append(ln if ln.startswith("-") else "- " + ln)
    else:
        # 单句输入：补上规范里的「做了什么」前缀
        lines.append("- 做了什么：{}".format(first.strip()))

    new_file = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        if new_file:
            f.write("# 会话流水 · {}\n\n- 起始：{}\n- 目录：{}\n".format(
                sid, now().strftime("%Y-%m-%d %H:%M"), root))
        f.write("\n".join(lines) + "\n")
    print("已追加到 {}".format(path))


def cmd_scan(args):
    root = os.path.abspath(args.dir or DEFAULT_DIR)
    ensure_layout(root)
    state_path = os.path.join(root, STATE)
    state = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, json.JSONDecodeError):
            state = {}

    files = []
    for name in sorted(os.listdir(root)):
        if name.endswith(".md") and not name.startswith("_") and name != "INDEX.md":
            files.append(os.path.join(root, name))
    flow_dir = os.path.join(root, FLOW)
    if os.path.isdir(flow_dir):
        for name in sorted(os.listdir(flow_dir)):
            if name.endswith(".md"):
                files.append(os.path.join(flow_dir, name))

    _prules, _ = load_ignore(root)
    files = [f for f in files if not is_ignored_path(f, _prules)]

    changed = []
    for p in files:
        try:
            digest = sha256(p)
        except OSError:
            continue
        if state.get(os.path.abspath(p)) != digest:
            changed.append({"path": os.path.abspath(p), "sha256": digest,
                            "bytes": os.path.getsize(p)})

    print("笔记目录: {}".format(root))
    print("  md 文件   : {}".format(len(files)))
    print("  有变化    : {}".format(len(changed)))
    if args.verbose:
        for c in changed:
            print("   {:>7.1f} KB  {}".format(c["bytes"] / 1024, os.path.basename(c["path"])))
    if not changed:
        print("\n没有新内容。")
        return 0

    if args.out:
        outdir = os.path.abspath(args.out)
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"generated": now().strftime("%Y-%m-%d %H:%M:%S"),
                       "count": len(changed), "inputs": changed}, f,
                      ensure_ascii=False, indent=2)
        with open(os.path.join(outdir, "files.txt"), "w", encoding="utf-8") as f:
            for c in changed:
                f.write(c["path"] + "\n")
        print("\n已写出清单: {}".format(outdir))

    if not args.dry_run:
        for c in changed:
            state[c["path"]] = c["sha256"]
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    return 0


def cmd_index(args):
    root = os.path.abspath(args.dir or DEFAULT_DIR)
    ensure_layout(root)
    _irules, _ = load_ignore(root)
    rows = []
    for name in sorted(os.listdir(root)):
        if not name.endswith(".md") or name.startswith("_") or name in ("INDEX.md", IDEA_VIEW):
            continue
        p = os.path.join(root, name)
        if is_ignored_path(p, _irules):
            continue
        info = read_front_matter(p)
        m = re.match(r"(\d{4}-\d{2}-\d{2})", name)
        rows.append({
            "date": info["日期"] or (m.group(1) if m else ""),
            "title": info["标题"] or name[:-3],
            "value": info["一句话"],
            "file": name,
        })
    rows.sort(key=lambda r: (r["date"], r["file"]))

    out = [INDEX_HEADER]
    if not rows:
        out.append("（还没有沉淀文件）\n")
    for r in rows:
        out.append("- {} · {} · {} · [{}]({})".format(
            r["date"] or "—", r["title"], r["value"] or "—", r["file"], r["file"]))
    out.append("")
    with open(os.path.join(root, "INDEX.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))
    print("INDEX.md 已重建，收录 {} 份。".format(len(rows)))
    return 0


# ------------------------------------------------------------------ assets
# 判据：生产端贵在时间和 token，消费端只要复制一个文件。
# 工具只管"找出候选"，值不值得留下仍然靠人。

ASSET_KINDS = {
    ".geojson": "地理数据", ".json": "结构化数据", ".jsonl": "语料/记录",
    ".csv": "表格", ".tsv": "表格", ".svg": "矢量图形",
    ".png": "图片", ".jpg": "图片", ".webp": "图片", ".gif": "图片",
    ".webm": "视频/动画", ".mp4": "视频/动画", ".apng": "视频/动画",
    ".ttf": "字体", ".otf": "字体", ".woff2": "字体",
    ".md": "长文/文档",
}
SKIP_DIRS = {"node_modules", ".git", "dist", "build", "__pycache__", ".venv", "venv",
             ".next", "target", "vendor", ".cache", "_raw", "_digests", "_pending"}
SKIP_NAMES = {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock",
              "Cargo.lock", "composer.lock", "package.json", "tsconfig.json"}


def count_entries(path, ext):
    """只对能安全逐行读的格式数条目，绝不整份读大 JSON"""
    if ext not in (".jsonl", ".csv", ".tsv"):
        return None
    n = 0
    try:
        with open(path, "rb") as f:
            for _ in f:
                n += 1
    except OSError:
        return None
    return n


def cmd_assets(args):
    root = os.path.abspath(getattr(args, "assets_dir", None) or args.dir or ".")
    if not os.path.isdir(root):
        print("目录不存在：{}".format(root))
        return 2
    min_bytes = int(args.min_kb * 1024)
    # 图片/视频/字体单独设更高门槛：普通截图和缩略图不算资产，
    # 成堆的同类素材交给「素材集」那条规则去发现。
    floor = {"图片": 2 * 1048576, "视频/动画": 5 * 1048576, "字体": 524288}

    found = []
    dir_media = {}

    _arules, _ = load_ignore(root)
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS and not d.startswith(".")
                  and not is_ignored_path(os.path.join(dp, d), _arules)]
        if dp[len(root):].count(os.sep) > args.depth:
            dns[:] = []
        for fn in fns:
            if fn in SKIP_NAMES:
                continue
            ext = os.path.splitext(fn)[1].lower()
            kind = ASSET_KINDS.get(ext)
            if not kind:
                continue
            p = os.path.join(dp, fn)
            if is_ignored_path(p, _arules):
                continue
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            if kind in ("图片", "视频/动画", "字体"):
                dir_media[dp] = dir_media.get(dp, 0) + 1
            if size < max(min_bytes, floor.get(kind, 0)):
                continue
            found.append({"path": p, "size": size, "kind": kind,
                          "entries": count_entries(p, ext)})

    for dp, n in sorted(dir_media.items(), key=lambda kv: -kv[1]):
        if n >= args.min_media:
            total = 0
            try:
                for fn in os.listdir(dp):
                    fp = os.path.join(dp, fn)
                    if os.path.isfile(fp):
                        total += os.path.getsize(fp)
            except OSError:
                pass
            found.append({"path": dp, "size": total, "kind": "素材集",
                          "entries": n, "isdir": True})

    found.sort(key=lambda x: -x["size"])
    found = found[:args.top]

    if not found:
        print("没有找到明显的大块资产（阈值 {} KB）。".format(args.min_kb))
        return 0

    total = sum(x["size"] for x in found)
    print("扫描：{}\n阈值：{} KB 以上（视频/字体/素材集不限）\n".format(root, args.min_kb))
    print("{:>8}  {:<10} {:>8}  {}".format("体积", "类型", "规模", "路径"))
    print("-" * 104)
    for x in found:
        scale = "{} 个".format(x["entries"]) if x.get("isdir") else (
            "{} 行".format(x["entries"]) if x["entries"] is not None else "")
        print("{:>7.1f}M  {:<10} {:>8}  {}".format(
            x["size"] / 1048576, x["kind"], scale, x["path"]))

    print("\n共 {} 项，合计 {:.1f} MB".format(len(found), total / 1048576))
    print("\n下一步（人工判断，工具不替你做）：")
    print("  1. 它是数据/内容，而不是逻辑？")
    print("  2. 重做一遍要花 10 次以上对话或人工？")
    print("  3. 换个项目还能直接用？")
    print("  三条都「是」→ 单独存一份，记进资产清单。")

    if args.out:
        lines = ["# 资产候选（{} 扫描）".format(now().strftime("%Y-%m-%d %H:%M")), "",
                 "> 只是候选。值不值得留，按三条判据人工判断。", "",
                 "| 体积 | 类型 | 规模 | 路径 |", "|---|---|---|---|"]
        for x in found:
            scale = "{} 个".format(x["entries"]) if x.get("isdir") else (
                "{} 行".format(x["entries"]) if x["entries"] is not None else "—")
            lines.append("| {:.1f} MB | {} | {} | `{}` |".format(
                x["size"] / 1048576, x["kind"], scale, x["path"]))
        lines += ["", "## 判据", "",
                  "1. 是数据/内容而不是逻辑",
                  "2. 重做要花 10 次以上对话或人工",
                  "3. 换个项目还能用", ""]
        with open(os.path.abspath(args.out), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        print("\n清单已写出：{}".format(os.path.abspath(args.out)))
    return 0


# ------------------------------------------------------------------ reconcile
# 「每次都记账」不能只靠自觉。这里拿会话日志当真相源，对账 + 补齐。
# 跨平台：不写死任何路径，会话目录用参数传；没有 zstd 库就跳过压缩文件。

SYNTHETIC = ("the approval policy changed", "<system-reminder>", "<current_runtime",
             "current runtime context", "<environment_context>", "<user_info>")


def iter_session_files(root):
    """找出所有会话记录文件"""
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith(".")]
        for fn in fns:
            if fn.endswith(".jsonl") or fn.endswith(".jsonl.zstd"):
                out.append(os.path.join(dp, fn))
    return sorted(out)


def read_session_lines(path):
    """返回文本行；压缩文件需要 pyzstd/zstandard，没有就返回 None"""
    if path.endswith(".zstd"):
        try:
            import pyzstd  # type: ignore
            with open(path, "rb") as f:
                data = pyzstd.decompress(f.read())
            return data.decode("utf-8", "replace").splitlines()
        except ImportError:
            pass
        try:
            import zstandard  # type: ignore
            with open(path, "rb") as f:
                dctx = zstandard.ZstdDecompressor()
                return dctx.stream_reader(f).read().decode("utf-8", "replace").splitlines()
        except Exception:
            return None
        except ImportError:
            return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def flatten(content):
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, str):
                parts.append(c)
            elif isinstance(c, dict):
                if c.get("type") == "reasoning":
                    continue
                for k in ("text", "content", "value"):
                    v = c.get(k)
                    if isinstance(v, str):
                        parts.append(v)
                        break
        return "\n".join(parts)
    if isinstance(content, dict):
        if "content" in content:
            return flatten(content["content"])
        return content.get("text") or ""
    return ""


def parse_session(path):
    """解析出一轮的列表：[{user, reply}]，以及会话元信息"""
    lines = read_session_lines(path)
    if lines is None:
        return None
    meta, turns, cur = {}, [], None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = ev.get("type", "")
        if t == "session" and not meta:
            meta = ev
            continue
        if t not in ("user/message", "assistant/message"):
            continue
        data = ev.get("data") or ev
        body = flatten(data.get("content") or data.get("message")).strip()
        if not body:
            continue
        low = body.lower()
        if any(low.startswith(s) for s in SYNTHETIC):
            continue
        if t.startswith("user"):
            if cur:
                turns.append(cur)
            cur = {"user": body, "reply": ""}
        elif cur is not None and not cur["reply"]:
            cur["reply"] = body
    if cur:
        turns.append(cur)
    return {"meta": meta, "turns": turns}


def count_flow_entries(path):
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("## "):
                n += 1
    return n


def brief(s, n=70):
    s = " ".join((s or "").split())
    return s[:n] + ("…" if len(s) > n else "")


def cmd_reconcile(args):
    notes = os.path.abspath(getattr(args, "notes_dir", None) or args.dir or DEFAULT_DIR)
    sessions = os.path.expanduser(getattr(args, "sessions", None) or "~/.dsh/sessions")
    if not os.path.isdir(sessions):
        print("会话目录不存在：{}".format(sessions))
        print("用 --sessions 指定它（不同客户端位置不同，如 ~/.claude/projects、~/Library/...）")
        return 2
    ensure_layout(notes)
    flow_dir = os.path.join(notes, FLOW)

    since = None
    if args.since:
        since = datetime.datetime.strptime(args.since, "%Y-%m-%d")

    # 第一遍：记录每个会话的轮数，供第二遍判断"分叉继承了多少"
    _prules, _srules = load_ignore(notes)
    ignored_n = 0
    first_pass = {}
    for p in iter_session_files(sessions):
        parsed = parse_session(p)
        if not parsed:
            continue
        meta = parsed["meta"]
        sid = re.sub(r"^session-", "", str(meta.get("id") or ""))
        if sid:
            first_pass[sid] = {"turns": len(parsed["turns"]),
                               "parent": str(meta.get("parentSession") or "").replace("session-", ""),
                               "origin": str(meta.get("origin") or "")}

    rows, skipped, forks = [], 0, 0
    trivial = 0
    for p in iter_session_files(sessions):
        parsed = parse_session(p)
        if parsed is None:
            skipped += 1
            continue
        # 子代理会话只有一轮，不是"对话"，单独计数不算缺口
        meta = parsed["meta"]
        if str(meta.get("origin", "")).lower() == "subagent":
            trivial += 1
            continue
        turns = parsed["turns"]
        if not turns:
            continue
        if is_ignored_sid(meta.get("id"), _srules):
            ignored_n += 1
            continue
        created = meta.get("createdAt")
        if isinstance(created, (int, float)) and created > 1e11:
            created = datetime.datetime.fromtimestamp(created / 1000)
        elif not isinstance(created, datetime.datetime):
            created = datetime.datetime.fromtimestamp(os.path.getmtime(p))
        if since and created < since:
            continue
        sid = meta.get("id") or os.path.basename(os.path.dirname(p)) or os.path.basename(p)
        sid = re.sub(r"^session-", "", str(sid))
        sid8 = re.sub(r"[^A-Za-z0-9_-]", "", sid)[:8] or "session"

        # 分叉会话：继承父会话的历史，只算自己新增的部分
        parent = str(meta.get("parentSession") or "").replace("session-", "")
        expected = len(turns)
        if parent and parent in first_pass:
            inherited = first_pass[parent]["turns"]
            expected = max(0, expected - inherited)
            if expected == 0:
                forks += 1
                continue

        flow = resolve_flow(flow_dir, sid8) or os.path.join(flow_dir, sid8 + ".md")
        rows.append({"sid8": sid8, "created": created, "turns": turns,
                     "expected": expected, "flow": flow,
                     "have": count_flow_entries(flow)})

    if not rows:
        print("没解析出任何对话（目录 {}）。".format(sessions))
        if skipped:
            print("跳过 {} 个读不了的文件".format(skipped))
        if trivial:
            print("忽略 {} 个子代理会话".format(trivial))
        if forks:
            print("忽略 {} 个分叉副本（历史已记在父会话里）".format(forks))
        return 0

    rows.sort(key=lambda r: r["created"])
    print("会话 {} 个   缺口统计\n".format(len(rows)))
    print("{:<10} {:<17} {:>5} {:>5} {:>5}  {}".format("会话", "创建", "应写", "实际", "缺口", "状态"))
    print("-" * 70)
    gap_total = 0
    for r in rows:
        gap = r["expected"] - r["have"]
        gap_total += max(gap, 0)
        state = "无流水" if r["have"] == 0 else ("齐" if gap <= 0 else "缺 {} 条".format(gap))
        print("{:<10} {:<17} {:>5} {:>5} {:>5}  {}".format(
            r["sid8"], r["created"].strftime("%Y-%m-%d %H:%M"),
            r["expected"], r["have"], gap, state))
    print("\n合计缺口：{} 条".format(gap_total))
    if ignored_n:
        print("按清单跳过 {} 个会话（不计缺口）".format(ignored_n))
    if skipped:
        print("跳过 {} 个压缩会话（需要 pyzstd：pip install pyzstd）".format(skipped))

    if not args.repair:
        print("\n加 --repair 可把缺口按会话日志补进 _流水/（已写的会话不动，避免和实时写入打架）")
        return 0

    print("\n=== 补齐 ===")
    fixed = 0
    for r in rows:
        gap = r["expected"] - r["have"]
        if gap <= 0:
            continue
        if r["have"] > 0 and not args.force:
            print("  {} 已有 {} 条，跳过（--force 可强补）".format(r["sid8"], r["have"]))
            continue
        missing = r["turns"][r["have"]:]
        lines = []
        for t in missing:
            lines.append("## 自动补齐 · {}".format(brief(t["user"], 40)))
            lines.append("- 做了什么：{}".format(brief(t["user"], 140)))
            lines.append("- 结论/产物：{}".format(brief(t["reply"], 160) or "（该轮无文字回复）"))
            lines.append("- 坑：未记录（本条由日志还原）")
            lines.append("")
        os.makedirs(flow_dir, exist_ok=True)
        head = ""
        if not os.path.exists(r["flow"]):
            head = "# 会话流水 · {}\n\n- 建立：{}\n- 说明：由 reconcile 从会话日志还原\n\n---\n\n".format(
                r["sid8"], now().strftime("%Y-%m-%d %H:%M"))
        with open(r["flow"], "a", encoding="utf-8") as f:
            if head:
                f.write(head)
            f.write("\n".join(lines) + "\n")
        fixed += len(missing)
        print("  {} 补了 {} 条".format(r["sid8"], len(missing)))
    print("\n共补 {} 条。".format(fixed))
    return 0


# ------------------------------------------------------------------ idea
# 想法收件箱：随手丢，别在丢的时候做判断；定期翻的时候才分类。

IDEA_FILE = "_想法.jsonl"
IDEA_VIEW = "想法.md"
STATUSES = ("收件箱", "排期", "完成", "放弃")


def _idea_path(root):
    return os.path.join(root, IDEA_FILE)


def _load_ideas(root):
    p = _idea_path(root)
    out = []
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _save_ideas(root, ideas):
    p = _idea_path(root)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for i in ideas:
            f.write(json.dumps(i, ensure_ascii=False) + "\n")
    os.replace(tmp, p)


def _clusters(ideas, min_size=2):
    """按标签把还没定论的想法聚起来，只是提示，不替人决定合不合并。"""
    buckets = {}
    for i in ideas:
        if i.get("status") in ("完成", "放弃"):
            continue
        tags = i.get("tags") or []
        for t in (tags or ["无标签"]):
            buckets.setdefault(t, []).append(i)
    return {k: v for k, v in sorted(buckets.items()) if len(v) >= min_size}


def _render_ideas(root, ideas):
    groups = {s: [] for s in STATUSES}
    for i in ideas:
        groups.setdefault(i.get("status", "收件箱"), []).append(i)
    lines = ["# 想法库", "",
             "> 丢进来的时候不要判断，翻的时候再决定做不做。", "",
             "| # | 状态 | 想法 | 标签 | 记于 |", "|---|---|---|---|---|"]
    for st in STATUSES:
        for i in groups.get(st, []):
            tags = " ".join("#" + t for t in i.get("tags", []))
            lines.append("| {} | {} | {} | {} | {} |".format(
                i["id"], st, i["text"], tags, i["ts"][:10]))
    lines.append("")
    for st in STATUSES:
        n = len(groups.get(st, []))
        if n:
            lines.append("- {}：{} 条".format(st, n))

    clusters = _clusters(ideas)
    if clusters:
        lines += ["", "## 可能的项目", "",
                  "> 同一标签只说明同领域。能不能合成一个仓库，看三件事：",
                  "> 共享同一份数据、共享同一个使用场景、共享同一条迭代节奏。", ""]
        for tag, items in clusters.items():
            lines.append("### #{}  ·  {} 条".format(tag, len(items)))
            for i in items:
                lines.append("- #{} {}（{}）".format(i["id"], i["text"], i.get("status", "收件箱")))
            lines.append("")

    with open(os.path.join(root, IDEA_VIEW), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def cmd_idea(args):
    root = os.path.abspath(getattr(args, "notes_dir", None) or args.dir or DEFAULT_DIR)
    os.makedirs(root, exist_ok=True)
    _rules, _ = load_ignore(root)
    if is_ignored_path(root, _rules):
        print("这个目录在排除清单里，拒绝写入。")
        return 3
    ideas = _load_ideas(root)

    if args.done or args.drop or args.schedule:
        target = int(args.done or args.drop or args.schedule)
        hit = next((i for i in ideas if i["id"] == target), None)
        if not hit:
            print("没有 #{} 这条".format(target))
            return 2
        hit["status"] = "完成" if args.done else ("放弃" if args.drop else "排期")
        _save_ideas(root, ideas)
        _render_ideas(root, ideas)
        print("#{} → {}".format(target, hit["status"]))
        return 0

    if args.cluster:
        _render_ideas(root, ideas)
        clusters = _clusters(ideas)
        if not clusters:
            print("还没有成堆的想法。至少两条同标签才会出现在这里。")
            return 0
        for tag, items in clusters.items():
            print("#{}  ·  {} 条".format(tag, len(items)))
            for i in items:
                print("   #{} [{}] {}".format(i["id"], i.get("status", "收件箱"), i["text"][:56]))
            print()
        print("判断能不能合成一个仓库，看三条：共享数据 / 共享场景 / 共享迭代节奏。")
        print("同标签只说明同领域，不等于同一个产品。")
        return 0

    if args.review or (not args.text and sys.stdin.isatty()):
        _render_ideas(root, ideas)
        counts = {}
        for i in ideas:
            counts[i.get("status", "收件箱")] = counts.get(i.get("status", "收件箱"), 0) + 1
        if not ideas:
            print("想法库是空的。丢第一条：akashic.py idea \"...\"")
            return 0
        print(" / ".join("{} {}".format(k, counts.get(k, 0)) for k in STATUSES if counts.get(k)))
        inbox = [i for i in ideas if i.get("status", "收件箱") == "收件箱"]
        if inbox:
            print("\n收件箱（等着做决定的）：")
            for i in inbox:
                tags = " ".join("#" + t for t in i.get("tags", []))
                print("  #{:<3} {}  {}".format(i["id"], i["text"][:50], tags))
        print("\n视图已更新：{}".format(os.path.join(root, IDEA_VIEW)))
        print("标记：--schedule N 排期 / --done N 完成 / --drop N 放弃")
        return 0

    text = args.text
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read()
    text = (text or "").strip()
    if not text:
        print("写点东西再丢进来。")
        return 2

    nid = max([i["id"] for i in ideas], default=0) + 1
    item = {"id": nid, "ts": now().strftime("%Y-%m-%d %H:%M"),
            "text": " ".join(text.split()),
            "tags": [t.strip("#") for t in (args.tag or []) if t.strip()],
            "status": "收件箱"}
    ideas.append(item)
    _save_ideas(root, ideas)
    _render_ideas(root, ideas)
    print("已丢进想法库 #{}：{}".format(nid, item["text"][:60]))
    return 0


def main():
    ap = argparse.ArgumentParser(prog="akashic", description="对话沉淀工具（本地、零依赖）")
    ap.add_argument("--dir", help="笔记目录（默认 ./session-notes 或 $AKASHIC_DIR）")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("init", help="初始化笔记目录")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("log", help="追加一条流水")
    p.add_argument("text", nargs="?", help="内容；省略则从 stdin 读")
    p.add_argument("--session", help="会话标识，默认取环境变量")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("scan", help="找出有变化的文件")
    p.add_argument("--out", help="把清单写到这个目录")
    p.add_argument("--verbose", "-v", action="store_true", help="逐个列出")
    p.add_argument("--dry-run", action="store_true", help="不更新扫描状态")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("index", help="重建 INDEX.md")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("assets", help="扫出可复用的「具体内容」（大块数据/素材）")
    p.add_argument("--dir", dest="assets_dir", help="要扫的目录，默认当前目录")
    p.add_argument("--min-kb", type=float, default=100, help="体积阈值（KB），默认 100")
    p.add_argument("--min-media", type=int, default=20, help="素材集判定：同目录几个起算，默认 20")
    p.add_argument("--depth", type=int, default=6, help="最大递归深度，默认 6")
    p.add_argument("--top", type=int, default=40, help="最多列出几项，默认 40")
    p.add_argument("--out", help="把候选清单写成 Markdown")
    p.set_defaults(func=cmd_assets)

    p = sub.add_parser("reconcile", help="对账：会话日志 vs 流水条数，可补齐")
    p.add_argument("--notes", dest="notes_dir", help="笔记目录，默认 ./session-notes")
    p.add_argument("--sessions", help="会话日志目录，如 ~/.dsh/sessions")
    p.add_argument("--since", help="只看该日期之后的会话，格式 YYYY-MM-DD")
    p.add_argument("--repair", action="store_true", help="把缺口补进流水")
    p.add_argument("--force", action="store_true", help="连已有流水的会话也补")
    p.set_defaults(func=cmd_reconcile)

    p = sub.add_parser("idea", help="想法收件箱：随手丢，定期翻")
    p.add_argument("text", nargs="?", help="想法内容；省略则从 stdin 读")
    p.add_argument("--tag", action="append", help="标签，可重复：--tag 游戏 --tag 门面")
    p.add_argument("--review", action="store_true", help="看收件箱并更新 想法.md")
    p.add_argument("--cluster", action="store_true", help="按标签聚合，看哪些想法可能属于同一个项目")
    p.add_argument("--schedule", metavar="N", help="第 N 条标记为排期")
    p.add_argument("--done", metavar="N", help="第 N 条标记为完成")
    p.add_argument("--drop", metavar="N", help="第 N 条标记为放弃")
    p.add_argument("--notes", dest="notes_dir", help="笔记目录，默认 ./session-notes")
    p.set_defaults(func=cmd_idea)

    p = sub.add_parser("ignore", help="阿卡夏不读不写的内容清单")
    p.add_argument("--add", help="追加一条规则，如 D:/work/客户/** 或 sid:2c6fd5b0")
    p.add_argument("--notes", dest="notes_dir", help="笔记目录")
    p.set_defaults(func=cmd_ignore)

    args = ap.parse_args()
    if not getattr(args, "func", None):
        ap.print_help()
        return 0
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
