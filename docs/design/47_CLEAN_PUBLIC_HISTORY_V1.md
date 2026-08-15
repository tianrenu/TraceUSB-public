# Clean Public History Builder v1

## 1. 目标

TraceUSB 当前 private development history 中存在禁止公开的历史调查标识。
current tree 已完成清理，但删除 current file 不能删除 reachable history blob。

2026-07-28 用户批准 strategy A：

> 首次 GitHub source-only 发布建立独立 clean public history；保留现有 private
> development history，不在原仓库执行 rewrite。

本切片把该决策固化为一个 deterministic、offline、fail-closed 的本地 builder。
builder 从一个冻结的 private source commit 复制 **tree/blob object closure**，在
全新 Git repository 中创建single root commit。它不复制 source commit、parent、
tag、note、ref、reflog、remote、alternates 或 unreachable object。

本切片只生成本地 candidate/probe，不执行：

- GitHub repository 创建；
- remote 配置；
- push；
- visibility change；
- Release；
- Windows binary 发布；
- human Manual Review Ledger；
- public author identity 代选。

## 2. Source of truth 与生命周期

### 2.1 发布前

- `D:\Projects\TraceUSB` private repository 继续是开发 source of truth。
- clean public candidate 只能由明确的 full SHA-1 source commit 生成。
- candidate 每次写入一个新的、此前不存在的 output directory；builder 不删除或
  覆盖已有目录。
- probe identity 只用于本地 feasibility/tests，不是发布身份。

### 2.2 首次公开后

- clean public repository 成为新的公开开发主线。
- 原 private repository 作为 **permanent private archive** 保存；其中已知历史
  blocker 不存在未来直接改为 public 的路径。
- v1 不维护两套长期活跃历史，不做自动双向同步，不从 private history
  `cherry-pick`、`push --mirror` 或 `push --all`。
- 若以后确有未公开增量需要迁移，只能另写 one-way content patch 设计，并重新经过
  current-tree/history/readiness Gate。

## 3. 为什么不用其他方案

### 3.1 拒绝 rewrite existing history

`git filter-repo`、interactive rebase、全历史 squash 会改写已有 refs、commit
identity 和回滚边界。当前没有必要为公开源码破坏 private development archive。

### 3.2 拒绝同仓库 orphan branch

同一 object database 仍保存 private history；操作员容易误用 `push --all`、
`push --mirror` 或错误 ref。即使 Git 普通 push 只发送目标 ref reachable objects，
这种方案也不能提供清晰的物理隔离和最小错误面。

### 3.3 拒绝 shared clone / alternates

`git clone --shared`、`--reference`、`objects/info/alternates` 或
`GIT_ALTERNATE_OBJECT_DIRECTORIES` 会让 candidate 隐式依赖 private object store，
不能证明独立，也可能在后续维护中失效。

### 3.4 拒绝 archive + add 作为 authority

`git archive` 解压后再 `git add` 会经过工作区 mode、line ending、attributes 和
filter。Windows 与 Linux 的 checkout 行为可能不同。v1 直接复制 source
tree/blob object closure，并以 object-set equality 证明内容与隔离。

## 4. 输入 contract

实现：

```text
scripts/build_clean_public_history.py
```

必填输入：

| 参数 | 约束 |
|---|---|
| `--source-repo` | non-bare Git worktree；tracked/untracked status clean |
| `--source-commit` | 40位 immutable SHA-1 commit；不接受 branch、tag 或 abbreviated SHA |
| `--output-dir` | 此前不存在；不得位于 source `.git` 内；若位于 source worktree 内必须被 ignore |
| `--evidence-output` | candidate 外部、此前不存在的 JSON 路径 |
| `--readiness-output-dir` | candidate 外部、此前不存在；保存 auditor JSON/Markdown/ledger template |
| `--branch` | v1 固定 `main` |
| `--author-name` | 无控制字符的非空 public Git name |
| `--author-email` | syntactically valid public Git email |
| `--commit-date` | timezone-aware RFC3339 |
| `--commit-message` | 非空单行 root commit message |

`--allow-placeholder-identity` 只能生成 `probe_built`。当 name/email 命中
`probe`、`test`、`synthetic`、`.invalid` 或 `.example` 等 placeholder 规则时，
没有该显式开关必须拒绝。即使带开关生成成功，也必须满足：

```text
visibility_ready=false
publication_identity_confirmed=false
```

final operator workflow 不得把 `probe_built` 当成 candidate approval。

非placeholder identity必须同时提供`--confirm-public-identity`，显式证明operator
确认该name/email用于public root commit。placeholder与该开关组合必须拒绝。

## 5. Source fail-closed preflight

builder 在任何 target object import 前验证：

1. source 是 non-bare worktree，status clean；
2. Git object format 为 SHA-1；
3. source commit 是 full SHA-1，存在且为 commit；
4. `source_commit^{tree}` 可解析；
5. 无 `refs/replace/*`；
6. 无 non-empty `.git/info/grafts`；
7. 不是 shallow repository，且无 non-empty `.git/shallow`；
8. 无 `extensions.partialClone`、`remote.*.promisor`、
   `remote.*.partialclonefilter` 或 `.promisor` pack；
9. source object store 无 alternates；
10. target tree 无 gitlink/submodule mode `160000`；
11. target tree 无 symlink mode `120000`；
12. target tree 无 exact Git LFS pointer blob；
13. tree closure 只包含 `tree` / `blob`；
14. closure 中每个 object 都能在 `GIT_NO_LAZY_FETCH=1` 下本地读取。

遇到任何 unsupported 状态立即失败，不降级为 warning。

## 6. Git environment isolation

所有 Git subprocess 使用 builder 创建的受控环境：

- 删除继承的全部 `GIT_*` 变量；
- `GIT_CONFIG_NOSYSTEM=1`；
- `GIT_CONFIG_GLOBAL=<os.devnull>`；
- `GIT_CONFIG_SYSTEM=<os.devnull>`；
- `GIT_TERMINAL_PROMPT=0`；
- `GIT_NO_LAZY_FETCH=1`；
- `GIT_NO_REPLACE_OBJECTS=1`；
- `GIT_LFS_SKIP_SMUDGE=1`。

candidate local config 固定：

```text
core.autocrlf=false
core.logAllRefUpdates=false
commit.gpgSign=false
tag.gpgSign=false
fetch.fsckObjects=true
receive.fsckObjects=true
transfer.fsckObjects=true
```

v1 不支持 GPG/SSH commit signing。签名会引入 key、agent、平台和 operator identity
依赖，不属于 source-history isolation Gate。

## 7. Object-only build

1. `git init --object-format=sha1 --initial-branch=main` 创建空 repository。
2. 使用 source tree OID 枚举 exact tree/blob closure。
3. 将显式 object OID list 传入 `git pack-objects --stdout`，把 non-thin pack
   交给 target `git unpack-objects -r`。
4. import 后立即断言 target object set 与 source closure exact equality。
5. 使用 `git commit-tree <source_tree_oid>` 创建无 parent root commit。
6. author/committer identity 与 date 完全来自显式 CLI；不读取 global config。
7. `git update-ref refs/heads/main <root_commit> <zero_oid>`；
   `HEAD` 绑定 `refs/heads/main`。
8. `git reset --hard HEAD` 只负责 materialize worktree；verification 不从 checkout
   重新 `git add`、rehash 或 rederive tree。

## 8. Candidate verification

builder 必须全部验证：

```text
candidate_tree_oid == source_tree_oid
candidate_commit_count == 1
candidate_root_parent_count == 0
candidate_refs == {"refs/heads/main": candidate_commit_oid}
candidate_remote_count == 0
candidate_alternates_absent == true
candidate_reflog_absent == true
candidate_packed_refs_absent == true
candidate_status_clean == true
candidate_ls_tree_bytes == source_ls_tree_bytes
candidate_object_set == source_tree_closure + root_commit
candidate_identity == explicit CLI identity
git_fsck_full_strict == pass
```

object-set equality 使用：

```text
git cat-file --batch-all-objects --batch-check
```

它比 tree match 更强：tree match 只证明 reachable content 一致，object-set
equality 还证明 candidate object database 没有多余 private object。

## 9. Readiness integration

candidate 使用自身 tracked auditor：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo . `
  --publish-ref refs/heads/main `
  --review-ledger-template-output <external-path> `
  --json-output <external-path> `
  --markdown-output <external-path>
```

builder 只在：

```text
auditor_exit_code == 0
blockers == 0
repository.local_refs == refs/heads/main only
repository.head == candidate_commit_oid
repository.working_tree_clean == true
```

时生成 `candidate_built` 或 `probe_built` evidence。

`manual_review_required` 是可接受的 builder 结果，但不是 visibility-ready。
最终仍须完成authorized human Manual Review Ledger，并以
`--fail-on-manual-review` 重新运行 Gate。

## 10. Evidence schema

builder evidence：

```text
traceusb.clean_public_history.v1
```

最少包含：

- `status = candidate_built | probe_built`；
- source commit/tree；
- candidate commit/tree；
- branch；
- source/candidate path、tree/object counts；
- object-set、single-root、refs、remote、alternates、reflog、fsck、status结果；
- Git version；
- author identity SHA256 fingerprint；
- `publication_identity_confirmed`；
- readiness report/template SHA256 与summary；
- `remote_actions_performed=false`；
- `visibility_ready=false`；
- limitations。

evidence 不记录本机绝对路径、raw email、Secret、remote URL 或客户标识。

## 11. 验收测试

focused tests 至少覆盖：

1. two-commit source 只迁移 latest tree，不带 old commit/blob；
2. source/candidate tree与ls-tree exact match；
3. candidate object set exact equality；
4. one root commit / one ref / no remote / no alternates / no reflog；
5. dirty source拒绝；
6. existing output/evidence/readiness目录拒绝；
7. abbreviated/mutable ref、invalid identity/date/message拒绝；
8. placeholder identity无显式probe开关拒绝；
9. source Git object environment injection不影响builder；
10. replace/graft/shallow/partial/promisor/alternate拒绝；
11. submodule/symlink/LFS pointer拒绝；
12. target多余object注入后verification失败；
13. readiness blocker非0时拒绝完成；
14. evidence不包含本机绝对路径或raw email。

真实 TraceUSB frozen commit 另运行：

- source private-history auditor；
- clean candidate auditor；
- focused/full backend；
- frontend UI-state/build；
- docs governance；
- source archive inspection。

## 12. Claude post-hoc review 与 Codex判断

本次属于不可逆发布路线的重大决策，Codex先完成proposal与probe后，仅调用一次
Claude Code SafeMode事后审查。

### 接受

- tree match不足以证明object store无多余object，增加object-set equality；
- 清理Git object/config环境变量；
- partial/promisor/shallow/replace/graft fail closed；
- single ref、identity、fsck、reflog与packed refs机器断言；
- explicit object-list pack，正确性仍由object equality兜底；
- private history表述为permanent private archive；
- checkout不参与tree authority。

### 部分接受

Claude称普通`git bundle`、`push --mirror`会按整个object store传播
unreachable object。该表述不准确；两者仍以指定refs/revisions的reachable
closure为核心。但 candidate `.git` 可能被复制或误操作，object-set equality仍是
低成本、高信度的隔离证明，因此保留此强化。

### 暂缓

- one-way private-to-public patch workflow；
- signed root commit；
- public remote创建与首次push。

以上都不属于v1 local builder，且不能在public identity、human Ledger和最终用户
批准前实施。

## 13. 2026-08-09 当前 probe evidence

当前 source commit 773de88f191f11002e3678b94f8d468573afa357 已成功生成 probe_built single-root candidate。
evidence=build/open-source-readiness/20260809-clean-public-history-v2/evidence.json，SHA256=
44B8E34C4B2C9319C7EA44511AC144299CED6603E23DF014C5B2A76F946EEC78，candidate commit=
420661bf9d22642a83ba8ef9204f246f26ddfa30，tree=81b2d20af03aa7bfc3b0b6f4be6dbeb0cc575c66。
verification 中 object-set/tree exact、single-root、one-ref、no remote/alternates/reflog、fsck 与 clean
worktree 全部通过，remote_actions_performed=false。

candidate readiness 为 manual_review_required（blockers=0、manual_reviews=13、warnings=83），因为本次
仅使用 probe placeholder identity；publication_identity_confirmed=false、visibility_ready=false。最终 identity、
human Ledger、fresh validation 和用户 visibility 批准仍是硬 Gate。
