# TASK_PROGRESS

状态：active（Conversation Attachment Intake UX v1；local/source PASS，remote PR/CI待闭合）
周期：conversation-attachment-intake-ux-v1
更新时间：2026-08-23（Asia/Shanghai）
public base：73a824f6404276a5715c8d6e0e65118cd44789c4
分支：codex/conversation-attachment-intake-ux-v1

## 用户目标

- AI Investigation Console补齐ChatGPT式材料接入：剪贴板截图/文件粘贴、Drag & Drop、多文件选择、上传队列与可理解反馈。
- 用户不必理解staged attachment，但Evidence ID、SHA256、Case binding、Audit、source type与fail-closed边界保持。

## 已完成实现

- Composer支持clipboard file/image、普通文本paste保留、Drag & Drop与`multiple` picker。
- 单次8 files、100 MiB/file、256 MiB total、2 concurrent；per-file queued/uploading/error，零字节、超限、重复和partial failure有双语反馈。
- queue或ZIP用途pending时阻止Send；普通材料成功可生成可编辑默认草稿；失败不自动重试，先刷新authority再重新添加。
- ZIP必须显式选择safe archive、Evidence Bundle或YARA Ruleset；Bundle复用既有`/api/imports/upload-bundle`，其余继续staged authority。
- Case generation guard丢弃stale UI结果；未新增Runtime Tool、DB schema、upload endpoint或provider file upload。
- 用户态隐藏原始staged枚举，仍保留Evidence ID、SHA256/Audit语义；材料控件与Cloud Evidence panel按需加载，bundle gate保持通过。
- Claude Code受控调用返回`exit_code=-1`且stdout/stderr为空，已向用户报告；Codex独立完成实现与核验。

## 验证证据

- focused UI-state：`2 passed`。
- frontend full UI-state：`165 passed`；case-fencing：`4 passed`。
- TypeScript/Vite build：pass；bundle gate：pass，largest=`498237 bytes`，Console=`497508 bytes`。
- backend attachment/Bundle focused：`13 passed / 1 warning`；staged+Runtime attachment regression：`33 passed / 1 warning`。
- docs governance：pass；`git diff --check`待最终重跑。
- Browser QA（repository-owned synthetic/no provider）：zh-CN/en-US、1366×768/390×844无横向溢出、multiple picker、普通文本paste、clipboard PNG、ZIP Bundle、zero-byte+valid partial batch、fresh console=`0/0`均pass；4 staged SHA256 + 4 stage Audit、1 Bundle completion Audit已核对。
- OS file Drag & Drop因browser automation不能合成真实文件drag payload，仅source/UI-state pass，不声明browser E2E。
- local ignored evidence：`logs/browser_qa/conversation-attachment-intake-20260823-203037/browser-qa.json`。

## 恢复点 / 下一步

1. 最终重跑UI/build/bundle/docs/diff Gates并检查tracked diff。
2. commit并push feature branch，创建PR，等待remote Actions terminal result。
3. remote全绿并合并后，将本文件改为idle；若CI失败，按失败证据最小修复，不扩大产品边界。
