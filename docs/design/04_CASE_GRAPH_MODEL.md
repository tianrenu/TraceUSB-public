# 04_CASE_GRAPH_MODEL.md：案件图谱数据模型

## 1. 为什么需要图谱

真实溯源不是线性链路，而是图状调查。

一个境外 IP 可能关联多个出口 IP。
一个出口 IP 可能是 NAT、路由器、防火墙接口或代理。
一个 NAT 后面可能有多个主机。
一个主机可能同时关联多个可疑进程、账号、日志和外连。
某些节点可能因为缺少客户资料而阻塞。
某些节点可能被排除。
某些节点后续又因为新证据恢复。

因此系统必须使用案件图谱，而不是简单聊天上下文。

## 2. 图谱节点类型

### ClueNode：线索节点

表示调查线索。

例如：

* 境外 IP
* 内网 IP
* 可疑域名
* 文件哈希
* 可疑账号
* 可疑进程名
* 通报事件编号

### AssetNode：资产节点

表示客户资产。

例如：

* Windows 主机
* Linux 服务器
* 路由器
* 防火墙
* WAF
* VPN
* 堡垒机
* 数据库服务器
* Web 服务器
* 机房
* 网段

### EvidenceNode：证据节点

表示已采集或导入的证据。

例如：

* 通报文件
* 防火墙日志
* 路由器 NAT 日志
* Windows EVTX
* Linux auth.log
* Nginx access.log
* 进程列表采集结果
* 网络连接采集结果
* 杀毒软件检测结果

### TaskNode：任务节点

表示待执行、执行中、阻塞或已完成的调查任务。

例如：

* 导入某防火墙日志
* 询问客户某路由器下挂网段
* 去某机房接入内网
* 对某主机执行快速取证
* 分析某时间段的 Web 日志

### HypothesisNode：假设节点

表示 AI 或分析人员提出的待验证判断。

例如：

* 10.1.2.23 可能是涉事主机
* 某 Web 服务器可能是攻击入口
* 某路由器后方存在真实源主机
* 某账号可能被盗用
* 某进程可能是木马

### QuestionNode：问题节点

表示需要问客户的问题。

例如：

* 该 IP 属于哪台设备？
* 该路由器在哪个机房？
* 该路由器管理地址是什么？
* 是否可以提供该时间段 NAT 日志？
* 该主机责任人是谁？
* 是否允许执行管理员权限采集？

## 3. 图谱关系类型

常见关系包括：

* evidence_supports_hypothesis
* evidence_mentions_ip
* ip_belongs_to_asset
* asset_connected_to_asset
* task_collects_evidence
* task_depends_on_question
* question_blocks_task
* hypothesis_requires_evidence
* clue_generated_task
* task_updates_graph
* asset_located_in_room
* host_communicated_with_ip
* process_connected_to_ip
* log_contains_ioc

## 4. 节点状态

每个任务节点必须有状态：

* pending：待执行
* ready：可执行
* running：执行中
* completed：已完成
* blocked：阻塞
* waiting_customer：等待客户资料
* waiting_permission：等待授权
* sleeping：休眠
* resumed：已恢复
* excluded：已排除
* merged：已合并
* failed：执行失败

每个假设节点必须有状态：

* unverified：未验证
* weak_supported：弱证据支持
* strong_supported：强证据支持
* contradicted：被证据反驳
* confirmed：已确认
* rejected：已排除

## 5. 图谱更新规则

每次导入证据、执行任务或人工补充资料后，系统必须更新图谱。

更新包括：

1. 新增实体节点
2. 新增证据节点
3. 新增关系
4. 更新任务状态
5. 更新假设可信度
6. 更新下一步建议
7. 记录图谱变更日志

P0 Evidence Traceability Workbench 起，Graph edge 可以作为证据链入口。对带 `evidence_id` 的 confirmed edge，系统必须能只读回溯 source node、target node、supporting Evidence、related Command、related Task、Audit event、Confirmed Facts、Hypotheses 和 deterministic explanation。没有 `evidence_id` 的 edge 不得进入 Confirmed Facts，只能作为 Hypothesis / unverified context 展示。

## 6. 本模块验收标准

1. 系统可以展示 IP、主机、日志、任务、假设之间的关系。
2. 同一个 IP 在多个日志中出现时，应合并为同一线索节点，而不是重复创建。
3. 如果一个任务缺少客户资料，应自动关联 QuestionNode 并进入 waiting_customer 状态。
4. 新资料导入后，相关阻塞任务应能恢复为 ready。
5. 每个 confirmed 结论必须至少关联一个 EvidenceNode。
6. AI 不得生成没有证据支撑的 confirmed 结论。

## 7. Codex Runtime verified Claim projection

Codex Runtime 的 confirmed Claim 通过 `reconcile_case_verified_claim_graph()` 持久化到 Graph。Runtime Turn 完成后、API success response 映射前执行 reconciliation；失败时 fail closed，不 fallback legacy。

投影契约：

1. 只消费 `graph_confirmed_inputs()` 重新验证后的 opaque verified Claim。
2. 每个 Claim 生成 deterministic `HypothesisNode(status=confirmed)`；每个 Evidence 生成 deterministic `EvidenceNode`，并以 `evidence_supports_hypothesis` edge 连接。
3. Claim node properties 保存 Claim ID、Run/ToolCall authority、Evidence IDs、source ToolCall IDs、Claim Audit ID 和 Graph Audit ID。
4. 重复投影 exact replay；缺失 edge、Graph Audit DB record 或 audit mirror 时 deterministic repair，不重复事实。
5. Evidence / Claim authority 失效时，reconciliation 删除 confirmed Claim node 与 projection edges，并写 `agent.claim.graph_invalidated` Audit。
6. same-Case cross-Run Claims 可同时存在；cross-Case、cross-`TRACEUSB_HOME`、raw narrative、伪 wrapper 不得进入 Graph。
7. 复制到新 `TRACEUSB_HOME` 后使用 portable relative Evidence authority 重新验证并恢复 projection。

---

## 8. Codex Runtime Evidence-backed hypothesis commit

`graph_hypothesis_commit` 只把当前 Run 中前序 `claim_propose` 已接受的 Evidence-backed `hypothesis` Claim 写入 Graph。它不接受任意 node/edge JSON，也不能写 confirmed fact。

1. 输入只有 `claim_id`；Case、Run、当前 Graph ToolCall 与 `TRACEUSB_HOME` 均由服务端绑定。
2. Claim 必须来自 current Run 的 prior completed ToolCall，且在 commit 时重新验证 Claim Audit、source ToolCall 与 Evidence 完整性。
3. 写入独立 `AGH-*` advisory namespace：`HypothesisNode(status=unverified)`、EvidenceNode 和 `evidence_supports_hypothesis` edge。
4. Hypothesis/Evidence/edge 与 `agent.hypothesis.graph_committed` Audit 在同一 `BEGIN IMMEDIATE` transaction 中提交。
5. completed same-ToolCall exact replay 不重复副作用；另一个 ToolCall 重复提交同一 Claim、ID collision 或 authority tamper 均 fail closed。
6. `audit.log` mirror 失败进入 `outcome_unknown` 并 revoke session，不自动重放或猜测成功。
7. historical/cross-Run Claim、无 Evidence Claim、advisory/confirmed/rejected Claim、confirmed projection merge/delete/invalidation reconciliation 均不属于 v1。

该投影始终标记 `hypothesis / advisory / not confirmed fact`；它与第 7 节 confirmed Claim projection 使用不同 namespace 和生命周期。

---

## 9. Advisory Graph invalidation reconciliation

Runtime Turn 后统一调用 `reconcile_case_runtime_graph()`：先执行 confirmed Claim reconciliation，再以独立事务执行 advisory Hypothesis reconciliation；任一阶段失败都 fail fast，不在 success response 前隐藏错误。

advisory reconciler 只管理 current Case 的 `AGH-CLAIM-*` reserved namespace，并重新验证：

1. Claim ToolCall、ToolOutcome、Claim Audit 与 accepted Evidence-backed hypothesis authority。
2. Graph ToolCall、ToolOutcome、输入和 current Evidence bytes。
3. Hypothesis/Evidence node、support edge 与 Graph commit Audit 的 exact projection state。

authority 或 active projection state 失效时，系统在同一 `BEGIN IMMEDIATE` transaction 中删除 owned Hypothesis node 和 `AGH-EDGE-*`，只在 EvidenceNode 不再连接任何 namespace edge 时删除 owned `AGH-EVIDENCE-*`，并写 deterministic `agent.hypothesis.graph_invalidated` Audit。若 advisory node 存在 unexpected/unowned edge，ownership 不明确，系统保留现场并 fail closed。

DB commit 后 `audit.log` mirror 失败会向调用方报错；下一次 reconciliation 必须先修复既有 invalidation Audit mirror，再处理新 mutation。删除后的 advisory projection 不会自动恢复；Evidence 恢复后必须由新的 `graph_hypothesis_commit` ToolCall 显式 recommit。该 lifecycle 不把 invalidity 表述为 contradicted/rejected，也不把 advisory 升级为 confirmed fact。

---
