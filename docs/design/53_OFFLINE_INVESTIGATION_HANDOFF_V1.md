# 53_OFFLINE_INVESTIGATION_HANDOFF_V1.md：离线调查接力 v1

## 1. 目标

`Offline Investigation Handoff / 离线调查接力`用于目标主机无网络、云端AI不可用或
调查必须转移到另一台电脑时，把当前Case的完整可恢复状态与开放可读摘要一起交付。

v1必须同时满足两类消费者：

1. **TraceUSB**：另一套same-version TraceUSB可以恢复完整Case workspace，继续使用
   Evidence、Task、Command、Claim、Audit、Report和Agent Runtime历史。
2. **其他AI或人工分析员**：不运行TraceUSB也能先阅读开放JSON/Markdown索引，理解
   当前进度、证据边界、未完成事项、下一步和完整数据所在位置。

Handoff是兜底调查通道，不等于目标主机自动化能力仍然可用。离开原目标主机后，
AI只能分析已打包Evidence并给出建议；需要真实主机状态的新动作仍由操作员回到授权
目标执行，再把新增Evidence导回Case。

## 2. 与现有导出的关系

v1复用现有authority，不另造第二套案件数据库：

| 现有能力 | Handoff中的职责 |
| --- | --- |
| `traceusb.case_archive.v1` | 完整Case workspace、raw Evidence、截图、Command输出、SQLite和same-version恢复 |
| `traceusb.investigation_review.v1` | Evidence-backed事实、Finding、假设、Blocker、Timeline和Artifact索引 |
| Case Read / Status / Graph | 开放`case-snapshot.json`中的Case、Evidence、Task、Command、Graph和Audit投影 |
| verified Claim adapter | 开放快照中的Evidence-gated Claim/Finding |
| Agent Run History / AI Context | 调查对话与执行进度的bounded便利索引；完整authority仍在Case Archive |
| Final Report / Request Pack / Evidence Bundle | 作为Case workspace内既有artifact随完整Archive携带 |

`Case Evidence Bundle`默认不复制Raw Evidence，适合阶段性交付，但不能替代完整离线
接力。`Case Archive`可完整恢复，但只有SQLite和workspace文件索引，对其他AI不够友好。
Handoff把两者组合为一个单文件交接入口。

## 3. 输出目录与文件

每次导出创建append-only snapshot：

```text
TRACEUSB_HOME/
└─ exports/
   └─ investigation-handoffs/
      └─ <case_id>/
         └─ <handoff_id>/
            ├─ manifest.json
            ├─ README.zh-CN.md
            ├─ README.en-US.md
            ├─ case-snapshot.json
            └─ investigation-handoff.zip
```

`handoff_id`格式：

```text
IHO-YYYYMMDDTHHMMSSZ-<8 hex>
```

ZIP固定成员：

```text
manifest.json
README.zh-CN.md
README.en-US.md
open/case-snapshot.json
traceusb/case-archive-manifest.json
traceusb/case-archive-manifest.md
traceusb/case-archive.zip
```

Raw Evidence、截图、Command stdout/stderr、报告和其他Case artifact只在嵌套
`traceusb/case-archive.zip`中保存一次，避免为开放索引重复复制大文件。README必须
明确说明如何解压嵌套Archive，以及如何在TraceUSB Settings中恢复。

## 4. Manifest契约

外层schema：

```text
traceusb.investigation_handoff.v1
```

Manifest至少包含：

* `handoff_id`
* `case_id`
* `created_at`
* `traceusb_version`
* `handoff_kind = offline_investigation_continuation`
* `components[]`
  * `component_id`
  * `role`
  * `bundle_rel_path`
  * `size`
  * `sha256`
  * `media_type`
* `case_archive`
  * `schema_version`
  * `archive_id`
  * `zip_sha256`
  * `file_count`
  * `total_bytes`
  * `restore_policy`
* `open_snapshot`
  * counts
  * projection limitations
* `integrity`
  * SHA256算法
  * manifest不自包含自身hash
  * 所有component必须在下载/恢复前复算
* `continuation`
  * TraceUSB restore路径
  * other-AI只读入口
  * 回到目标机执行/导入新增Evidence的说明
* `boundary`
  * no LLM call
  * no command execution
  * no encryption
  * same-version restore
  * existing Case conflict时拒绝覆盖

`manifest.json`自身SHA256由API、History Inspector和Audit authority返回，不把自身hash
写进自身以避免递归。

## 5. 开放Case快照

`case-snapshot.json`是portable convenience projection，不替代Case Archive authority。
当前 snapshot schema 为 `traceusb.investigation_handoff.snapshot.v2`；除 confirmed
`verified_claims` 外，导出时冻结 bounded `advisory_findings` 和 verified Claim
authority identity refs，避免恢复后实时读取当前 Case 造成历史 Handoff 漂移。
至少包含：

* Case元数据与当前status/counts；
* Graph nodes/edges；
* Evidence完整索引：Evidence ID、source type、原始文件名、portable relative path、
  size、SHA256、parser status和关联Task/Command；
* Task和Blocker；
* Command记录：命令原文、shell、exit code、时间、portable stdout/stderr/Evidence
  path和output SHA256；
* Audit事件；
* Evidence-gated verified Claims/Findings；
* advisory Finding refs（永远 `advisory=true`、`confirmed_fact=false`）；
* deterministic Investigation Review；
* bounded Agent Run History与legacy AI Context摘要；
* `next_actions`、`limitations`和`authority`说明。

开放快照不得返回host absolute path。任何`*_abs_path`、`traceusb_home_abs`、
`case_dir_abs`和`cwd_abs`字段都必须移除；portable相对路径保留。系统secret exact
value、provider key assignment和credential-like config不得进入快照或Handoff控制
文件。普通客户Evidence不做默认脱敏，仍完整保存在Case Archive中。

Agent Run便利索引最多返回最近50个Run；若历史更多，必须标记`truncated=true`并说明
完整Runtime authority仍在Case Archive的`case.db`和Agent artifacts中，不能静默宣称
开放投影完整。

## 6. 导出流程与失败语义

1. 服务端绑定current Case，验证Case目录与`case.db`。
2. 在写Handoff目录前执行路径、系统secret和资源上限preflight。
3. 复用Case Archive exporter生成一个新的完整same-version Archive snapshot。
4. 基于archive之后的current Case读模型生成开放Case快照，使其能看到
   `case.archive.exported` authority。
5. 在Handoff临时目录生成README、snapshot、manifest和ZIP，逐component计算SHA256。
6. 校验ZIP member、size和SHA256后，原子移动到append-only最终目录。
7. 写入`investigation.handoff.exported` Audit，返回portable路径与hash。

Case Archive exporter本身是独立有效副作用。如果步骤3之后Handoff封装失败，既有
Case Archive不得删除或伪装为不存在；API/UI返回明确失败并提示操作员检查Case
Archive History后再决定是否重试，避免把已生成的Archive伪装为没有副作用。

每个新调用生成新snapshot；不覆盖或删除旧Handoff。浏览器重复提交是新的显式导出，
不得覆盖或删除先前snapshot；UI在请求进行中禁用重复点击。

## 7. 恢复流程

Handoff restore是operator-facing API/UI能力，不暴露为model-visible Tool。

1. 上传外层`investigation-handoff.zip`；
2. bounded staging，拒绝ZIP Slip、绝对/drive/UNC路径、重复member、symlink/reparse、
   过多entry、单entry/总尺寸和异常压缩比；
3. 校验外层schema、Case/Handoff ID、固定component allowlist、size和SHA256；
4. 校验嵌套Case Archive hash；
5. 将嵌套ZIP交给现有`restore_case_archive()`；
6. existing Case继续`409 conflict / reject_existing`，不覆盖；
7. 成功后返回Case Archive的verified file count、path rewrite counts与restore Audit。

Handoff restore不导入其他AI生成的自然语言为confirmed fact。外部AI建议、命令和新
采集材料必须作为新的Evidence/Note/Task显式导入并经过现有Evidence Gate。

## 8. API与UI

API：

```text
POST /api/cases/{case_id}/handoffs
GET  /api/cases/{case_id}/handoffs?limit=20
GET  /api/cases/{case_id}/handoffs/{handoff_id}/download?artifact=zip|manifest_json|snapshot_json|readme_zh|readme_en
POST /api/investigation-handoffs/restore
```

AI Investigation Console / Notebook主路径提供：

* `导出离线调查接力包`；
* 明确显示“无需网络 / 不调用LLM / 包含完整Case Archive”；
* 最新结果、SHA256、文件数、总字节、open snapshot counts；
* append-only历史列表和固定artifact下载；
* 既有 artifact `status`（结构/Manifest/Audit）与 additive
  `continuation_readiness.status = ready | review_required | unavailable`；
* degraded/incomplete/integrity mismatch状态与可理解错误。

`status=ready` 只表示旧结构状态；列表读取会复核固定外层 ZIP、嵌套 Case Archive
和 snapshot SHA256/identity。`continuation_readiness=review_required` 仍可下载，
但必须展示 bounded reason/ref/next-action；`unavailable` 禁止下载并提示修复或
重新导出。readiness 是 advisory workflow 状态，不是 confirmed finding，也不证明
physical cross-host。

Settings提供Handoff restore入口，与现有Case Archive restore并列；默认中文，
`en-US`必须完整可用。恢复前说明same-version、existing Case拒绝覆盖和外部AI内容
不会自动成为事实。

## 9. Runtime边界与未来AI触发

v1**不新增**model-visible Runtime Tool，canonical Registry继续保持exact 42。
Handoff export/history/download是AI Investigation Console / Notebook中的operator-facing
本地操作，restore是Settings中的operator-facing操作。

原因不是缩小离线接力能力，而是避免不诚实的自引用快照：

1. Runtime Tool执行前，当前ToolCall已以`running`写入要被归档的Case DB；
2. Handoff ID、component hash和ArtifactRef只能在外层Bundle完成后确定；
3. 因此嵌套Case Archive不可能同时包含该ToolCall最终`completed` outcome及其自身
   artifact hash；尝试这样做会形成递归hash；
4. 恢复这种自引用Archive只能把旧ToolCall解释为`outcome_unknown`，还可能携带旧
   owner lease并制造“接力包成功但生成动作未知”的产品矛盾。

离线主场景本来就可能没有MiniMax，operator一键导出仍能完整生成固定7-member ZIP、
开放JSON/双语README、内嵌Case Archive、History和可校验下载，不依赖模型可用性。

未来若需要“AI发起导出”，必须单独设计post-completion durable export job：

* model-visible Tool只创建server-bound export intent；
* ToolCall先以不含最终Artifact的明确`schedule accepted`语义完成；
* 独立worker在ToolCall commit后生成Handoff；
* job/history API提供最终Artifact/Audit authority与retry/recovery；
* 不得把scheduled误写为export completed，也不得自动重复不确定副作用。

在该job状态机、replay/recovery、UI和portable Gate独立完成前，不得机械增加第35个
Tool，也不得让当前同步Tool把自身未完成Run打进可恢复Archive。

## 10. 资源与安全边界

* Case Archive继续使用既有`20000 entries / 2 GiB per entry / 5 GiB total /
  compression ratio 200`边界。
* 外层Handoff只允许7个固定ZIP成员；单个嵌套Archive不得超过既有5 GiB上限。
* `case-snapshot.json`最大32 MiB；超限必须prewrite拒绝并提示完整Case Archive仍可
  单独导出，不得静默截断Evidence/Task/Command/Audit索引。
* 不加密、不签名；SHA256证明完整性，不证明发布者身份或防篡改。
* 不上传到MiniMax或其他外部服务；Handoff导出完全本地。
* 不把本机/VM恢复测试写成真实physical cross-host验证。

## 11. 验收标准

1. synthetic Case包含Evidence、截图、Command输出、Task、Graph、verified Claim、
   Audit、Report和AI Run时，可生成单个Handoff ZIP。
2. 外层Manifest固定成员全部存在，size/SHA256复算一致，无host absolute path和系统
   secret。
3. 嵌套Case Archive包含完整Case workspace，Raw Evidence和Command输出bytes一致。
4. 新TraceUSB Home可从Handoff恢复Case；路径改写、Evidence/Command可读性和Audit
   均通过。
5. tamper、cross-Case、traversal、duplicate member、zip bomb、missing component、
   invalid schema和existing Case conflict均fail closed。
6. History Inspector单个坏snapshot降级，不使整个列表失败；列表读取复算固定成员
   authority，并返回三态 `continuation_readiness`；`review_required` 可下载，
   `unavailable` 禁止下载。
7. canonical Runtime Registry继续exact 42；operator export不得创建自引用active
   ToolCall，未来AI触发job仍保持deferred。
8. `zh-CN`/`en-US` UI、空/加载/成功/失败/恢复状态、keyboard和响应式基础QA通过。
9. clean embedded portable build、Agent Runtime、Handoff export/restore/full smoke和
   strict manifest通过。
10. 文档继续明确：真实SSD/不同物理Windows主机cross-host尚未验证。

## 12. 实现与验证结果（2026-07-29）

已实现：

* `backend/app/services/investigation_handoff.py`
* `backend/app/api/investigation_handoffs.py`
* Console / Notebook共用`InvestigationHandoffPanel`
* Settings Handoff restore
* `scripts/probe_investigation_handoff_portable.py`
* `scripts/smoke_portable.py` HTTP export/list/download/restore Gate

最终自动化证据：

```text
backend Handoff focused = 14 passed, 1 warning
Handoff + smoke contracts = 74 passed, 1 warning
backend full = 1752 passed, 1 warning
frontend UI-state = 129 passed
frontend production build = pass
bundle = 8 chunks / max 479309 bytes
docs governance / compileall / diff = pass
clean embedded portable build = pass
packaged Handoff probe = pass
Agent Runtime smoke = pass
portable full smoke = pass
strict manifest = 4996 / 0 missing / 0 mismatch / 0 unexpected
```

浏览器实际QA覆盖中英文确认modal、ready/degraded History、状态/warning可理解文案、
Settings真实ZIP选择和same-Case 409、页面水平overflow与临时状态清理。本轮in-app
browser实际报告`1280×720` CSS viewport；不得把它伪报为本轮新增的`1024×768`
证据，既有1024×768记录保持独立。

结论仅为本机source/packaged synthetic verified。不同物理Windows主机、真实客户
Case、跨版本restore、加密/签名、authenticated operator与外部AI上传仍属于未验证
边界。

## 13. Case Dossier / Readiness 收口（2026-08-02）

`docs/design/67_CASE_DOSSIER_AUTHORITY_AND_HANDOFF_READINESS_V1.md` 收敛了
Report、Review、Graph、Findings、Handoff 的 verified Claim downstream authority。
Report/Review/Handoff 写入同一 identity summary；read-only surface 对 stale/tampered
Claim Graph projection fail closed，不调用 Graph reconcile，不产生额外 Audit/DB side
effect。Handoff snapshot v2 冻结 advisory Finding refs，list schema v2 增加三态
`continuation_readiness` 与 bounded refs/next actions。真实 physical cross-host 仍
不属于本切片验收项。
