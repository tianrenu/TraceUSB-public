# 75_FINAL_REPORT_DELIVERY_TRUST_V1：最终报告交付可信度 v1

状态：`implemented-local-source-packaged-synthetic`

## 1. 目标

报告生成成功只证明一次写入动作完成，不证明交付时文件仍然存在、未被篡改、仍属于
当前 Case，或仍对应当前已验证 Claim authority。本切片提供一个只读、Audit-first 的
交付检查面，使操作员在下载 Markdown、DOCX 或 PDF 草稿前获得可复核的完整性结果。

## 2. 权威来源与边界

* 报告历史只能从既有 `report.final_draft*.saved` Audit 事件发现；禁止扫描目录猜测报告。
* 不新增数据库表、Runtime Tool、LLM、Command、Claim authority 或 Dossier/Handoff schema。
* 生成报告时在既有 Audit details 中保存
  `traceusb.final_report_delivery_authority.v1`、Claim authority canonical SHA256、
  bounded verified Claim count 和 Evidence reference count。
* 当前 authority 由同一份 verified Claim projection 重新读取并 canonicalize；旧 Audit
  没有 authority digest 时标记 `legacy_unverifiable`，不得回填或假装验证通过。
* 该切片不做电子签名、审批、客户接受、自动外发、报告内容反解析或案件结案判断。

## 3. 状态与接口

接口：

```text
GET /api/cases/{case_id}/reports/final-delivery
GET /api/cases/{case_id}/reports/final-delivery/{report_id}/download
```

每个 `report_id`、`format`、`variant` 组合都是独立 artifact；Markdown、DOCX、PDF
分别导出时不假设属于同一批次。单个 artifact 状态为：

* `verified`：Audit、Case/path、regular-file、size、SHA256、schema、format、variant 和
  当前 Claim authority 全部一致。
* `stale`：文件完整，但生成时 Claim authority 已变化。
* `conflict`：缺失、篡改、路径/身份/schema/format/variant/Case 不匹配、重复 identity 或
  非 regular file 等冲突。
* `legacy_unverifiable`：旧报告基础信息可读，但缺少本切片的 authority anchor。

完全不存在报告 Audit 时 API 返回 `404`；Audit 存在但文件缺失或损坏时返回带
`conflict` artifact 的列表，而不是伪装成未生成。

仅 `verified` artifact 可下载，其他状态返回 `409`。下载使用同一个受限文件句柄读取、
计算 SHA256 并返回 bytes，避免“先校验、再重新打开路径”的 TOCTOU 间隙。下载上限为
25 MiB；超限 artifact 进入 `conflict`。

HTTP projection 只返回 bounded metadata、相对 `TRACEUSB_HOME` 路径、hash、size、状态和
authority counts/digest，不返回绝对路径、报告正文、stdout/stderr、secret 或目录内容。

## 4. UI 体验

`AI Investigation Console` 和 `AiProgress` 报告 inspector 都显示六态交付信任面板：
`loading`、`verified`、`not_found`、`stale`、`conflict`、`error`。未知后端状态必须
fail-closed 到 conflict/degraded。面板提供历史 artifact、状态、SHA256、Claim/Evidence
counts 和 verified 下载按钮，并明确：完整性通过不等于人工批准、客户接受、数字签名或
案件结案。

切换 Case 时使用 request generation guard；报告保存后只触发一次刷新，不启用轮询。
界面默认 `zh-CN`，完整提供 `en-US`，并保持桌面/移动视口无横向溢出。

## 5. 验收与边界

必须覆盖缺失文件、篡改 bytes、size/hash/path/schema/format/variant/Case/report ID 不匹配、
traversal/junction/non-regular/oversized、stale authority、legacy Audit、duplicate identity、
无副作用以及单句柄 hash/bytes parity。验证范围仍为本机、source tree、packaged portable
和 synthetic fixtures；不扩大为 live MiniMax、真实客户、Windows 10 外部主机、真实 SSD /
physical cross-host、code signing 或 public binary。
