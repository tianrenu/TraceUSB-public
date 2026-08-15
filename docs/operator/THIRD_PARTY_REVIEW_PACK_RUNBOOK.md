# Third-Party Review Evidence Pack Runbook

本文档用于首次 GitHub source-only visibility Gate 的第三方依赖与 provenance
人工复核。它不会自动给出许可证法律结论，也不发布任何 artifact。

## 1. Freeze candidate

```powershell
git status --short --branch
git rev-parse HEAD
```

- [ ] 工作区 clean。
- [ ] HEAD 是唯一 planned source-only candidate。
- [ ] `build/` 仍被 `.gitignore` 覆盖。

## 2. Capture Python resolver evidence

该步骤会让 pip 访问当前配置的 package index、下载 metadata/wheels 到 pip cache，
但使用 `--dry-run`，不会把依赖安装到当前 Python 环境。

```powershell
python scripts\capture_python_dependency_review.py `
  --repo . `
  --output-dir build\open-source-readiness\python-resolver-capture `
  --timeout-seconds 180 `
  --retries 8
```

输出：

```text
build/open-source-readiness/python-resolver-capture/pip-report.json
build/open-source-readiness/python-resolver-capture/capture-manifest.json
```

安全边界：

- raw pip report可能包含index URL和本机file URL，只能保持ignored/private。
- capture工具不保存pip stdout/stderr；失败时不要把credential-bearing index输出
  粘贴到GitHub Issue。
- capture目录必须是新的空目录；不要覆盖旧release evidence。
- capture会清理本次pip metadata新建的`backend/*.egg-info`；`.gitignore`仍保留
  `*.egg-info/`作为fail-safe。
- 成功只证明当前平台/时间的resolver结果，不是hash-locked reproducible set。

## 3. Build sanitized review pack

```powershell
python scripts\build_third_party_review_pack.py `
  --repo . `
  --python-report build\open-source-readiness\python-resolver-capture\pip-report.json `
  --python-capture build\open-source-readiness\python-resolver-capture\capture-manifest.json `
  --json-output build\open-source-readiness\third-party-review-pack.json `
  --markdown-output build\open-source-readiness\third-party-review-pack.md
```

- [ ] exit code = 0。
- [ ] status = `manual_review_required`，不是 `pass`。
- [ ] blockers = 0。
- [ ] HEAD / working tree / capture environment与candidate一致。
- [ ] JSON/Markdown不含raw index URL、file URL、本机绝对路径或freeform license。
- [ ] `source_only_hash_mappings`三项全部`matches=true`。
- [ ] release-only四项明确标为future binary Gate。
- [ ] npm missing-integrity、Python range和missing-license-metadata数字已人工阅读。

## 4. Human review

人工至少复核：

1. Python resolved component的license、NOTICE、source availability和attribution。
2. npm全部locked component，特别是CC-BY-4.0 data attribution。
3. npm missing-integrity gap和mirror provenance。
4. PyInstaller special exception只属于未来binary Gate，不能从source-only pack
   自动推出binary redistribution ready。
5. Codex Apache-2.0 patch-only attribution、root NOTICE和修改说明。
6. cargo-xwin patch/license。
7. tracked asset来源、hash、字体/图标/外部素材边界；inventory为空时确认
   `count=0`，非空时逐项与provenance manifest对应。当前D3 baseline为5张
   `docs/assets/portfolio/*.jpg`。

## 5. Manual Review Ledger link

完成实际复核后，现有aggregate Python/npm manual Finding的Ledger entry只引用：

```text
evidence_refs = ["TPRP-<pack-id>"]
```

不要把全部`TP-PY-*`和`TP-NPM-*`写入Ledger；per-component明细已经由pack
SHA256和pack ID绑定。Reviewer仍需填写真实身份、时间和受控`rationale_code`。

`accepted_for_publication`只表示指定source candidate的人工复核结论，不能覆盖：

- history Secret/customer blocker；
- stale/ref mismatch；
- future binary payload；
- code signing；
- 真实 SSD/cross-host；
- 用户最终visibility批准。

## 6. Preserve evidence

- [ ] 保存raw capture、capture manifest、sanitized JSON/Markdown和最终Ledger。
- [ ] 记录pack ID、HEAD和文件SHA256。
- [ ] evidence保持private，不进入source archive。
- [ ] candidate变化后重新capture和review；旧pack不得复用。
