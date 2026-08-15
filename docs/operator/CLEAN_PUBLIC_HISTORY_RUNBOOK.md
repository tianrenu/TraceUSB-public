# Clean Public History Runbook

本文档用于 TraceUSB strategy A 的本地操作：从冻结 private source commit 生成一个
独立、single-root、无 remote 的 clean public-history candidate。

它不是 GitHub 发布脚本，不修改 source history，不 push，不改变 visibility。

权威设计：

- `docs/design/47_CLEAN_PUBLIC_HISTORY_V1.md`
- `docs/design/32_OPEN_SOURCE_READINESS_V1.md`
- `docs/operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md`

## 1. 前置条件

1. 当前 private source worktree clean。
2. 使用 full 40-character commit SHA，不使用 `HEAD`、branch、tag或short SHA。
3. candidate、evidence和readiness output路径都不存在。
4. 若输出位于source worktree内，只能放在ignored `build/`。
5. final candidate必须使用用户确认的public Git name/email。
6. 首次发布仍为source-only；不得加入`dist/`、executable或portable ZIP。

记录冻结点：

```powershell
git status --short --branch
$SourceCommit = git rev-parse HEAD
git show --stat --oneline $SourceCommit
```

期望：

- status clean；
- `$SourceCommit` 为40位SHA-1；
- commit与planned public source tree一致。

## 2. Probe模式

Probe只验证builder，不是最终candidate：

```powershell
$ProbeRoot = "build\open-source-readiness\clean-history-probe-$($SourceCommit.Substring(0,7))"

python scripts\build_clean_public_history.py `
  --source-repo . `
  --source-commit $SourceCommit `
  --output-dir "$ProbeRoot\repo" `
  --evidence-output "$ProbeRoot\build-evidence.json" `
  --readiness-output-dir "$ProbeRoot\readiness" `
  --author-name "TraceUSB History Probe" `
  --author-email "history-probe@traceusb.invalid" `
  --commit-date "2026-07-28T08:00:00+08:00" `
  --commit-message "chore: initialize TraceUSB clean-history probe" `
  --allow-placeholder-identity
```

期望：

```text
clean_public_history_status=probe_built
readiness=manual_review_required blockers=0 ...
remote_actions_performed=false
visibility_ready=false
```

Probe output不能改名为final candidate，也不能push。

## 3. Final candidate模式

只有用户确认public author identity后才能运行：

```powershell
$CandidateRoot = "build\open-source-readiness\clean-public-candidate-$($SourceCommit.Substring(0,7))"
$PublicName = "<USER-CONFIRMED-PUBLIC-NAME>"
$PublicEmail = "<USER-CONFIRMED-PUBLIC-EMAIL>"
$CommitDate = "<USER-CONFIRMED-RFC3339-DATE>"

python scripts\build_clean_public_history.py `
  --source-repo . `
  --source-commit $SourceCommit `
  --output-dir "$CandidateRoot\repo" `
  --evidence-output "$CandidateRoot\build-evidence.json" `
  --readiness-output-dir "$CandidateRoot\readiness" `
  --author-name $PublicName `
  --author-email $PublicEmail `
  --confirm-public-identity `
  --commit-date $CommitDate `
  --commit-message "chore: initialize TraceUSB public source history"
```

不要使用`--allow-placeholder-identity`。

builder成功只表示：

- current source tree已成为一个独立root commit；
- private source commit/history没有进入candidate object store；
- candidate自动blocker为0；
- remaining manual review仍可见。

它仍不表示：

- human license/customer/metadata review完成；
- GitHub CI完成；
- repository visibility批准；
- public binary可以发布。

## 4. Builder evidence复核

读取：

```powershell
$Evidence = Get-Content "$CandidateRoot\build-evidence.json" -Raw |
  ConvertFrom-Json

$Evidence.status
$Evidence.source
$Evidence.candidate.verification
$Evidence.readiness.summary
$Evidence.remote_actions_performed
$Evidence.visibility_ready
```

final candidate最低期望：

```text
status=candidate_built
publication_identity_confirmed=true
tree_oid_exact_match=true
ls_tree_exact_match=true
single_root_commit=true
commit_count=1
ref_count=1
remote_count=0
alternates_absent=true
reflog_absent=true
packed_refs_absent=true
object_set_exact=true
worktree_clean=true
identity_exact=true
fsck_full_strict=true
readiness.blockers=0
remote_actions_performed=false
visibility_ready=false
```

任一字段不成立时停止，不手工改evidence。

## 5. Candidate Git复核

```powershell
git -C "$CandidateRoot\repo" status --short --branch
git -C "$CandidateRoot\repo" log --oneline --decorate --all
git -C "$CandidateRoot\repo" rev-list --count --all
git -C "$CandidateRoot\repo" rev-list --parents --max-count=1 HEAD
git -C "$CandidateRoot\repo" for-each-ref --format="%(refname) %(objectname)"
git -C "$CandidateRoot\repo" remote
git -C "$CandidateRoot\repo" fsck --full --strict
```

期望：

- worktree clean；
- exact一个root commit；
- exact一个`refs/heads/main`；
-无remote；
- fsck通过。

不要在candidate配置private source remote。

## 6. Human Manual Review Ledger

builder已在：

```text
$CandidateRoot\readiness\manual-review-ledger.json
```

生成与candidate exact finding set绑定的pending template。后续必须由authorized
human reviewer按
`docs/operator/PUBLIC_SOURCE_VISIBILITY_CHECKLIST.md`
逐项完成；Codex不能替代签字。

完成后在candidate执行：

```powershell
python scripts\audit_open_source_readiness.py `
  --repo "$CandidateRoot\repo" `
  --publish-ref refs/heads/main `
  --review-ledger "$CandidateRoot\readiness\manual-review-ledger.json" `
  --fail-on-manual-review `
  --json-output "$CandidateRoot\readiness\final.json" `
  --markdown-output "$CandidateRoot\readiness\final.md"
```

必须满足exit code `0`、`status=pass`、`blockers=0`、`manual_reviews=0`。

## 7. Fresh validation

在candidate repo运行：

```powershell
Push-Location "$CandidateRoot\repo\backend"
python -B -m pytest -q -p no:cacheprovider
Pop-Location

Push-Location "$CandidateRoot\repo\frontend"
npm ci
npm run test:ui-state
npm run build
Pop-Location

python "$CandidateRoot\repo\scripts\check_docs_governance.py"
python "$CandidateRoot\repo\scripts\check_portfolio_assets.py"
```

普通source CI不等于portable/binary Gate。

## 8. Source-only archive

```powershell
git -C "$CandidateRoot\repo" archive `
  --format=zip `
  --output "$CandidateRoot\TraceUSB-public-source.zip" `
  refs/heads/main

Get-FileHash "$CandidateRoot\TraceUSB-public-source.zip" -Algorithm SHA256
```

人工检查archive：

- 无`dist/`、`build/`、`logs/`、`cases/`；
- 无`.env`、`local.env`、auth/session；
- 无`.exe`、portable ZIP、Case DB或raw customer Evidence。

## 9. 停止与失败恢复

builder永不覆盖existing output。失败后：

1. 保留失败目录用于本机诊断；
2. 不在失败目录手工补ref、删除object或改evidence；
3. 修复source/builder后选择一个新的output directory重跑；
4. source repo和permanent private archive不得rewrite；
5. 不执行push/visibility动作。

递归删除旧probe不是builder职责；如确需清理，必须先人工确认resolved absolute path
位于预期ignored `build/open-source-readiness/`内，再使用单一PowerShell
`Remove-Item -LiteralPath ... -Recurse`。

## 10. 最终外部动作

即使所有本地Gate通过，仍必须把：

- planned public commit；
- builder evidence；
- final readiness report；
- human ledger evidence；
- fresh validation；
- source archive SHA256

交给用户，并获得对exact commit/ref与repository visibility change的最终明确批准。
在此之前candidate保持本地、无remote、无push。
