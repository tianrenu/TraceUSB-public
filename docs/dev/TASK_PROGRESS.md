# TASK_PROGRESS

状态：active（Public GitHub Actions backend CI remediation v1；local focused/regression PASS，待 remote PR CI）
周期：public-backend-ci-remediation-v1
更新时间：2026-08-21（Asia/Shanghai）
private source branch：codex/github-open-source-productization
public baseline：tianrenu/TraceUSB-public@cfbdc2be9aaca64fdf8544f0fad203f7926e4b1a
public work branch：codex/backend-ci-remediation-v1

## 已完成

- 已确认 GitHub Actions run `31892593244` 为 terminal `failure`；`source-audit=success`、`frontend=success`、`backend=failure`。
- backend job `95030994750` 完成 `2721 passed / 10 skipped / 5 failed / 1 warning`，耗时 `3872.48s`。
- 五个失败已按根因收敛：
  1. Windows `core.autocrlf=true` 改写三个byte-provenance source文件和cargo-xwin LICENSE；新增精确 `.gitattributes` LF契约，未修改冻结blob内容或期望digest。
  2. missing Case在MiniMax未配置时被provider preflight先映射为503；生产 `AgentRuntimeExecution.reserve()` 现先建立current-Case authority，再进入admission/provider/runtime preflight。
  3. PDF视觉上完整SHA256被ReportLab拆成相邻两个`Tj` draw操作；测试改为按drawing order连接uncompressed literal strings，不再把raw-byte连续性误当PDF文本完整性。
  4. 两个third-party review pack失败与第1项同源，LF checkout后source-lock mappings与`manual_review_required`恢复。
- 精确五失败 focused gate：`5 passed / 1 warning`。
- 直接相关 regression（runtime build contract、Agent API、Agent Run application、PDF、third-party pack）：`81 passed / 1 warning`。
- 唯一warning为既有 FastAPI/Starlette `httpx` deprecation；未放宽 Evidence、license、secret、single-writer、exact 42或production `REJECT`边界。

## 当前边界

- 修复以 public clean `main` 为基线走正常 follow-up branch/commit；不向 public repo 推送 private history。
- 不发布 binary、Release 或 tag；physical cross-host、真实客户 Evidence 与 code signing继续是独立 Gate。
- 本周期未调用 MiniMax、Luna 或 Claude Code；这是有精确失败证据的CI可靠性修复，不构成重大架构/UX决策。

## 恢复点 / 下一步

1. 运行compileall、docs governance、`git diff --check`与clean-checkout LF/hash验证。
2. 检查并提交 public feature branch，push并创建draft PR。
3. 等待新GitHub Actions达到terminal状态；若失败，记录exact endpoint/error后继续最小修复。
4. remote CI全绿后，合并public PR并同步public/private `CURRENT_STATE`、`ROADMAP`、`22_P0_STATUS_MATRIX`，将本文件置为`idle`。
5. binary、code signing、真实physical cross-host和真实客户Evidence仍走独立Gate。
