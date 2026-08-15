# Public Source Visibility Checklist

本文档是 TraceUSB private repository 变更为 public 前的人工 Gate。它不是完成证明，也不包含修改 visibility 的自动命令。

## 1. Freeze candidate

- [ ] 明确唯一 planned public ref / commit SHA。
- [ ] 工作区 clean。
- [ ] 不使用 `git push --all` 暴露本地开发、归档或 `refs/codex/*`。
- [ ] 记录 `git status --short --branch`、`git rev-parse HEAD` 和 `git show --stat --oneline HEAD`。

## 2. Local and GitHub ref alignment

```powershell
git for-each-ref --format="%(refname) %(objectname)"
git ls-remote origin
```

- [ ] GitHub 服务器实际 refs 与 planned public exposure 一致。
- [ ] 本地 remote-tracking ref 已刷新。
- [x] 已决定使用strategy A：独立clean public history；现有private history作为
      permanent private archive，不rewrite、不直接转public。
- [ ] 已按`docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md`从冻结full SHA source
      commit生成final `candidate_built`（不是placeholder `probe_built`）。
- [ ] builder evidence证明single root、single `refs/heads/main`、tree/ls-tree/
      object-set exact equality、no remote/alternates/reflog与`fsck --full --strict`。
- [ ] 不把本地 `--all` 扫描结果冒充 GitHub remote exposure 证明。

## 3. Automated readiness

先在冻结候选上生成 ignored manual-review ledger template：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref <planned-ref> `
  --review-ledger-template-output build\open-source-readiness\manual-review-ledger.json `
  --json-output build\open-source-readiness\pre-review.json
```

- [ ] ledger 位于 ignored `build/` 或仓库外，不进入 commit / public archive。
- [ ] scope 中的 HEAD、publish ref / object ID、scan parameters 与候选完全一致。
- [ ] 每个 terminal entry 有 reviewer、带时区 RFC3339 `reviewed_at`、受控
      `rationale_code` 和 opaque `evidence_refs`。
- [ ] 不在 ledger 填写 Secret、客户原值、文件路径、URL 或自由文本调查资料。
- [ ] `requires_remediation` 项已经修复并重新生成 ledger，不得改写为
      `accepted_for_publication` 绕过修复。

完成逐项复核后运行最终 Gate：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref <planned-ref> `
  --review-ledger build\open-source-readiness\manual-review-ledger.json `
  --fail-on-manual-review `
  --json-output build\open-source-readiness\final.json `
  --markdown-output build\open-source-readiness\final.md
```

- [ ] exit code = 0。
- [ ] status = `pass`。
- [ ] blocker = 0。
- [ ] manual review = 0。
- [ ] manual review resolved / total 与 ledger entry 数一致。
- [ ] 没有 `manual_review_requires_remediation` reviewer-originated blocker。
- [ ] 报告中的 HEAD / publish ref 与 planned public commit 完全一致。

普通 pull request CI 中 `manual_review_required` 的绿色 Check 只表示“没有自动 blocker”，**不表示 visibility-ready**。

## 4. Secret and customer-data review

- [ ] current candidate tree 已人工复核。
- [ ] full reachable planned history 已复核。
- [ ] credential path、private key、API Key、token、auth/session state 为 0。
- [ ] 客户 Case、日志、Evidence、截图、主机名、用户名、机构名和真实网络标识为 0。
- [ ] 历史 Secret 如存在，已经 revoke / rotate；删除 current file 不能替代历史处置。
- [ ] 审计报告没有复制原始 Secret 或客户数据。

## 5. License and provenance

- [ ] 已按
      `docs/operator/THIRD_PARTY_REVIEW_PACK_RUNBOOK.md`
      在clean planned commit上生成resolver capture和sanitized review pack。
- [ ] Third-Party Review Pack blockers = 0，pack ID已写入aggregate Python/npm
      Manual Review Ledger evidence refs。
- [ ] 根 `LICENSE` / `NOTICE` 完整。
- [ ] `THIRD_PARTY_NOTICES.md` 与 exact dependency set 一致。
- [ ] Python direct/transitive dependencies 已复核。
- [ ] npm lock dependencies、CC-BY attribution 和 NOTICE obligation 已复核。
- [ ] Codex upstream commit、patch、Apache-2.0 modification provenance 已复核。
- [ ] cargo-xwin patch/license 已复核。
- [ ] screenshot、GIF、icon、font、template 等素材均有来源和许可证。
- [ ] source-only archive 不包含 binary。

## 6. Fresh-clone evidence

- [ ] 在全新目录从 planned public commit clone。
- [ ] Backend full tests 通过。
- [ ] Frontend UI-state tests 通过。
- [ ] Frontend production build 通过。
- [ ] Docs governance 通过。
- [ ] Open Source Readiness 报告通过。
- [ ] GitHub Actions 使用 full SHA pinned actions、`contents: read`，不使用 `pull_request_target` 或 fork Secret。

普通 source CI 不等于 portable/release/binary Gate。

## 7. Truth and safety review

- [ ] README 明确 authorized use / research preview。
- [ ] synthetic、本机 simulated-media、packaged portable 和真实 external evidence 已区分。
- [ ] README 没有声称真实 SSD/cross-host、5A、code signing、默认脱敏、
      真实客户PCAP验证或 public binary 已完成；deterministic
      `pcap_analyze`只按其本机/packaged证据表述。
- [ ] SECURITY 不要求用户在公开 Issue 粘贴敏感漏洞/客户资料。
- [ ] CONTRIBUTING 只接受 synthetic/sanitized fixtures。
- [ ] 用户已决定 commit author identity 是否保留匿名。

## 8. Source-only artifact inspection

```powershell
git archive --format=zip --output build\traceusb-public-source-candidate.zip <planned-ref>
```

- [ ] archive 只包含源码、docs、synthetic samples 和治理文件。
- [ ] 不包含 `dist/`、`build/`、`logs/`、`cases/`、`.env`、`local.env`、auth/session、executable 或 portable ZIP。
- [ ] archive SHA256 已记录。

## 9. Final approval

- [ ] 审计报告、manual review evidence、fresh-clone results 和 source archive 已交给用户。
- [ ] 用户明确批准 planned commit/ref 和 repository visibility change。
- [ ] public Windows binary 继续保持未发布，除非另一个 binary-readiness Gate 独立通过。

未完成任一项时，repository 保持 private。
