# GitHub Open Source Readiness v1

## 1. 目标

本切片为 TraceUSB 建立可重复、可审计的 **public-source readiness Gate**，并补齐作为“网络安全 + Agent”求职作品集所需的公开仓库表面。

本切片完成后可以回答：

1. 当前 tracked tree 和全部 Git refs / history 是否存在可自动识别的 Secret、凭据文件、客户标识或禁止公开的 artifact。
2. source-only 边界是否排除了 `dist/`、unsigned binary、portable ZIP、Case、日志、local env、认证与 session state。
3. Apache-2.0、Codex-derived Runtime provenance 和第三方依赖/素材还剩哪些人工复核项。
4. README、Security Policy、贡献规则、行为准则和 fresh-clone CI 是否存在且声明真实。
5. 当前状态是 `pass`、`fail` 还是 `manual_review_required`，以及证据在哪里。

本 Gate **不修改 GitHub repository visibility**。即使结果为 `pass`，仍须由用户再次明确批准，才能执行外部 visibility change。

## 2. 已确认边界

1. TraceUSB 仓库许可证为 Apache License 2.0。
2. 首次 GitHub 发布仅公开源码，不发布 unsigned `TraceUSB.exe`、portable ZIP 或其他 Windows binary。
3. 真实 physical cross-host、code signing、默认脱敏、external `cases_root`
   和 binary-readiness 仍是独立未完成 Gate；`commercial_5a`与deterministic
   `pcap_analyze`已按独立切片实现，但分别只证明synthetic/package Gate与
   deterministic parser，不等于真实客户主机动作或真实客户PCAP验证。
4. 公开演示只使用明确标注的 synthetic fixture，不复制真实客户复盘、Case、日志、截图或真实网络标识。
5. Open Source Readiness 审计只报告和阻断，不自动重写 Git history、不 revoke credential、不修改 remote、不 push、不创建 Release。

## 3. 威胁模型

仓库从 private 变为 public 后，current tree、可达 Git history、commit metadata、文档、samples 和 GitHub Actions 都可能被 fork、缓存、索引和长期保存。主要风险为：

1. 当前或历史 blob 中存在 API Key、token、private key、credential-bearing URL 或真实 `.env`。
2. 删除但仍在 Git history 中的客户日志、Evidence、Case、主机名、用户名、公共 IP 或机构名称。
3. `build/`、`dist/`、`logs/`、`cases/`、runtime state、binary 或 archive 被误纳入 source-only 仓库。
4. 上游 Apache-2.0 LICENSE / NOTICE / modification provenance 不完整。
5. Python/npm/Rust/binary/字体/图标/截图等第三方材料许可证没有完成复核。
6. README 或 CI 把 synthetic、本机 simulated-media、unsigned binary 或未实现的产品化策略写成已验证生产能力。
7. 审计报告自身复制完整 Secret 或客户数据，造成二次泄露。

## 4. 方案选择

### 4.1 采用：四个独立 Gate

1. `repository_history`
   - current tracked tree；
   - `git rev-list --objects --all` 可达 blobs；
   - sensitive path、Secret pattern、credential-bearing URL、private key；
   - public IPv4、Windows host/user path、客户/机构命名启发式；
   - commit author email 人工复核。
2. `third_party_and_provenance`
   - Python direct requirements；
   - npm lock inventory；
   - Codex source lock、patch、LICENSE、NOTICE 和 modification provenance；
   - binary、字体、图标、截图和其他素材 inventory；
   - 自动 inventory 不替代人工许可证兼容性结论。
3. `source_only_boundary`
   - 当前 tracked tree 禁止 generated/runtime/private artifacts；
   - `.gitignore` 必须覆盖 local secret、build、dist、logs、cases、node_modules 和 local agent state；
   - root public archive 不得包含 executable、portable archive、Case DB、raw logs、auth/session state。
4. `public_repository_surface`
   - `README.md`；
   - `SECURITY.md`；
   - `CONTRIBUTING.md`；
   - `CODE_OF_CONDUCT.md`；
   - `.github/workflows/ci.yml`；
   - `LICENSE`、`NOTICE`；
   - architecture、synthetic demo、verified/pending truth matrix 和 source-only 声明。

### 4.2 拒绝：只扫描当前 tree

删除文件仍可能存在于 Git history；只扫描 current tree 无法支持 public visibility 决策。

### 4.3 拒绝：把 Secret scanner 的 0 命中写成完整审计通过

规则扫描不能证明不存在自定义格式 Secret、客户数据或许可证问题。启发式命中需要人工分类；未完成的第三方许可证复核必须保持 `manual_review_required`。

### 4.4 拒绝：在本切片自动清洗历史

`git filter-repo`、squash 或迁移到新仓库会重写 commit identity、影响已有 refs，并且 Secret 泄露时通常还需要 revoke / rotate。审计器只生成 blocker 和 evidence；任何历史重写必须另行设计并获得用户确认。

## 5. Deterministic 审计器

实现：

```text
scripts/audit_open_source_readiness.py
```

### 5.1 输入

```text
--repo <path>                 repository root，默认当前目录
--json-output <path>          machine-readable JSON
--markdown-output <path>      human-readable Markdown
--max-blob-bytes <int>        单个历史 blob 的自动内容扫描上限
--publish-ref <ref>           计划公开的ref，可重复；默认HEAD
--fail-on-manual-review       可选；CI 默认不启用
```

只使用 Python standard library 和本机 Git，不访问网络、不读取环境变量值、不读取 ignored/untracked 文件内容。审计器必须枚举本地全部 refs，并把 `publish_ref`、remote-tracking ref、当前 HEAD 与 `origin/main` 分叉状态写入报告。真正执行 visibility change 前，操作员还必须用 `git ls-remote` 核对 GitHub 服务器实际 refs；本地审计不能伪装成远端暴露面证明。

### 5.2 JSON contract

顶层 schema：

```json
{
  "schema_version": "traceusb.open_source_readiness.v1",
  "status": "pass | fail | manual_review_required",
  "repository": {
    "head": "commit sha",
    "branch": "branch name",
    "publish_refs": [],
    "local_refs": [],
    "tracked_file_count": 0,
    "history_blob_count": 0
  },
  "summary": {
    "blockers": 0,
    "manual_reviews": 0,
    "warnings": 0
  },
  "gates": [],
  "findings": [],
  "inventories": {},
  "limitations": []
}
```

每个 Finding 至少包含：

```text
id
gate
severity = blocker | manual_review | warning
rule_id
path
location
message
evidence_fingerprint
```

不得输出完整 Secret。`evidence_fingerprint` 只允许保存 SHA256 前 12 个 hex；文本预览必须固定遮罩。

### 5.3 状态与退出码

1. 任一 `blocker`：`status=fail`，退出码 `1`。
2. 无 blocker 但存在 `manual_review`：`status=manual_review_required`，默认退出码 `0`。
3. 无 blocker、无 manual review：`status=pass`，退出码 `0`。
4. 使用 `--fail-on-manual-review` 时，`manual_review_required` 退出码为 `2`。
5. Git 不可用、输出写入失败或审计不完整：fail closed，退出码 `3`。

CI 只将自动 blocker 作为失败；当状态为 `manual_review_required` 时，GitHub job summary 必须在首行显示 `NOT VISIBILITY-READY`。visibility Gate 必须使用 `--fail-on-manual-review` 并要求最终 `pass` 和人工审计签字，不能把普通 CI 的绿色状态等同为 public-readiness 通过。

## 6. 自动规则

### 6.1 Blocker

1. 高置信 Secret：private key、GitHub/Anthropic/OpenAI/AWS/Slack 等已知 token 格式。
2. credential-bearing URL 或非 placeholder 的 `api_key/token/password/secret` assignment。
3. current/history path 命中 `.env`、`auth.json`、credential/session/private-key 文件。
4. current tracked tree 命中 forbidden artifact root 或 executable/archive/Case DB/raw packet capture。
5. 历史 blob 超过扫描上限、读取失败或对象类型无法确认，导致内容审计不完整。
6. 缺少根 `LICENSE` / `NOTICE`、Codex source lock、upstream patch 或公开表面必需文件。
7. Git 命令失败、blob 读取失败或对象类型无法确认。

明确的 `example/fake/dummy/test/placeholder` 值不能伪装成真实 Secret blocker；它们保留为 warning 或人工复核项。

### 6.2 Manual review

1. 非 documentation ranges 的 public IPv4。
2. 可能的 Windows 真实 hostname、`C:\Users\<name>`、机构/客户命名。
3. commit author email 是否适合公开。
4. Python direct / transitive 和 npm lock dependencies 的许可证兼容性。
5. Codex-derived modified files 的 Apache-2.0 Section 4(b) notice 充分性。
6. 字体、图标、截图、PDF/DOCX 和其他素材来源。
7. 低置信 credential-like pattern。
8. 本地存在不属于计划 `publish_ref` 的分支、remote-tracking 分叉或自定义 refs；这些 refs 不自动等于远端公开面，必须在 visibility checklist 中分类。

### 6.3 Warning

1. synthetic/test placeholder token。
2. README 中的未完成项和 source-only 边界提示。
3. 未锁定 dependency version 或 CI 与 release-level Gate 的覆盖差异。

## 7. 第三方许可证策略

v1 自动生成 inventory，但不会把 package name 或 metadata 中的 license 字段直接升级为法律结论。

详细的source-only人工复核证据包、Python resolver capture、npm integrity gap、
Codex source/release hash分层与Manual Review Ledger pack-id对接见
[33_THIRD_PARTY_REVIEW_PACK_V1.md](33_THIRD_PARTY_REVIEW_PACK_V1.md)。

必须人工复核：

1. `backend/pyproject.toml` 和 packaging requirements 的 direct dependencies。
2. 实际 fresh environment 的 Python transitive dependency set。
3. `frontend/package-lock.json` 中的 npm transitive dependency set。
4. `runtime/agent/codex-source.lock.json`、patch、driver、LICENSE、NOTICE 和发布 sidecar。
5. 任何新增图片、GIF、字体、图标、报告模板和截图。

`NOTICE` 可以记录已确认 attribution，但在人工复核完成前必须明确写出“repository baseline，不替代完整第三方审计”。

当前 source-only tree **不 vendoring OpenAI Codex `.rs` 源文件**，只跟踪 upstream commit lock、TraceUSB patch、Runtime config、cargo-xwin patch/license 和根 `NOTICE`。因此 v1 的 Apache-2.0 provenance Gate 校验这组 patch-only 边界；如果后续把上游源文件加入仓库，必须新增逐文件或集中 `MODIFICATIONS` 映射检查，不能沿用 patch-only 结论。

## 8. Public repository surface

### 8.1 README

README 必须包含：

1. 面向授权现场的产品定位。
2. AI 主控、Evidence-constrained、Human-as-Field-Interface 架构。
3. Evidence Gate、single-writer、Audit、10-step Runtime boundary。
4. synthetic Golden Scenario 的可复核流程。
5. 本地开发启动和测试命令。
6. 明确 truth matrix：
   - 已验证：本机、synthetic、packaged portable；
   - 已验证：真实SSD同主机与Windows 10 VMware virtual-host /
     cross-OS-instance handoff；
   - 未验证：不同物理Windows主机physical cross-host；
   - 已实现但有边界：commercial 5A opt-in synthetic/package Gate与
     deterministic PCAP parser；
   - 未完成：code signing、public binary、默认脱敏、external `cases_root`、
     authenticated/tamper-resistant approval和真实客户PCAP/主机验证。
7. source-only 声明和 MiniMax Key secret boundary。
8. 安全披露、贡献和许可证入口。

### 8.2 SECURITY

必须说明：

1. 仅限授权环境。
2. 当前为 Initial Full-Access Prototype / research preview。
3. 不接受公开 Issue 中粘贴 Secret、客户日志或真实 Evidence。
4. 漏洞报告的私密渠道占位策略；在没有公开 security contact 前，不伪造邮箱。
5. 客户数据与 MiniMax 的授权边界。
6. 公开源码不等于 binary、code signing 或 commercial production readiness。

### 8.3 CONTRIBUTING / CODE_OF_CONDUCT

贡献必须使用 synthetic fixtures，保持 Evidence ID、Audit、portable path、secret boundary 和 release claim truthfulness。行为准则采用 Contributor Covenant 2.1，并保留其 attribution 与 enforcement contact 的真实可执行边界。

## 9. Fresh-clone CI

新增 Windows GitHub Actions：

1. `source-audit`
   - checkout `fetch-depth: 0`；
   - 运行 Open Source Readiness 自动 Gate；
   - 上传 JSON / Markdown artifact；
   - `manual_review_required` 时在 job summary 固定显示 `NOT VISIBILITY-READY`；
   - 不使用 repository Secret。
2. `backend`
   - Python 3.11；
   - 安装 `backend[dev]`；
   - 运行 backend full tests 和 docs governance。
3. `frontend`
   - Node LTS；
   - `npm ci`；
   - UI-state tests；
   - production build。

portable build、live MiniMax、真实 process-kill、binary signing 和真实 SSD/cross-host 不在普通 pull request CI 中运行，继续属于独立重型或外部 Gate。

Workflow permissions 默认 `contents: read`，不使用 `pull_request_target`，不执行来自 fork 的 repository Secret。第三方 GitHub Actions 必须固定到完整 commit SHA，不能只使用可变 tag。Python 当前没有 hash-locked transitive requirements，该差异必须列为已知 limitation，不能把普通 CI 描述为 reproducible supply-chain build。

## 10. 验收标准

1. 审计器对 current tree 和 full reachable Git history 有 deterministic tests。
2. Secret 输出固定遮罩，报告不复制原始敏感值。
3. forbidden current/history artifact、private key、credential path、oversized/unreadable blob 均 fail closed。
4. placeholder、documentation IP、synthetic fixture 不产生错误 blocker。
5. third-party inventory 与人工复核缺口明确，不把 inventory 冒充 license pass。
6. README、SECURITY、CONTRIBUTING、CODE_OF_CONDUCT 和 Windows CI 已存在。
7. fresh-clone 可运行 source audit、backend、frontend 和 docs governance。
8. 本机 focused tests、backend full、frontend UI-state/build、docs governance 和 `git diff --check` 通过。
9. 生成当前仓库实际审计结果，未解决项保持 `manual_review_required` 或 `fail`。
10. 仓库仍为 private；没有 push、Release、binary 或 visibility change。

## 11. Visibility Gate

只有同时满足以下条件，才能向用户请求最终 visibility approval：

1. 自动审计 `status=pass`。
2. 第三方许可证、素材、commit metadata 和启发式客户标识完成人工复核并有签字/日期/evidence。
3. fresh-clone CI 通过。
4. README、SECURITY 和 release claims 经最终人工审阅。
5. source-only diff 和 Git history 处置方案获得用户确认。

本设计的完成不等于上述 Visibility Gate 已完成。

## 12. Claude post-hoc review 与 Codex 判断

2026-07-26 常规 Claude session 调用无 stdout/stderr 失败；随后使用 `SafeMode` 完成事后审查。Codex分类如下：

### 接受

1. **扫描面必须绑定计划公开 refs**：新增 `--publish-ref`、本地全 ref inventory、HEAD/remote-tracking divergence 和 visibility 前 `git ls-remote` 人工核对。
2. **普通 CI 的 manual 状态不能伪装为 readiness pass**：保留日常 CI exit 0，但 job summary 明确 `NOT VISIBILITY-READY`；最终 Gate 强制 `--fail-on-manual-review`。
3. **明确 patch-only Apache provenance**：当前不 vendoring Codex `.rs`；若未来加入上游源文件，另加 modification mapping Gate。
4. **记录 tags/notes/submodules/LFS/custom refs 的存在性**：低成本 inventory，不实现不必要的复杂解析器。
5. **CI action pin SHA 与最小权限**：接受。

### 拒绝

1. **把 allowlisted 大 fixture 从 blocker 降为 manual review**：拒绝。路径 allowlist 不能证明大 blob 内容安全；无法完整扫描时继续 fail closed。若未来确需大 fixture，应先用独立、可复核的 hash/provenance 设计扩展，而不是在 v1 放宽。
2. **把 unreachable Git objects 作为 public blocker**：拒绝。普通 clone/visibility 不直接暴露 unreachable objects；只记录 limitation，并由 clean push / GitHub remote refs 核对控制真实暴露面。

### 暂缓

1. **把合成 author email 改为真实身份**：属于求职署名与历史重写决策，不影响当前 source readiness 实现；在最终 visibility checklist 交给用户选择。
2. **完整多分支发布编排**：v1只支持声明 publish refs、枚举全部本地 refs和分叉告警，不做 push或发布计划自动化。

## 13. Deterministic Manual Review Ledger v1

### 13.1 目的与存放边界

自动 inventory 不能替代许可证、素材、commit metadata、legacy identifier
和 ref exposure 的人工判断。v1 使用外部 attestation ledger 关闭**精确的**
`manual_review` Finding：

```text
schema_version = traceusb.open_source_manual_review.v1
```

ledger 默认写入 ignored
`build/open-source-readiness/manual-review-ledger.json`，也可放在仓库外部。
仓库内未被 Git ignore 的输入或输出路径 fail closed。ledger 不得 commit、不得进入
public source archive，也不得作为公开 Release artifact；发布方应把最终 ledger
与审计报告保存在私有 release evidence 中。

该选择避免把 ledger 绑定到“包含 ledger 自身的 commit”形成自引用循环，也避免
reviewer identity 进入公开源码。

### 13.2 两阶段工作流

第一阶段在冻结候选上生成 pending template：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref <planned-ref> `
  --review-ledger-template-output build\open-source-readiness\manual-review-ledger.json `
  --json-output build\open-source-readiness\pre-review.json
```

第二阶段由人工逐项填写后消费同一 ledger：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref <planned-ref> `
  --review-ledger build\open-source-readiness\manual-review-ledger.json `
  --fail-on-manual-review `
  --json-output build\open-source-readiness\final.json `
  --markdown-output build\open-source-readiness\final.md
```

`--review-ledger` 与 `--review-ledger-template-output` 互斥。模板只包含
`manual_review` Finding；自动 blocker 和 warning 不允许进入 attestation
覆盖面。

### 13.3 Scope 与 Finding identity

ledger scope 精确绑定：

1. auditor schema；
2. 当前 HEAD；
3. resolved planned publish ref / object ID；
4. `max_blob_bytes` 等影响扫描结果的参数；
5. 当前全部 manual Finding `review_key` 集合的 canonical SHA256。

canonical JSON 固定为 UTF-8、sorted keys、compact separators、Unicode
不转义；消费时先 parse JSON 再 canonicalize，因此 LF / CRLF 和缩进不影响
ledger identity。scope mismatch、缺失/多余/重复 key 或 Finding metadata
不一致全部 fail closed，退出码为 `3`。

`OSR-0001` 只用于报告展示。权威人工关联键是全长 `review_key`；它由
`gate + rule_id + normalized path + location + full evidence SHA256`
canonical 派生。报告和模板均显示 `review_key`，但不显示原始命中值。

v1 继续遵守本设计的全部本地 reachable refs 扫描语义。最终人工复核期间应冻结
candidate/ref surface；本切片不把扫描面重构为 publish-only，也不弱化
non-publish ref 的显式复核。

### 13.4 Attestation entry

每个 entry 精确包含：

```text
review_key
gate / rule_id / path / location / evidence_fingerprint
disposition
reviewer
reviewed_at
rationale_code
evidence_refs
```

`disposition`：

1. `pending`：其他 attestation 字段必须为空，仍为
   `manual_review_required`。
2. `accepted_for_publication`：只关闭该 exact Finding。
3. `requires_remediation`：派生
   `manual_review_requires_remediation` reviewer-originated blocker，
   `status=fail` / exit `1`；它优先于 pending 的 exit `2`。

terminal entry 必须有 bounded reviewer、带时区 RFC3339 `reviewed_at`、
受控 `rationale_code` 和只允许 opaque identifier 的 `evidence_refs`。
v1 不接受自由文本 rationale、文件路径或 URL，避免把 Secret、客户标识或本机
路径复制进长期保存的 ledger。审计报告只显示 disposition、review key 和
attestation fingerprint，不显示 reviewer 或理由。

### 13.5 Status accounting

报告保留全部原始 Finding，不删除已接受项，并区分：

```text
manual_reviews_total
manual_reviews_resolved
manual_reviews_unresolved
manual_reviews_requires_remediation
```

兼容字段 `summary.manual_reviews` 等于 unresolved count。任何自动 blocker
始终不可由 ledger 降级；即使全部 manual Finding 被接受，当前 history blocker
仍会保持 `fail`。

### 13.6 非目标

1. 不提供通用 path/rule allowlist。
2. 不把 package license metadata 自动升级为法律结论。
3. 不重写历史、不创建 clean public repository、不决定 author identity。
4. v1 不提供 PKI/non-repudiation；如需签名 provenance，应作为独立 Gate。

### 13.7 Claude post-hoc review

Codex 先完成上述方案，再使用 Claude Code SafeMode 事后审查。处理结果：

1. **接受**：`review_key` 必须出现在报告；scope 绑定 scan 参数；JSON
   semantic canonicalization；`requires_remediation` 必须是 blocker；
   report 不输出 reviewer/rationale；全长内部 Evidence digest 派生 key；
   deterministic template、RFC3339 和 ignored output tests。
2. **部分接受**：Claude 建议把 attestation 面改成 publish-ref reachable only。
   本切片不改变既有“全部本地 reachable refs”安全基线，也不扩大为扫描架构
   重构；删除了额外、冗余的 local-ref fingerprint，继续用 exact manual set
   和既有 ref Findings 使变化显式失效。
3. **加强**：将自由文本 rationale 改成受控 `rationale_code`，并限制
   `evidence_refs` 为 opaque identifiers，从源头减少 attestation 二次泄露。

## 14. Clean public history strategy A

2026-07-28 用户批准独立clean public history：

- 原private development repository/history保留为permanent private archive，不做
  rewrite，也不存在未来直接转public的路径；
- 首次公开candidate从冻结source commit只迁移tree/blob object closure，在全新repo
  形成single root commit；
- local builder不得配置remote、push、visibility或Release，不得删除existing output；
- source/candidate tree equality之外，还必须验证target object-set exact equality，
  证明没有多余private object；
- final candidate仍须用户确认public author identity、authorized human Ledger、
  fresh validation与最终visibility批准。

canonical design：
`docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md`。

operator runbook：
`docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md`。

## 15. 2026-08-09 当前 clean-history probe 结果

当前冻结 commit 已完成离线 clean public-history probe，未配置 remote、未 push、未改变仓库 visibility。
evidence 为 build/open-source-readiness/20260809-clean-public-history-v2/evidence.json，SHA256=
44B8E34C4B2C9319C7EA44511AC144299CED6603E23DF014C5B2A76F946EEC78，status=probe_built，
build_id=CPH-e9a34a73e9ca。candidate single-root、tree/object-set exact、one-ref、remote/
alternates/reflog absent、fsck strict 与 clean worktree 均通过。

probe 使用 placeholder identity，publication_identity_confirmed=false、visibility_ready=false；
candidate readiness=manual_review_required（blockers=0、manual_reviews=13、warnings=83）。private full-history
audit 仍有 known-customer blocker 与 103 条人工复核。该结果只证明离线 builder 能生成隔离 candidate，不替代
public author identity、authorized human Ledger、法律/许可证判断、fresh final validation、remote/push/
visibility 或 binary 发布批准。
