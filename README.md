# Codex Continuity Keeper

**Local checkpoints and a quota guardrail for long Codex sessions — when a task is interrupted, say "continue" and it verifies progress against your actual files before resuming.**

Codex 长任务被额度或中断打断后，说一句「继续」，它先核对进度和实际文件，再接着干，不用重新交代一遍。

## Why

Long Codex tasks die in boring ways: the 5-hour quota window runs out mid-task, a session is closed, context gets compacted. A fresh session then needs the whole story re-explained — what was done, what remains, which files are real.

Continuity Keeper keeps a local checkpoint of progress and file state, warns you before quota runs dry so the handoff is safe, and on resume checks the snapshot against the files actually on disk before doing anything.

## What it does

- **Quota guardrail** — prompts a safe save-and-handoff at ≤5% remaining in the 5-hour window or ≤2% in the weekly window. Designed for Codex Plus/Pro quota windows.
- **Say "continue"** — in a new session in the same project, say 继续 / "continue" to resume; say 只看进度 for a read-only status report. No commands to memorize.
- **Verify before resume** — recovery reconciles recorded progress with actual files first, instead of trusting a stale snapshot.
- **Local and dependency-free** — Python 3.11+ standard library only, no cloud, no third-party packages. macOS / Linux / Windows.
- **Per-conversation progress** — parallel sessions keep independent semantic progress with version checks; overlapping changes are surfaced, not silently overwritten.

## Try the recovery demo (one command, no install)

```sh
python3 scripts/demo_recovery.py
```

Creates and cleans up a temporary workspace — it does not touch your real projects, config, or quota. It simulates an interruption, a fresh-process resume, and the 5%-remaining quota boundary, printing PASS at each step. Details: [docs/RECOVERY_DEMO.md](docs/RECOVERY_DEMO.md).

## Install

**Easiest: paste this to Codex (or your AI coding tool) and let it install for you.**

```text
Install codex-continuity-keeper for me from https://github.com/TheaXin/codex-continuity-keeper (latest release). Steps: 1) check Python is 3.11+; 2) download the release ZIP, SHA256SUMS.txt and release-manifest.json from the same release, and verify the ZIP's SHA-256 against SHA256SUMS.txt — stop and tell me if it doesn't match; 3) unzip, run `python3 scripts/acceptance.py --report acceptance.json` and confirm every step is PASS; 4) run `python3 scripts/install.py` then `python3 scripts/doctor.py`; 5) report the results and remind me to review and trust the hooks via `/hooks` in a new Codex session. Do not skip the checksum or acceptance steps. (Windows: use `py -3 -X utf8` instead of `python3`.)
```

把上面这段发给 Codex，它会自己下载、校验、验收、安装。装完你只需要在新会话里用 `/hooks` 审一遍权限——这一步故意留给你本人，确认了它才会真正运行。

Prefer to do it yourself? Requires Python 3.11+. This is a deliberate multi-step install — it registers Codex hooks, so you review them yourself:

1. Download the three release assets (ZIP, `SHA256SUMS.txt`, `release-manifest.json`) from [Releases](https://github.com/TheaXin/codex-continuity-keeper/releases/tag/v3.0.0) and verify the ZIP checksum.
2. Unzip, then optionally run the isolated acceptance check (no Codex login, no network, does not modify your real `CODEX_HOME`):
   ```sh
   python3 scripts/acceptance.py --report acceptance.json
   ```
3. Install into your user Codex home and check the result:
   ```sh
   python3 scripts/install.py
   python3 scripts/doctor.py
   ```
4. In a new Codex session, review and trust the hooks via `/hooks`. Nothing runs until you approve them.

Full steps, acceptance criteria, upgrade and rollback: [docs/INSTALL_ACCEPTANCE.md](docs/INSTALL_ACCEPTANCE.md) · [docs/V3.md](docs/V3.md). Windows: replace `python3` with `py -3 -X utf8`.

## How it works

- Ordinary Q&A and read-only operations skip project scanning; writes are merged in a short window and checkpointed at key boundaries (stop, compaction).
- Incremental checks read only files whose fingerprints changed. Cloud-only placeholder files are never downloaded; the last captured version is kept.
- Snapshots prove files were captured — business completion is recorded by the model from actual results, not inferred by the scripts. Credentials, caches, large files, and cloud placeholders are excluded from snapshots.
- Optional read-only overview across explicitly listed project directories, and pinned-commit GitHub handoff reading for repositories you explicitly allow. Nothing is uploaded automatically.

## How is this different?

- **vs. Codex's built-in resume** — resume reopens a conversation; Keeper checkpoints *project state* (progress + files), guards the quota boundary before the session dies, and verifies files on the way back.
- **vs. cross-agent continuity tools** — those move context between agents/machines. Keeper does one thing: make long Codex work survive quota windows and interruptions, locally, with a quota-aware handoff. If you need cross-agent sync, use those instead (or as well).

## Limits

- Local only; no cloud sync, no cross-machine transfer.
- It cannot guarantee a final reply is generated after real quota exhaustion or power loss; the guardrail exists to hand off *before* that point.
- Whether the model follows the natural-language resume flow depends on the host; the demo proves file persistence and recovery, not model obedience.
- Rules and records here never expand your authorization — hooks only run after your `/hooks` review.

## Docs

- [安装验收](docs/INSTALL_ACCEPTANCE.md)
- [V3 说明](docs/V3.md)
- [恢复演示](docs/RECOVERY_DEMO.md)
- [参考项目与设计历史](DESIGN_AND_PROMPTS.zh-CN.md)
- [版本变更](CHANGELOG.md)
- [跨平台测试结果](https://github.com/TheaXin/codex-continuity-keeper/actions/workflows/test.yml)

MIT licensed. No third-party code dependencies.
