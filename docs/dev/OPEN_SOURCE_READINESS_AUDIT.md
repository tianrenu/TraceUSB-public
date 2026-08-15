# Open Source Readiness Audit

## 1. Snapshot

- Date: 2026-07-26
- Branch: `codex/github-open-source-productization`
- Planned publish ref for this audit: `HEAD`
- Audit schema: `traceusb.open_source_readiness.v1`
- Result: **fail / NOT VISIBILITY-READY**
- Repository visibility: private（本切片未修改）
- Release boundary: source-only（未发布 binary）

Machine-readable 和 Markdown 报告由以下命令生成到 ignored `build/`：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref HEAD `
  --json-output build\open-source-readiness\report.json `
  --markdown-output build\open-source-readiness\report.md
```

## 2. 自动审计结果

当前开发工作区实际结果：

```text
status=fail
blockers=1
manual_reviews=92
warnings=62
```

唯一自动 blocker 是：

> reachable Git history 中存在一个已知禁止公开的真实调查标识 fingerprint。

审计器和报告不保留该标识原值。current tree 已迁移为 RFC 5737 documentation ranges，但删除或替换 current file 不能删除历史 blob。该 blocker 在 history remediation 或 clean public history 方案获得用户批准并执行前不能降级。

## 3. Current tree sanitation

已将旧 synthetic scenarios、tests、UI placeholders、specs 和 smoke fixtures 中的 live-routable IPv4 迁移到：

- `192.0.2.0/24`
- `198.51.100.0/24`
- `203.0.113.0/24`

current candidate tree 的 IPv4 heuristic 复核后，只剩 Runtime build 中的四段数字 clang resource/toolchain version；它不是网络标识，审计器按 warning 记录，不按 public IP 处理。

本轮没有把真实调查复盘、客户 Case、日志、截图或原始 Evidence 加入 samples。

## 4. Git exposure surface

2026-07-26 只读核对结果：

```text
git ls-remote origin:
  HEAD -> origin main
  refs/heads/main -> one remote branch

local refs:
  13 local heads
  1 remote-tracking ref
  2 refs/codex/turn-diffs custom refs

origin/main...HEAD:
  origin_only=0
  head_only=131
```

因此，本地 `git rev-list --objects <all local refs>` 与当前 GitHub remote exposure 并不相同：

- 直接把现有 private repository 改为 public，只会暴露 GitHub 服务器现有 refs，但当前 remote main 不包含最新开发；
- `git push --all` 会把多条本地开发/归档分支加入暴露面，不能作为默认发布动作；
- 最终发布前必须重新运行 `git ls-remote origin`，明确选择的 public ref/history，并与审计报告一致。

本切片不 push、不删除 refs、不重写 history、不修改 visibility。

## 5. Dependency / license inventory

### npm lock

`frontend/package-lock.json` 当前 inventory：

```text
packages=157
missing_license_metadata=0
MIT=139
ISC=13
Apache-2.0=2
BSD-3-Clause=2
CC-BY-4.0=1
```

其中 `caniuse-lite` 的 CC-BY-4.0 data attribution 需要在最终人工许可证审计中确认。package metadata 不等于完整许可证结论。

### Python

`backend/pyproject.toml` 声明 9 个 Runtime direct dependencies 和 `pytest` dev dependency；packaging 另使用 PyInstaller。当前没有 hash-locked Python transitive set。

本机 installed metadata snapshot 主要包含 MIT、BSD、Apache-2.0、MPL-2.0、PSF、0BSD、Zlib、CC0 等许可证，以及 PyInstaller 的 GPLv2-or-later special exception。该 snapshot 会随 resolver 和时间变化，不能替代 fresh environment 的最终审计，也不能替代 binary payload 许可证 Gate。

### Codex-derived Runtime

source-only tree 不 vendoring OpenAI Codex `.rs` source，只跟踪：

- pinned upstream commit lock；
- TraceUSB source patch；
- cargo-xwin patch/license；
- root `LICENSE` / `NOTICE`；
- `THIRD_PARTY_NOTICES.md`。

公开 Windows binary 仍是独立未完成 Gate。

## 6. Manual review queue

1. **History remediation**：已知真实调查标识 blocker；需要用户选择保留并清洗历史，或建立 clean public history/repository。
2. **Legacy public IPv4**：reachable history 中旧 synthetic fixture 使用过 live-routable public IP；current tree 已迁移，历史仍需人工分类/处置。
3. **Commit identity**：历史 author email 使用合成身份；用户需决定求职作品集是否保留匿名署名。
4. **Remote refs**：最终以 GitHub `ls-remote` 为准，不能默认 push all local branches/custom refs。
5. **Python/npm license**：完成 exact resolved set、NOTICE/attribution 和兼容性复核。
6. **Assets**：当前没有 public screenshot/GIF/font portfolio asset；未来加入时必须记录来源和许可证。
7. **Fresh-clone CI**：workflow 已建立，但在本分支 commit/push 前没有 GitHub Actions 远端运行证据。
8. **Final claim review**：README、SECURITY、source-only 与 verified/pending truth matrix 仍需最终人工审阅。

## 7. Local clean-clone evidence

在 ignored `.traceusb-verify-tmp/` 下对commit `78aca2c`执行local clean single-branch clone，验证：

```text
fresh status = clean
docs governance = pass
open-source focused = 10 passed
fresh audit = fail / 1 blocker（与已知history blocker一致）
```

首次fresh clone的Windows checkout将TS/TSX转换为CRLF，暴露4个UI-state source regex只接受LF。该问题不是产品Runtime失败，但会让`windows-latest` CI误报。测试regex已改为`\r?\n`，随后在原工作区与CRLF fresh clone分别复验：

```text
frontend UI-state = 107 passed
frontend production build = pass
```

fresh clone目录已清理，没有形成第二个长期项目目录。GitHub remote Actions仍未运行，因为本切片不push。

## 8. Decision boundary

当前结果不能用于请求 repository visibility change。只有满足
[`docs/operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md`](../operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md)
并由用户最终批准后，才能进入外部发布动作。

## 9. Manual Review Ledger capability

2026-07-26 已新增 `traceusb.open_source_manual_review.v1` deterministic
attestation contract：

- `--review-ledger-template-output` 生成与 HEAD、publish ref、scan parameters
  和 exact manual Finding set 绑定的 pending template；
- `--review-ledger` 消费 ignored / external ledger；
- exact `review_key` 关闭单项人工复核，原 Finding 仍保留在报告；
- `accepted_for_publication` 计入 resolved；
- `requires_remediation` 形成 reviewer-originated blocker；
- malformed、stale、missing、duplicate、unknown 或 tracked-path ledger fail
  closed；
- 报告不复制 reviewer、rationale 或本机 ledger path，只保存 attestation /
  ledger SHA256。

该能力只是人工队列的可审计消费机制，不代表当前92项既有队列已完成复核，也不
处理 reachable history 中的自动 blocker。最终 ledger 必须在冻结、clean 的
planned public commit 上重新生成；开发中 dirty-tree template 不是发布证据。

实现提交 `5fb1f5c` 后的 clean-tree复核：

```text
status=fail
blockers=1
manual_reviews=92
warnings=62
working_tree_clean=true
pending_template_entries=92
```

因此 ledger 切片没有改变 Visibility Gate 结论；它只是把92项人工队列从
“只能看报告”升级为exact、可失效、可审计的attestation输入。

## 10. Third-Party Review Evidence Pack

实现提交`ab03cb0`后，在clean tree使用Windows CPython 3.11重新执行private
resolver capture和offline sanitized pack：

```text
capture_id=TPPY-48dbafb444d2
resolver_entries=46
pack_id=TPRP-d80f5a990cac
status=manual_review_required
blockers=0
manual_reviews=6
python_components=45
python_missing_license_metadata=22
npm_components=157
npm_missing_integrity=137
tracked_assets=0
working_tree_clean=true
```

三项Codex source-only hash mapping全部match；四项binary/license/notice hash
保持`release_only_future_binary_gate`。Sanitized JSON/Markdown未复制raw
index/file URL、本机绝对路径或测试credential。

该pack可以作为aggregate Python/npm Manual Review Finding的单个
`evidence_ref=TPRP-d80f5a990cac`，但当前没有真实reviewer签字，不得把它解释为
license approval。clean Open Source audit仍为
`fail / 1 blocker / 92 manual / 62 warnings`。

## 11. Clean public history strategy A

2026-07-28 用户批准strategy A：建立独立clean public history，保留现有private
development history为permanent private archive，不执行rewrite。

在ignored隔离目录对source commit
`4698d238c3c2a1888c37c83029cf378a6f884fb3`完成feasibility probe：

```text
probe root commit=414180d2571fd6d393de32fb49c13823ef9804f7
source/probe tree=a514d4303e5f74f05f948dd50ba8ed0dd57e9db0
tree exact match=true
commit count=1
remote count=0
probe status=clean
```

同一auditor对比：

```text
private source: fail / 1 blocker / 94 manual / 73 warnings
clean probe:    manual_review_required / 0 blockers / 6 manual / 72 warnings
```

结果证明已知customer identifier blocker属于private reachable history，不属于冻结
current tree；clean history可以隔离该blocker。remaining 6项仍包括probe author、
current-tree synthetic hostname与Python/npm/asset license review，不能自动签字。

随后实现`traceusb.clean_public_history.v1` builder，并增强既有auditor：

- builder只迁移tree/blob object closure；
- single-root candidate验证tree、ls-tree与object-set exact equality；
- Git object/config环境隔离；
- replace/graft/shallow/partial/promisor/alternate/submodule/symlink/LFS fail closed；
- exact LFS pointer inventory不再把scanner源代码中的signature字符串误报为LFS文件；
- numeric toolchain version不再让auditor源文件自触发public IPv4 manual finding。

canonical design与operator流程：

- `docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md`
- `docs/operator/CLEAN_PUBLIC_HISTORY_RUNBOOK.md`

该probe仍使用placeholder identity，不是final candidate。public author identity、
authorized human Ledger、fresh candidate validation、push和visibility仍未完成。

## 12. Builder v1 real-tree probe与fresh validation

source实现提交：

```text
416e0697ce32992dc51405d28ca8866f217716fd
feat(release): build isolated clean public history
```

在clean source commit上运行tracked builder：

```text
build_id=CPH-9b0a65495947
status=probe_built
source_tree=8dd65afd207d76da13406a4a705b40513cc9fc58
candidate_commit=49ef04b0e34f629194ea131932f1feb4f8c99ad2
candidate_tree=8dd65afd207d76da13406a4a705b40513cc9fc58
object_count=682
object_set_exact=true
single_root=true
remote_count=0
readiness=manual_review_required / 0 blockers / 5 manual / 72 warnings
```

remaining 5项为placeholder commit author、明确synthetic Windows hostname、
asset/npm/Python license review；LFS pointer inventory为0。

fresh candidate执行：

```text
backend full=1680 passed, 1 warning
npm ci=157 packages
frontend UI-state=120 passed
frontend build=pass (existing large-chunk warning)
docs governance=pass
portfolio assets=pass / 5
git fsck --full --strict=pass
candidate worktree=clean
candidate refs=only refs/heads/main
candidate remotes=0
```

source-only archive：

```text
entries=685
bytes=3120040
forbidden_entries=0
SHA256=58c226d0306b34ed0563044d08839d5fa30b84e31af4e4e1445450f9dfc6a9c0
```

private validation evidence：

```text
build/open-source-readiness/clean-history-probe-416e069-v1/
fresh-validation SHA256=
56b6267c754a638030093ef72e9a96af3c060d3e51885b915ce857b79b03a2fa
```

该结果关闭local deterministic builder/fresh-candidate工程切片，不关闭public
identity、human Ledger、GitHub remote CI、push、visibility或binary Gate。

## 13. 2026-08-03 historical local probe（superseded by §14）

为避免复用旧 HEAD 绑定的证据，本轮在 clean detached worktree 上以冻结 commit
`bf1e45d2ff382926d0644e85bdc9171dbc458d96` 重新运行：

### Private full-history audit

```text
status=fail
blockers=1
manual_reviews=103
warnings=84
```

证据：`build/open-source-readiness/current-head.json` 与 `.md`。唯一 blocker 仍为
private reachable history 中的已知禁止公开历史调查标识 fingerprint；不得通过人工
Ledger 降级或把 private archive 直接改为 public。

### Clean-history probe

```text
status=probe_built
build_id=CPH-b8d9819eba88
candidate=a6f54ea390349afcd2ac243d62cce0b9c9ac95ba
tree/ls-tree/object-set exact=true
single_root=true refs=1 remotes=0 fsck_full_strict=true
readiness=manual_review_required blockers=0 manual_reviews=13 warnings=83
```

完整证据目录：`build/open-source-readiness/clean-history-probe-bf1e45d-v1/`。该目录是
ignored local probe，不是 final candidate；placeholder identity 不得用于公开 root commit。

### Third-party refresh

旧 pack 不再复用。probe candidate 上重新运行 private pip dry-run capture：

```text
capture_id=TPPY-0149240f71ef
report_packages=46
pack_id=TPRP-645a8173ac2d
status=manual_review_required
blockers=0
manual_reviews=7
python_components=45
npm_components=157
npm_missing_integrity=137
python_missing_license_metadata=22
tracked_assets=5
```

raw capture 仅保留在 candidate 的 ignored `build/`；sanitized pack 不复制 index/file URL、
绝对路径或环境变量值。该 pack 仍是人工许可证/归属复核输入，不是法律结论。

### Source-only surface

probe archive：`813 entries / 3,897,267 bytes / 0 forbidden`，SHA256=
`47aee2a62d89d02df7b80faed0158b6dd45d114a9d110255e698236f3a3efba7`。docs governance 与
portfolio validator 均 pass。当前 slice 仍停在 local deterministic / external Gate blocked：
不生成 final `candidate_built`，不填写 human Ledger，不运行 push、visibility change、
GitHub remote CI 或 binary release。

## 14. 2026-08-03 current source-only refresh

为避免旧 HEAD 证据被误读为当前结果，本轮在 clean private worktree 的冻结 source
commit `972f33c0dbcf45de7fb5daa65e17ebdf3e5e4372` 上重新生成了以下本地 evidence；不改
private history，不执行 remote、push、visibility 或 binary 动作。

### Private full-history audit

```text
status=fail
head=972f33c0dbcf45de7fb5daa65e17ebdf3e5e4372
blockers=1
manual_reviews=103
warnings=84
report_sha256=52d7472c48b2769cfb9067f9e89993375f25df2871057e88696868468149c6e0
```

证据：`build/open-source-readiness/refresh-972f33c/private-full-history.{json,md}`；
唯一 blocker 是 `OSR-0108 known_customer_identifier`，位于 private reachable history，
不能由人工 Ledger 降级。`source_only_boundary=pass`、`public_repository_surface=pass`。

### Clean-history placeholder probe

```text
status=probe_built
build_id=CPH-365863510a49
source_commit=972f33c0dbcf45de7fb5daa65e17ebdf3e5e4372
candidate=5d0cdb3768f2e89be421157117a3c29a27fb3c42
tree=887f5bba151960be3c45b6c6040dd0e5ce860d71
tree/ls-tree/object-set exact=true
single_root=true refs=1 remotes=0 fsck_full_strict=true
readiness=manual_review_required blockers=0 manual_reviews=13 warnings=83
```

完整证据目录：`build/open-source-readiness/clean-history-probe-972f33c-v1/`。这是
placeholder probe，不是 final `candidate_built`；public identity、human Ledger、GitHub
remote CI 与 visibility 仍未完成。

### Third-party refresh

probe candidate 上 fresh resolver capture 与 sanitized pack：

```text
capture_id=TPPY-f10856d3c093
report_packages=46
pack_id=TPRP-0e5a37932adb
status=manual_review_required
blockers=0
manual_reviews=7
python_components=45
npm_components=157
npm_missing_integrity=137
python_missing_license_metadata=22
tracked_assets=5
```

raw capture 仅保留在 candidate ignored `build/`；pack 不复制 index/file URL、绝对路径或
环境变量值。pack 仍是人工许可证/归属复核输入，不是法律结论。

### Source-only surface

candidate source archive=`815 entries / 3,904,503 bytes / 0 forbidden`，SHA256=
`0df64572c8e7f7d96e483a3f963bf4357a1453fd4c8c55569a87d9babb14688f`。candidate docs
治理与 portfolio validator 均 pass。当前结果仍是 local deterministic / external Gate
blocked：不填写 human Ledger、不生成 final `candidate_built`、不运行 GitHub remote CI、
push、visibility change 或 binary release。

## 15. 2026-08-05 Current-HEAD source-only readiness delta

本轮针对 checkout `codex/github-open-source-productization` 冻结的 evidence source HEAD=`a92dd4fbe310a0f8ecd8d8312f824f2d215a37ea`
重新生成 private full-history audit，并用当前 HEAD 构建 offline single-root placeholder clean-history probe。
这是一项恢复锚点与旧 snapshot 的 delta refresh，不修改 private history，也不把 probe 变成公开候选。

### Private worktree audit

```text
status=fail
head=a92dd4fbe310a0f8ecd8d8312f824f2d215a37ea
blockers=1
manual_reviews=103
warnings=84
audit_json_sha256=85555c3b326c29e757d672e3020e10d4d20840908e17783609dfaf4fcfcd23cf
```

唯一 blocker 仍是 reachable private history 中的 `known_customer_identifier` fingerprint；报告不保留原值，
不能由 Manual Review Ledger 降级。当前 tree 的 source-only 与 public repository surface 仍为 pass。

### Current-HEAD clean-history probe

```text
status=probe_built
build_id=CPH-3b699060c5cc
source_commit=a92dd4fbe310a0f8ecd8d8312f824f2d215a37ea
candidate_commit=bae29e239fe316460c48ec2d5f97f8620c0df7c5
candidate_tree=a9c2619f70423d45ec67f87937db9463828653c8
tree/ls-tree/object-set exact=true
single_root=true refs=1 remotes=0 fsck_full_strict=true
publication_identity_confirmed=false
remote_actions_performed=false
visibility_ready=false
readiness=manual_review_required blockers=0 manual_reviews=13 warnings=83
```

`clean-history-evidence.json` SHA256=`0af54a43b83cd232754cdd236b8026c961904d6b11cb9a093bb89906778e49c0`；candidate
`pre-review.json` SHA256=`1c0eac2ef389ba2624210571b2a4a34dc3e0eff8d90db9478574162d3c8f8080`。单根 probe 消除了私有
reachable history blocker，但 candidate 仍有 13 项人工复核和 83 项 warning，不能称为 visibility-ready 或 final
candidate；placeholder identity 不得用于首次公开 root commit。

### Delta evidence and focused Gate

机器可读 delta：`build/release-hardening/current-head-source-readiness-delta-20260805/delta.json`，SHA256=
`57a0fd07bfa5b5f66e30bca4242b674d3e7d86a2a83567abc18f45a7ef96ab0a`；人类摘要 `delta.md` SHA256=
`003f91eb3477d924f85828124d3f4da5c5616268ab5ef673eac7692326615684`。Focused command：

```text
python -m pytest -q backend/tests/test_open_source_readiness.py backend/tests/test_clean_public_history.py backend/tests/test_third_party_review_pack.py backend/tests/test_docs_governance.py
69 passed in 49.72s
exit=0
```

日志 SHA256=`bbdf033fc91d125d5e02813e35365dde177938840f0722fafec46fdc0c928d0e`。`compileall`、docs governance、
portfolio validator 与 `git diff --check` 均为 exit 0。

### 约束

本轮未重写、filter、rebase、squash 或删除 private history；未配置 candidate remote、未运行 `git ls-remote`、未
push、未修改 GitHub visibility、未创建 Release、未发布 executable/portable ZIP/unsigned binary，也未代替用户选择
public identity 或填写 human Ledger。该结果仅支持 local deterministic delta/probe；full backend、live MiniMax、真实客户、
physical cross-host、code signing 与 public binary 仍不在本 Gate 内。

## 16. 2026-08-15 Current-HEAD source-only readiness refresh v2

本轮先把新增Windows Event test fixture中的两个hostname改为明确`TRACEUSB-*-SYNTHETIC`标识，避免把本来已知的
synthetic数据扩大为clean candidate人工复核项；定向tests=`2 passed / 1 warning`。随后冻结source HEAD=
`28e30fced7521ab29332d401a82e065a8d0e0609`，在detached clean worktree重新执行private audit与offline
single-root placeholder probe。未修改private history或产品运行时语义。

### Private full-history audit

```text
status=fail
head=28e30fced7521ab29332d401a82e065a8d0e0609
blockers=1
manual_reviews=105
warnings=85
audit_json_sha256=a093454b370cf4856c5b39715cf0a692414f8865dd455fe26e8f74fa05575136
```

唯一blocker仍是reachable private history中的`known_customer_identifier` fingerprint，报告不保留原值且不能由
Manual Review Ledger降级。相对2026-08-09 private snapshot增加的manual/warning来自后续reachable test/history，
不改变“现有private history不得直接公开”的结论。

### Clean-history placeholder probe

```text
status=probe_built
build_id=CPH-0d6ff8dab04a
source_commit=28e30fced7521ab29332d401a82e065a8d0e0609
candidate_commit=2d82a774ec8222cd2b33e3a28002b8038c082114
candidate_tree=50266b018ee1edb4b7c67ea517925b5fcb4bcf95
tree/ls-tree/object-set exact=true
single_root=true refs=1 remotes=0 fsck_full_strict=true
readiness=manual_review_required blockers=0 manual_reviews=13 warnings=84
publication_identity_confirmed=false
remote_actions_performed=false
visibility_ready=false
```

clean evidence JSON SHA256=`3abdf83ee70d47d870ea9e2039f026e1e92879ea6421bd08c3440b9b5c481f86`；
candidate pre-review JSON SHA256=`409e37510e3dc171f16f8d5eeae808b60f365cb01c665ee23c78b0c25bd921d1`。
candidate的13项manual review已回到2026-08-09基线数量，third-party/provenance三项manual fingerprint保持exact不变；
新增的一项warning是synthetic secret-exclusion test触发的explicit placeholder warning，不是blocker或manual review。

### Source surface与delta evidence

candidate docs governance与portfolio validator均pass。`git archive` source inspection结果：

```text
archive_file_count=895
archive_size_bytes=4623130
archive_forbidden_count=0
archive_sha256=f405a2908cac6d5c0e6ee95f70fd5dca3801cd6cc434af9488c4ed9f9befcfaf
```

机器可读delta位于
`build/release-hardening/current-head-source-readiness-delta-20260815-v2/delta.json`，SHA256=
`bc8d01c16e71cedaae562058e17c1e983a84c90fe950bc328a944bfc3dc4962a`；它确认private blocker count保持1、
clean candidate blocker为0、manual count回到13、third-party fingerprints不变、single-root/ref/remote/fsck与archive
Gate通过。

Focused command：

```text
python -m pytest -q backend/tests/test_open_source_readiness.py backend/tests/test_clean_public_history.py backend/tests/test_third_party_review_pack.py backend/tests/test_docs_governance.py
69 passed
```

compileall、source/candidate docs governance、source/candidate portfolio validator、archive inspection与
`git diff --check`均通过。本轮未调用network、MiniMax或Claude Code，未读取ignored secret/env value，未填写human
Ledger，未配置remote，未运行push/visibility/Release/binary动作。该结果只是local deterministic probe，不是final
public candidate、visibility批准或许可证法律结论。
