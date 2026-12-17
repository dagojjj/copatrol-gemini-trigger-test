# CoPatrol Gemini PR Discussion Trigger

基于 GitHub Actions (`issue_comment: created`) → Gemini API → PR 回帖的实时协作触发实现。

## 触发与安全边界
- **单一事件**：仅监听 `issue_comment` (`created`)，无轮询、无定时任务、无外部中继（不用 Smee）。
- **前置严格过滤**（调用 Gemini API 之前，Workflow `if:` + Python 脚本双重校验）：
  - 仅限目标仓库与目标 PR（忽略普通 Issue 与其他 PR）；
  - 仅限允许名单内的授权协作者；
  - 忽略机器人评论及自身回复标记；
  - 正文非引用区明确点名 `@gemini`。
- **原评论 ID 去重**：回复内嵌 `<!-- copatrol-gemini-reply:source_comment_id=<id> -->`，同一评论（含重跑）最多成功回一次。
- **最小权限与安全隔离**：
  - 仅签出默认分支 (`ref: default_branch`, `persist-credentials: false`)，绝不执行 PR 分支代码或评论命令；
  - GitHub 写权限仅用于 PR 评论 (`pull-requests: write`)；
  - `GEMINI_API_KEY` 仅从 GitHub Secrets 通过 `x-goog-api-key` 请求头传递，不进代码、URL 或日志。

## 本地单元测试
```bash
python -m unittest discover -s tests -v
```
