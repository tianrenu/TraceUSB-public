# TASK_PROGRESS

状态：idle（Conversation Attachment Intake UX v1已完成；local/source/browser/remote PR PASS）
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
- docs governance：pass；`git diff --check`：pass。
- Browser QA（repository-owned synthetic/no provider）：zh-CN/en-US、1366×768/390×844无横向溢出、multiple picker、普通文本paste、clipboard PNG、ZIP Bundle、zero-byte+valid partial batch、fresh console=`0/0`均pass；4 staged SHA256 + 4 stage Audit、1 Bundle completion Audit已核对。
- OS file Drag & Drop因browser automation不能合成真实文件drag payload，仅source/UI-state pass，不声明browser E2E。
- local ignored evidence：`logs/browser_qa/conversation-attachment-intake-20260823-203037/browser-qa.json`。
- Public PR：`https://github.com/tianrenu/TraceUSB-public/pull/4`；run=`32640441729`三job全绿，backend=`2727 passed / 10 skipped / 1 warning`、frontend=`165 + build/bundle`、docs governance=`pass`、source-audit job=`success`。
- Squash merge：`e8fb11282f6eaa1b7300498edda8fcb351e10863`（public `main`）。

## 最终恢复点 / 后续入口

1. 本功能不再需要继续实现；后续附件缺陷从public main `e8fb112`创建新的`codex/` feature branch。
2. OS真实文件Drag & Drop browser E2E尚未执行；不能把source/UI-state覆盖写成该外部交互已验证。
3. physical cross-host、真实客户Evidence、code signing/public binary仍按ROADMAP独立推进，不属于本切片遗留。
