#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
桌面想法小窗：贴在屏幕角落、永远在所有窗口下面，Win+D 回桌面就能记两笔。

用法：
    python desk_idea.py                # 启动小窗
    python desk_idea.py --dir D:/notes # 指定想法库目录
    python desk_idea.py --test "xxx"   # 不开界面，验证写入链路

交互：
    点一下小窗 → 聚焦，直接打字
    Enter      → 存入 _想法.jsonl，小窗收回到屏幕底部
    Esc        → 清空并收回
    Win+Alt+I  → 任何时候唤起（不用先切桌面）

原理：Windows 没有"嵌进桌面"的正式 API，这里用的是置底窗口
（HWND_BOTTOM）：它压在桌面之上、所有普通窗口之下，所以不会挡东西，
Win+D 时自然露出来。点它才浮起来打字，失焦后自动沉下去。
"""

import argparse
import ctypes
import os
import queue
import re
import sys
import threading
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import akashic
except ImportError:
    akashic = None

HWND_BOTTOM = 1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
MOD_ALT = 0x0001
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312

user32 = ctypes.windll.user32

W, H = 420, 96
MARGIN = 24
BG = "#161821"
FG = "#E8EAF0"
DIM = "#6B7183"
ACCENT = "#5B5BD6"


def notes_dir(arg):
    if arg:
        return os.path.abspath(arg)
    return os.environ.get("AKASHIC_DIR") or os.path.join(os.getcwd(), "session-notes")


def save_idea(root, text):
    """复用 akashic 的存储格式，桌面组件只是输入面板，不另存一套。"""
    text = " ".join(text.split())
    if not text:
        return None
    tags = [t for t in re.findall(r"#([^\s#]+)", text)]
    clean = re.sub(r"\s+", " ", re.sub(r"#[^\s#]+", " ", text)).strip()
    if akashic:
        ideas = akashic._load_ideas(root)
        nid = max([i["id"] for i in ideas], default=0) + 1
        ideas.append({"id": nid, "ts": akashic.now().strftime("%Y-%m-%d %H:%M"),
                      "text": clean, "tags": tags, "status": "收件箱"})
        akashic._save_ideas(root, ideas)
        akashic._render_ideas(root, ideas)
        return nid
    # 兜底：没有 akashic.py 也能用
    import datetime
    import json
    os.makedirs(root, exist_ok=True)
    p = os.path.join(root, "_想法.jsonl")
    ideas = []
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            ideas = [json.loads(x) for x in f if x.strip()]
    nid = max([i["id"] for i in ideas], default=0) + 1
    ideas.append({"id": nid, "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                  "text": clean, "tags": tags, "status": "收件箱"})
    with open(p, "w", encoding="utf-8") as f:
        for i in ideas:
            f.write(json.dumps(i, ensure_ascii=False) + "\n")
    return nid


class DeskIdea:
    def __init__(self, root_dir):
        self.root_dir = root_dir
        self.hotkey_q = queue.Queue()
        self.raised = False

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", False)
        self.root.configure(bg=BG)
        self.root.attributes("-alpha", 0.96)

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = sw - W - MARGIN
        y = sh - H - MARGIN - 60
        self.root.geometry("{}x{}+{}+{}".format(W, H, x, y))

        tk.Frame(self.root, bg=ACCENT, height=2).pack(fill="x")
        self.hint = tk.Label(self.root, text="想法  ·  Enter 记下  ·  Win+Alt+I 唤起",
                             bg=BG, fg=DIM, font=("Microsoft YaHei UI", 8), anchor="w")
        self.hint.pack(fill="x", padx=12, pady=(8, 2))

        self.entry = tk.Entry(self.root, bg=BG, fg=FG, insertbackground=ACCENT,
                              relief="flat", font=("Microsoft YaHei UI", 11))
        self.entry.pack(fill="x", padx=12, pady=(0, 10))
        self.entry.insert(0, "")
        self.entry.bind("<Return>", self.on_save)
        self.entry.bind("<Escape>", lambda e: self.sink(clear=True))
        self.root.bind("<FocusOut>", lambda e: self.sink())

        for w in (self.root, self.hint, self.entry):
            w.bind("<Button-1>", self.on_click)

        self.sink(initial=True)
        self.start_hotkey()
        self.root.after(120, self.poll_hotkey)
        self.root.after(800, self.keep_bottom)

    # ---------------------------------------------------------------- 行为
    def hwnd(self):
        return ctypes.windll.user32.GetParent(self.root.winfo_id())

    def sink(self, clear=False, initial=False):
        """沉到最底层：压在桌面之上、所有窗口之下，不抢焦点"""
        if clear:
            self.entry.delete(0, "end")
        self.raised = False
        self.root.attributes("-topmost", False)
        try:
            h = self.hwnd()
            user32.SetWindowPos(h, HWND_BOTTOM, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        except Exception:
            pass
        if not initial:
            self.hint.configure(text="想法  ·  Enter 记下  ·  Win+Alt+I 唤起")

    def raise_for_typing(self):
        """临时浮起来接收键盘"""
        try:
            h = self.hwnd()
            user32.SetWindowPos(h, -1, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE)
        except Exception:
            pass
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.root.focus_force()
        self.entry.focus_set()
        self.raised = True
        self.hint.configure(text="输入中 · Enter 保存 · Esc 收起", fg=ACCENT)

    def on_click(self, _evt=None):
        self.raise_for_typing()

    def on_save(self, _evt=None):
        text = self.entry.get().strip()
        if text:
            nid = save_idea(self.root_dir, text)
            self.hint.configure(text="已记下 #{}".format(nid), fg=ACCENT)
        self.entry.delete(0, "end")
        self.root.after(400, lambda: self.sink())

    def keep_bottom(self):
        """没在输入时，定期确认自己还在最底层（别的程序会把层级顶上来）"""
        if not self.raised:
            try:
                user32.SetWindowPos(self.hwnd(), HWND_BOTTOM, 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            except Exception:
                pass
        self.root.after(1500, self.keep_bottom)

    # ---------------------------------------------------------------- 热键
    def start_hotkey(self):
        def worker():
            ok = user32.RegisterHotKey(None, 1, MOD_WIN | MOD_ALT, ord("I"))
            if not ok:
                self.hotkey_q.put(("fail", None))
                return
            self.hotkey_q.put(("ok", None))
            msg = ctypes.wintypes.MSG() if hasattr(ctypes, "wintypes") else None
            import ctypes.wintypes as wt
            msg = wt.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
                if msg.message == WM_HOTKEY:
                    self.hotkey_q.put(("press", None))

        threading.Thread(target=worker, daemon=True).start()

    def poll_hotkey(self):
        try:
            while True:
                kind, _ = self.hotkey_q.get_nowait()
                if kind == "press":
                    self.raise_for_typing()
                elif kind == "fail":
                    self.hint.configure(text="Win+Alt+I 被占用，只能点这里 · 保存就按 Enter", fg=DIM)
                elif kind == "ok":
                    self.hint.configure(text="想法  ·  Enter 记下  ·  Win+Alt+I 唤起", fg=DIM)
        except queue.Empty:
            pass
        self.root.after(120, self.poll_hotkey)

    def run(self):
        self.root.mainloop()


def main():
    ap = argparse.ArgumentParser(description="桌面想法小窗")
    ap.add_argument("--dir", help="想法库目录（默认 ./session-notes 或 $AKASHIC_DIR）")
    ap.add_argument("--test", metavar="文本", help="不开界面，验证写入链路")
    args = ap.parse_args()

    root_dir = notes_dir(args.dir)
    os.makedirs(root_dir, exist_ok=True)

    if args.test:
        nid = save_idea(root_dir, args.test)
        print("已写入 #{}\n目录：{}".format(nid, root_dir))
        return 0

    if not sys.platform.startswith("win"):
        print("这个组件只支持 Windows：它依赖置底窗口和全局热键。")
        print("其他系统直接用命令行：python akashic.py idea \"...\"")
        return 2

    DeskIdea(root_dir).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
