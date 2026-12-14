# Codex Continuity Keeper 3.0

为 Codex Plus 用户设计。长任务中断后，在同一项目说「继续」，先核对进度和实际文件，再接着工作。「只看进度」只读汇报。

[下载 v3.0.0](https://github.com/TheaXin/codex-continuity-keeper/releases/tag/v3.0.0) · [安装与验收](docs/INSTALL_ACCEPTANCE.md) · [升级和回滚](docs/V3.md)

新装默认启用本地额度护栏，5 小时窗口剩余 ≤5% 或周窗口剩余 ≤2% 时提示保存收尾。升级保留既有全局暂停设置。

- 普通问答和只读操作跳过自动项目扫描。
- 写入后增量读取改动正文，短时间重复事件合并，关键边界补存。
- 每个对话独立语义进度，版本校验防止覆盖，重叠变更可见。
- 显式项目目录的只读总览，显示阻碍、下一步和保存证据。
- 明确授权仓库的云端文档按提交读取，支持离线与冲突降级。
- 2.x 快照兼容，支持保留预览、校验、导出、隔离安装及回滚。

## 环境

Python 3.11 或以上，核心逻辑仅用标准库。支持 macOS、Linux、Windows 的文件锁分支。Git 用于只读差异，认证云端读取可选复用 gh。[跨平台测试结果](https://github.com/TheaXin/codex-continuity-keeper/actions/workflows/test.yml)。

## 独立验收

```sh
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/acceptance.py
python3 scripts/benchmark.py
```

## 隔离试用

```sh
python3 scripts/install.py --home /path/to/isolated-codex-home
python3 scripts/keeper.py --root /path/to/test-project init
python3 scripts/keeper.py --root /path/to/test-project checkpoint
python3 scripts/continuity_views.py overview --root /path/to/test-project
```

替换用户级安装前应核对原安装差异并按升级基线操作。首次安装请在校验并解压后运行 `python3 scripts/install.py`，在新会话用 `/hooks` 审核命令。[完整操作、迁移、回滚和限制](docs/V3.md)。

## 文档

- [3.0 操作说明](docs/V3.md)
- [独立安装验收](docs/INSTALL_ACCEPTANCE.md)
- [恢复演示](docs/RECOVERY_DEMO.md)
- [参考项目与设计历史](DESIGN_AND_PROMPTS.zh-CN.md)
- [版本变更](CHANGELOG.md)

业务完成由模型依据实际结果记录，快照仅证明捕获过文件。支持过滤的文本文件，凭证、缓存、大文件和云端占位内容不入当前快照。规则和文件记录均不能扩大用户授权。

许可证为 MIT。没有增加第三方代码依赖。
