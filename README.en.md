# akashic

> *Akashic records* — the mythical ledger of everything that ever happened.

**Turn every AI conversation into a file the next session can pick up.**

Conversations end. The pitfalls you hit, the decisions you made, the conclusions you
proved — all gone with the chat window. akashic compresses a conversation into one
Markdown file the next session can read and continue from.

Zero dependencies. Zero network. Plain files on your own disk.

[中文说明](README.md) · [Full guide (Chinese)](GUIDE.md) · [Spec](SPEC.md)

---

## Quick start

```bash
git clone https://github.com/JrYu-git/akashic.git
cd akashic
python3 akashic.py init          # creates ./session-notes
```

Then paste `templates/提示词-会话沉淀.md` into any AI chat and ask it to write a
handoff file in the seven-section format. That alone gets you 80% of the value.

## What it produces

Every note is a Markdown file with seven sections:

| Section | Why it exists |
|---|---|
| 1. What this conversation solved | So future-you understands it in 6 months |
| 2. Reusable artifacts | Paths + how to use, so nothing gets lost |
| 3. Decisions and reasons | **Including rejected options** — the part everyone forgets |
| 4. Pitfalls | Symptom / root cause / fix / **how to spot it early** |
| 5. Verified facts | Every claim with evidence, or marked unverified |
| 6. Reusable rules | Sentences and checklists you can copy |
| 7. Left undone | Where the next session should start |

Sections 3 and 4 are the point. *"Why we didn't do it the other way"* and *"what the
root cause actually was"* are the two things almost every summary omits — and the two
things worth the most later.

## CLI

```bash
python3 akashic.py init                    # set up the notes directory
python3 akashic.py log "what happened"     # append one line to the per-turn log
python3 akashic.py index                   # rebuild INDEX.md
python3 akashic.py scan                    # find files changed since last scan
python3 akashic.py reconcile --sessions ~/.dsh/sessions
                                           # audit: how many turns should be logged vs are
python3 akashic.py idea "some thought"     # idea inbox
python3 akashic.py assets --dir ~/projects # find reusable assets (data, media, corpora)
python3 akashic.py ignore --list           # things it must never read or write
```

`reconcile` exists because a rule that isn't enforced fails silently. Measured: on the
first day the per-turn logging rule was introduced, 23 of 26 sessions wrote nothing.

## Panel

```bash
python3 panel.py report     # self-contained HTML, open it offline
python3 panel.py serve      # same page on localhost; can edit the exclusion list
```

One HTML, two modes: the page probes `/api/state` and falls back to an embedded
snapshot when there's no server. In live mode you can exclude a whole session with
one click.

## Desktop widget (Windows only)

```bash
python desk_idea.py --dir ./session-notes
```

A borderless strip pinned to the bottom of the z-order — above the wallpaper, below
every window. Press Win+D, click, type, Enter. `Win+Alt+I` summons it anywhere.

## Do not read this: `.akashicignore`

```
D:/work/client-project/**
sid:2c6fd5b0
```

Excluded paths and sessions are skipped by `scan` / `index` / `assets` / `reconcile`,
refused by `log` / `idea`, and **blocked before anything is sent to an external
service** (fail-closed).

## Design principle

> Usable without understanding it; understandable when you want to.

Every place that is "no need to look inside" has to come with a mechanism that watches
it for you. That's why `reconcile` exists next to `log`.

## License

MIT.
