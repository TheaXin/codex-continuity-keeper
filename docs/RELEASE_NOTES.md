## Continuity Keeper 2.4.2

On macOS, checkpoint scans now skip iCloud files that have not been downloaded. This avoids waiting for a download while holding the checkpoint lock.

- Skipped files appear as `cloud-only; not captured`. Their current contents are not in the new checkpoint.
- The last captured copy of each placeholder is protected during snapshot pruning. If a snapshot manifest is offline, pruning is deferred.
- To capture the current contents, download the file in Finder and run another checkpoint.

## 中文说明

本次修复了 macOS 上 iCloud 占位文件可能导致检查点超时的问题。未下载的文件会标为「仅在云端，本次未保存」。清理旧快照时会保留这些文件最近一次已保存的副本。若快照清单未下载，会暂缓清理。

如需备份文件的最新内容，请先在访达下载文件，再保存一次检查点。
