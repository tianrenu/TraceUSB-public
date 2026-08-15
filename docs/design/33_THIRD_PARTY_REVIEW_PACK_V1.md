# Third-Party Review Evidence Pack v1

## 1. 目标

本切片为 TraceUSB 首次 GitHub source-only 发布建立 deterministic
第三方复核证据包：

```text
traceusb.third_party_review_pack.v1
```

它把 Python source/dev/build 依赖、npm lock、Codex-derived Runtime
patch-only provenance 和 tracked assets 整理为 exact、hash-bound、
可供人工复核的 private evidence。它不是 SBOM 替代品，不提供法律意见，
不自动判定许可证兼容，不改变 repository visibility。

## 2. 固定边界

1. Generator offline、Python stdlib-only，不访问 package index，不安装包，
   不读取环境变量值。
2. Python resolver evidence 由独立 capture 工具通过
   `pip install --dry-run --ignore-installed --report` 生成。
3. raw pip report 可能包含 index URL、本机路径和 mirror 信息，只能放在
   ignored `build/` 或仓库外，不进入 Git、public archive 或审计 Markdown。
4. pack 输出只能写 ignored / external 路径；tracked input/output fail closed。
5. 结构完整时状态仍为 `manual_review_required / NOT VISIBILITY-READY`；
   v1 没有自动 `pass`。
6. 人工最终结论继续由
   `traceusb.open_source_manual_review.v1` 和 operator checklist 管理，
   不在 pack 内增加第二套审批状态机。
7. 首次公开仍是 source-only。binary payload、PyInstaller bundle、
   Codex Runtime binary、code signing 和真实 SSD/cross-host 属于独立 Gate。

## 3. Python Resolver Capture

工具：

```text
scripts/capture_python_dependency_review.py
```

默认命令 profile：

```powershell
python -m pip install `
  --dry-run `
  --ignore-installed `
  --no-input `
  --disable-pip-version-check `
  --report <ignored>/pip-report.json `
  -e "backend[dev]" `
  -r packaging/requirements-build.txt
```

capture 工具允许设置网络 timeout/retry，但不接受 credential/index URL 参数，
不保留 pip stdout/stderr，也不把 package index 写入 manifest。失败只返回
exit code 和通用错误，避免把 credential-bearing index 配置复制进日志。
pip editable metadata可能在`backend/`生成`*.egg-info`；capture记录运行前集合，
结束时只清理本次新建且位于exact backend root的egg-info，保留既有目录。

成功时生成：

```text
traceusb.python_resolver_capture.v1
```

manifest 绑定：

1. 当前 HEAD；
2. `backend/pyproject.toml`；
3. `packaging/requirements-runtime.txt`；
4. `packaging/requirements-build.txt`；
5. fixed capture profile；
6. Python implementation/version/platform；
7. raw report SHA256；
8. captured_at（带时区 RFC3339，仅用于新鲜度人工复核）。

capture raw report 与 manifest 都是 private ignored evidence。Generator 必须验证
HEAD、输入哈希、report SHA 和 profile，不能接受 stale sidecar。

## 4. Python inventory

Generator 从白名单字段重建输出，绝不正则 scrub 后复制 raw report：

```text
component_id
name
version
requested
archive_hashes
license_expression
license_classifiers
license_metadata_sha256
requires_python
```

不输出 `download_info.url`、`direct_url`、绝对路径、index/mirror URL、
freeform license 全文或 raw metadata。

覆盖规则：

1. backend runtime dependencies 与 packaging runtime requirements 的 normalized
   requirement 集合必须一致。
2. resolver report 必须包含全部 runtime、dev 和 packaging build direct name。
3. expected requested roots 是 project self `traceusb-backend` 与
   `requirements-build.txt` 的显式 root；report requested roots 必须双向一致。
4. project self 不计入第三方 component。
5. `build-system.requires` 单独列为 ranged build-bootstrap surface，不要求出现在
   pip main report；pip isolated build environment 不属于该 report 的 install set。
6. duplicate normalized name、missing version、missing declared component 或
   requested-root污染均为 blocker。

Python ranges 与当前平台 resolver snapshot 不等于 hash-locked reproducible set，
必须保留 manual review / limitation。

## 5. npm inventory

`frontend/package.json` 的 dependency/devDependency 必须与
`package-lock.json` root metadata 精确一致，否则 blocker。

每个非 root locked component 保留：

```text
component_id
name / version
lock_paths
license
direct_scope
dev_scope
optional
integrity_hashes
dependency_names
```

规则：

1. component ID 只由 `{ecosystem, normalized_name, version}` canonical 派生，
   不包含 lock path、resolved URL 或 integrity。
2. direct runtime/dev 由 root dependency maps 决定。
3. transitive dev scope 同时识别 `dev` 与 `devOptional`；`optional` 单独记录。
4. 不输出 `resolved` URL。integrity 只保留 algorithm/digest。
5. missing version/license 是 blocker。
6. missing integrity 是 supply-chain manual gap，不伪装为完整 integrity lock。
7. mirror 生成的 integrity 不等于 canonical npm registry provenance 证明。

## 6. Codex Runtime provenance

`runtime/agent/codex-source.lock.json` 的 `release_artifacts` 分成两层：

### 6.1 Source-only exact mapping

只对以下 tracked files 做 lock hash 比对：

```text
runtime_config_sha256
  -> runtime/agent/config/traceusb-runtime.toml

source_patch_sha256
  -> runtime/agent/patches/codex-b24aa201-traceusb-runtime-call-id.patch

driver_patch_sha256
  -> runtime/agent/patches/cargo-xwin-0.23.0-clang-resource-intrinsics.patch
```

### 6.2 Release-only out-of-scope

以下值是 binary sidecar / upstream release evidence，不与 source tree 文件比对：

```text
runtime_binary_sha256
driver_binary_sha256
license_sha256
notice_sha256
```

它们只记录为 `release_only_future_binary_gate`。Root `LICENSE`、`NOTICE`、
`THIRD_PARTY_NOTICES.md` 和 cargo-xwin license 由 source input inventory
独立哈希，不能用 release-only hash 冒充验证。

如果 current tracked tree 出现 `runtime/agent/*.rs`，pack 增加
vendored-source modification mapping manual gap。

## 7. Assets

只扫描 current tracked tree 的素材/文档 binary suffix。每个 asset 保存：

```text
TP-ASSET component_id
repo-relative path
bytes
SHA256
```

不猜测来源或许可证。空 inventory 作为 `count=0` 明确写入 pack。

## 8. Fingerprints

区分两个 fingerprint：

1. `repository_state_sha256`：只包含 HEAD 和 repo input hashes，同一候选可复现。
2. `capture_sha256`：包含 Python raw resolver report/capture manifest，代表一次
   特定平台 capture。

最终：

```text
pack_id = TPRP-<SHA256(repository_state + capture + inventories)前12位>
```

不同操作员/平台 resolver capture 可能得到不同 pack_id，不表示 repository
自动被篡改；必须先比较 repository state 与 capture environment。

现有 aggregate Python/npm manual Finding 的 `evidence_refs` 只引用单个
`pack_id`，不放入157个 per-component ID，避免越过 Ledger 的32-ref上限。

## 9. Status

1. `fail` / exit `1`：
   - required input缺失；
   - capture stale/tampered；
   - manifest/lock mismatch；
   - missing/duplicate resolver component；
   - unexpected requested root；
   - npm missing version/license；
   - source-only provenance hash mismatch。
2. `manual_review_required` / exit `0`：
   - 结构证据完整；
   - Python/npm license compatibility、NOTICE/attribution、range resolution、
     npm integrity gap、assets 等仍待人工判断。
3. operational error / exit `3`：
   - Git、JSON读取、输出或审计过程无法完整执行。

Markdown headline 必须显示 `NOT VISIBILITY-READY`，并直接列出 resolver capture
environment、Python range limitation、npm missing-integrity count 和待人工项。

## 10. Output hygiene

1. JSON/Markdown不含 raw pip report fragment。
2. 不输出 URL、absolute path、reviewer identity、环境变量值或 freeform license。
3. freeform license 只进入 metadata SHA256；优先展示 bounded SPDX-style
   `license_expression` 和 `License ::` classifier。
4. output只显示 repository-relative input path。
5. raw report/capture/output inside repository必须被 Git ignore。

## 11. 验收

1. Synthetic resolver report覆盖 valid、missing、duplicate、unexpected root、
   stale capture和credential-bearing URL卫生。
2. backend/packaging和package.json/lock mismatch fail closed。
3. npm `devOptional`/`optional`、missing integrity与stable ID有测试。
4. source-only/release-only Codex hash映射有exact tests。
5. tracked asset/empty asset inventory有测试。
6. LF/CRLF/JSON indentation不改变semantic capture validation与component IDs。
7. current real repository能生成`manual_review_required` pack，记录真实结构缺口，
   但不自动签署Manual Review Ledger。
8. focused、backend full、frontend、docs governance、compile和diff Gate通过。

## 12. Claude post-hoc review 与 Codex 判断

Codex 先完成完整方案，再使用 Claude Code SafeMode 事后审查。

接受：

1. source lock必须区分3项source-only exact mapping与4项release-only hash。
2. aggregate Ledger只引用单个pack_id。
3. capture sidecar必须绑定HEAD/input/report；requested roots双向一致。
4. raw report input也必须ignored/external。
5. npm识别`devOptional`/`optional`，stable ID排除path/integrity。
6. whitelist rebuild、双fingerprint、no-freeform-license和显式
   `NOT VISIBILITY-READY`。

修正后接受：

1. Claude建议report requested set等于全部direct dependencies；pip report中
   project metadata dependencies通常不是`requested=true`。最终约束改为：
   requested roots精确等于project self + packaging显式build roots，同时另行
   验证全部declared runtime/dev/build names存在于resolution。

暂缓：

1. 自动修复npm integrity或重建lock；本切片只准确报告137项现状。
2. Python hash lock、SBOM、binary payload license scan和signed provenance；
   分别作为后续独立Gate。
