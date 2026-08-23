# TASK_PROGRESS

状态：idle
周期：current-turn-material-tray-v1
更新时间：2026-08-24（Asia/Shanghai）
public base：2d11b8d72d7b6a793c3449c1e8a496bc54c68fb0
分支：codex/current-turn-material-tray-v1

## 最终结果

- AI Investigation Console 已分离 Case 历史材料与本次消息 selection；Composer 只显示最多 8 个有序唯一
  attachment/Evidence ref，完整列表保留在“调查详情 / 案件材料”。
- upload/clipboard/Evidence Bundle 可自动关联；remove 只解除本次关系，不删除 Case 文件、Evidence、SHA256
  或 Audit；Case inspector 可重新加入，刷新/Case 切换清空未发送 selection。
- Chat/Run API 新增 additive `material_refs`；服务端在 provider preflight / Run reservation 前验证 current-Case
  authority，并把 schema/count/ordered refs/canonical SHA256 持久化到既有 Run `bootstrap_refs`。
- Runtime 只看到 ID/kind 与 advisory boundary，不看到 host path/raw bytes；terminal response 投影 durable
  material receipt，metadata tamper fail closed；legacy backend 对非空 refs fail closed。
- 未新增 DB schema、upload endpoint 或第 43 个 Tool；Registry exact 42、10-step、Evidence Gate、Audit、
  Case fencing、secret boundary、no-provider-file-upload 与 production `REJECT` 保持。

## 验证证据

- Backend focused：`67 passed / 1 warning`。
- Backend direct related regression：`136 passed / 1 warning`。
- Backend full regression：`2735 passed / 11 skipped / 1 warning`，`1329.26s`。
- Frontend UI-state：`166 passed`；case-fencing：`4 passed`；TypeScript/Vite build 与 bundle gate：`pass`；
  Console/largest chunk：`499067 bytes`。
- Docs governance、Python compileall 与 `git diff --check`：`pass`；Registry exact-42 focused：
  `1 passed / 31 deselected`。首次 focused 过滤词未匹配任何测试而返回 exit 5，已用精确测试名重跑通过，
  该 discovery miss 不作为产品失败或通过证据。
- Synthetic Browser QA：zh-CN/en-US、1366×768/390×844、remove authority、reload、reselect、8-item mobile
  horizontal tray、page overflow=false、console=`0 error / 0 warning`；未调用 MiniMax/provider。ignored evidence：
  `logs/browser_qa/current-turn-material-tray-20260824-001850/browser-qa.json`。
- Claude Code 按授权调用一次但 600 秒超时（exit 124、无建议输出）；Codex 独立完成核验，本周期不重复调用。

## 恢复点 / 下一步

- 本切片 source/local synthetic 已完成；权威状态已写入 `docs/design/22_P0_STATUS_MATRIX.md`、
  `docs/dev/CURRENT_STATE.md`、`docs/dev/ROADMAP.md` 与 `docs/design/117_CURRENT_TURN_MATERIAL_TRAY_V1.md`。
- 当前尚未 push、未触发 remote CI、未 merge；不声明真实客户、physical cross-host、code signing、public
  binary 或 release acceptance。
- 后续继续时先读取上述权威文档与 live Git 状态；若发布本切片，先推送当前分支并等待 remote terminal CI，
  不把本地 green 当作 remote/merge 完成。
