# Changelog

## 3.0.0

- 增量文件检查、写入合并、按对话隔离的语义进度与冲突检测。
- 按需只读总览、固定提交的 GitHub 接续、保留预览与安装回滚。
- 保留 2.x 快照格式和云端占位保护。

## 2.4.2

- Skip macOS cloud-only placeholders during checkpoint scans and preserve the last captured versions during pruning.

## 2.4.1

- Pause or restore local quota handoffs for the current conversation while keeping checkpoints active.

## 2.4.0

- Designed for Codex Plus. Save and hand off at 5% remaining in the five-hour window or 2% in the weekly window.
- Healthy Hook checks stay silent. Unknown-quota notices are limited to once per project per ten minutes.

## 2.3.0

- Add reproducible Release archives, source manifests and integrity verification.
- Add isolated installation acceptance and repeatable fresh-process recovery demo.
- Publish cross-platform acceptance evidence after the nine-job CI matrix succeeds.
- Exclude local build outputs from installation and upgrade baselines.
- Fix an installer variable collision that could unnecessarily replace an identical installed package.

## 2.2.1

- Reject Windows symbolic links and reparse-point files without relying on O_NOFOLLOW.
- Check file identity around reads and preserve binary CRLF bytes.
- Pass the Linux/macOS/Windows × Python 3.11–3.13 unit-test matrix.

## 2.2

- Add deployment diagnosis, safe uninstall, upgrade baselines and portable locks.

## 2.1

- Add <=5% remaining-quota guard, emergency index and model handoff instructions.

## 2.0

- Initial Skill, project-local snapshots, semantic progress and resume workflow.
