# Contributing to TraceUSB

感谢你对 TraceUSB 的关注。当前项目仍是 Windows-first research preview；贡献必须优先保持 Evidence chain、Audit 和发布声明的真实性。

## Before you start

1. 先阅读 [`README.md`](README.md)、[`AGENTS.md`](AGENTS.md) 和 [`docs/design/00_MAIN.md`](docs/design/00_MAIN.md)。
2. 检查 [`docs/dev/CURRENT_STATE.md`](docs/dev/CURRENT_STATE.md) 与 [`docs/dev/ROADMAP.md`](docs/dev/ROADMAP.md)，避免重复已完成能力或越过 deferred 边界。
3. 较大的行为、数据模型、Runtime Tool、安全边界或 release 变更应先提交设计说明。

## Safety and data rules

贡献中禁止包含：

- 真实 API Key、token、credential、private key 或 `.env`；
- 客户日志、Case、Evidence、PCAP、截图、账号、主机名、IP 或机构信息；
- 未经授权的真实第三方测试结果；
- `build/`、`dist/`、`logs/`、`cases/`、unsigned binary 或 portable ZIP。

测试和 demo 必须使用 RFC 1918、RFC 5737、synthetic host/user/case identifiers，并在 README 或 fixture metadata 中写清 coverage。负面结果必须限制在真实观察窗口，不能把 no-hit 写成“没有感染”。

## Engineering invariants

任何功能不得弱化：

1. Evidence ID、SHA256、source、time 和 Audit。
2. TraceUSB 对 Investigation state 和 host side effect 的 single-writer authority。
3. confirmed Claim 的 Evidence Gate。
4. `outcome_unknown` 不自动重放副作用。
5. `TRACEUSB_HOME` absolute + relative portable path。
6. `MiniMax_API_KEY` secret boundary。
7. synthetic/simulated/real external verification 的清晰区分。

## Development setup

参考 [`README.md`](README.md) 的 Backend / Frontend 本地开发步骤。

提交前至少运行：

```powershell
Push-Location backend
python -m pytest -q
Pop-Location

Push-Location frontend
npm run test:ui-state
npm run build
Pop-Location

python scripts\check_docs_governance.py
python scripts\audit_open_source_readiness.py
git diff --check
```

涉及 portable/runtime/release contract 的变更还必须运行对应 focused tests、component verifier、portable smoke 和 strict manifest；不要用局部测试宣称完整 release 通过。

## Pull requests

PR 应包含：

- 问题与边界；
- 设计选择和拒绝方案；
- 修改文件；
- 实际运行的验证命令与结果；
- 失败端点、未覆盖范围和 residual risk；
- 是否改变 Evidence、Audit、Runtime Tool manifest、portable artifact 或 release claim。

不要在 PR 描述中粘贴 Secret 或客户数据。新 Runtime Tool 必须有 typed input、Case binding、Evidence/Audit、replay/unknown-outcome 和 portable contract。

## License

提交贡献即表示你有权按仓库的 Apache License 2.0 提供该内容。复制或修改第三方代码、文档、图片、字体、图标或样例时，必须同时提供来源、许可证、修改说明和适用 NOTICE；不能用 TraceUSB 的项目许可证覆盖不兼容材料。
