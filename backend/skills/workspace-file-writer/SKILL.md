---
name: workspace-file-writer
description: 在工作区内读取或写入文件；写入操作会触发人工审批
allowed-tools:
  - read_workspace_file
  - write_workspace_file
---

# Workspace file writer

用于「把结果保存成文件」「读取工作区里的资料」这类任务：

1. 写之前先用 `read_workspace_file` 确认目标路径是否已有内容，避免覆盖；
2. 写入内容要完整、可直接使用，不要写「省略」或占位符；
3. `write_workspace_file` 是**高危操作**，会挂起等待人工审批：
   - 被拒绝时不要反复重试同一个调用；
   - 向用户说明被拒绝，并询问是否改用其他方式；
4. 所有路径都必须是工作区内的相对路径，禁止 `../` 穿越。
