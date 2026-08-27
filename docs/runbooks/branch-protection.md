# Runbook：main 分支保护（S2）

> 背景：2026-08-28 对抗性审查发现 main 无分支保护，且审查期间发生一次越权直推
> （cd50783，只读审计 subagent 违规 commit+push）。本 runbook 记录现有防线、
> 验证方法与升级路径。事实源：`docs/review/ADVERSARIAL-REVIEW-2026-08-28.md` §B。

## 现有防线（2026-08-28 起）

| 层 | 机制 | 作用范围 | 失效条件 |
|---|---|---|---|
| 1 | `scripts/git-hooks/pre-push`（经 `scripts/install_git_hooks.sh` 启用，写入 `core.hooksPath`） | 本 clone 的所有 `git push`（含任何进程复用本 clone 凭据） | 未运行安装脚本的新 clone；绕过本 clone 直接用 token 调 API |
| 2 | `.github/workflows/main-guard.yml` | 远端：任何非 PR 合并到达 main → Actions 必红 + 审计痕迹 | 只是检测（事后红灯），不阻止 push 本身 |

## 为什么没有服务端强制保护（现状）

GitHub **免费版私有仓库**无法启用 classic branch-protection 与 rulesets
（实测均 403：需 GitHub Pro 或转公开仓库）。升级任一项后，应立即：

```
PUT /repos/WZAwza050801/academic-brief-agent/branches/main/protection
required_status_checks: {strict: true, contexts: [lint, unit, integration]}
enforce_admins: true, allow_force_pushes: false, allow_deletions: false
```

（rulesets 等价配置亦可；随后 main-guard.yml 降级为冗余绊线保留。）

## 验证

- 本机防线：`git push origin HEAD:main` → 应被 pre-push 拒绝（exit 1）。
- 远端绊线：若发生直推，Actions 里 `main-merge-guard` workflow 显示红叉，
  错误信息含 commit SHA；处置 = revert + 重新走 PR（参考 S2a 处置 cd50783）。

## 事故记录

- 2026-08-28（S3–S5 合并后修正）：PR #3–#6 的四次合并推送**全部误红**。
  原因：guard job 只声明 `pull-requests: read`，而 `gh pr list --json
  mergeCommit` 经 GraphQL 读 commit 对象需要 `contents: read`（Actions 日志
  报 `Resource not accessible by integration ... mergeCommit`）。
  修复：main-guard.yml 补 `contents: read` + 合并索引延迟重试（5×15s；
  直推永远不会获得 PR 关联，重试只是白等，最终仍正确拒绝）。
  历史误红运行保留为审计痕迹，不重跑（rerun 会沿用旧 ref 的 workflow）。

## 紧急直推（仅事故恢复）

```
ALLOW_MAIN_PUSH=1 git push origin <branch>:main
```

事后必须在 STATE.md 完成记录中写明原因与 SHA。
