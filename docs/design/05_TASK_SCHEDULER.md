# 05_TASK_SCHEDULER.md：图状任务调度与阻塞恢复机制

## 1. 任务调度目标

任务调度器负责回答：

* 当前有哪些线索？
* 哪些任务可以立即执行？
* 哪些任务被阻塞？
* 哪些任务需要客户补充资料？
* 哪些线索证据最强，优先级最高？
* 哪些任务可以暂时休眠？
* 哪些任务在新资料到来后应该恢复？

## 2. 任务类型

### 采集任务

例如：

* Windows 快速取证
* Linux 快速取证
* 导出 EVTX
* 拉取 Web 日志
* 导入防火墙日志

### 分析任务

例如：

* IOC 关联
* 时间线重建
* NAT 回溯
* 可疑进程分析
* 登录行为分析

### 人工任务

例如：

* 问客户要拓扑图
* 问客户要路由器登录方式
* 去某机房接入内网
* 从防火墙界面导出日志

### 等待任务

例如：

* 等待客户提供账号
* 等待客户授权
* 等待日志导出
* 等待现场接入条件

## 3. 优先级计算

任务优先级应综合考虑：

* 是否命中上级通报 IOC
* 是否能定位真实源主机
* 是否能验证高可信假设
* 是否存在时间敏感证据
* 是否阻塞其他多个任务
* 执行风险是否较低
* 所需人工成本是否可接受

## 4. 阻塞机制

如果任务缺少必要信息，不能失败结束，而应进入阻塞状态。

例如：

当前任务：回溯路由器 NAT 日志
缺少信息：路由器管理地址、账号、机房位置
任务状态：waiting_customer
生成问题：

* 请客户确认该 IP 是否为路由器接口地址。
* 请客户提供该路由器管理地址。
* 请客户提供该设备所在机房。
* 请客户提供该时间段 NAT 日志导出方式。

## 5. 恢复机制

当用户导入新资料或回答问题后，系统应检查是否满足阻塞任务的恢复条件。

例如：

用户补充“该路由器位于 A 机房，管理地址为 10.10.0.1，账号由客户管理员现场输入”。

系统应将任务从 waiting_customer 改为 ready，并建议下一步：

“请在 A 机房接入管理网，访问 10.10.0.1，导出通报时间段 NAT 日志。”

## 6. 本模块验收标准

1. 系统支持多个任务并行存在。
2. 一个任务阻塞后，不影响其他任务继续推进。
3. 阻塞任务必须显示阻塞原因。
4. 阻塞任务必须生成需要客户补充的问题。
5. 用户补充资料后，相关任务可以恢复。
6. 系统应能按优先级展示当前最建议执行的 3 个任务。
7. 被排除或合并的任务不会继续反复提醒。

## 7. P0 实现补充：Task Advancement API

P0 通过 `POST /api/cases/{case_id}/tasks` 创建 Task，通过 `POST /api/cases/{case_id}/tasks/{task_id}/transition` 作为唯一人工 status mutation 入口，通过 `PATCH /api/cases/{case_id}/tasks/{task_id}/metadata` 修改非状态元数据。

进入 `waiting_customer`、`waiting_authorization`、`blocked` 必须填写 `blocker_reason`；离开这些状态时清空 blocker reason。当前 blocker 主要来自当前 Task 状态，历史 `.blocked` audit 保留为审计历史，但不会在 Task 已恢复后继续重复显示为当前 blocker。

## 8. P1 实现补充：Customer Request Pack

P1 Customer Request / Interview Pack v1 将当前 blocker、`waiting_customer`、`waiting_authorization` 和 `blocked` Task deterministic 转换为客户询问清单 artifact。

该能力用于推进阻塞恢复，但自身不改变任务状态：

* 不自动 transition Task。
* 不写 Graph、EvidenceRecord、Command 或 confirmed fact。
* 只保存 Markdown / JSON artifact，并写入 `report.request_pack.saved` audit。
* 每个 request item 必须保留 `source_ref`、可选 `task_id` 和 Evidence ID 列表。
* request item 必须标记 `advisory=true`、`confirmed_fact=false`。

客户回复仍需通过 Log Import / Browser Upload / Paste 等现有 Evidence 入口导入，之后再由用户或后续恢复逻辑推进 Task。

## 9. P1 实现补充：Customer Reply Import / Blocker Recovery

P1 Customer Reply Import / Blocker Recovery v1 将客户回复 Evidence 与当前 blocker Task / Request Pack item 显式关联，用于闭合 `request pack -> customer reply Evidence -> explicit resume` 工作流。

该能力不自动恢复 Task，不自动匹配回复内容，不写 confirmed fact。关联动作只保存 case-local JSON artifact 到 `cases/<case_id>/recovery/blocker-links/`，并写入 `blocker.recovery.linked` audit。Task 恢复仍必须由用户显式调用既有 `POST /api/cases/{case_id}/tasks/{task_id}/transition`，可携带 `new_evidence_id` 记录客户回复 Evidence。

## 10. P1 实现补充：Runtime Task lifecycle transition v1

默认 Codex-derived Runtime 通过 `task_transition` 补齐现有 `task_create/task_block/task_resume` 未覆盖的 Task lifecycle：

* `ready -> in_progress`
* `failed -> in_progress`，必须说明 resolution reason，可附当前 Case Evidence
* `in_progress -> completed`，必须关联至少一条通过完整性 Gate 的当前 Case Evidence
* `in_progress -> failed`，必须说明 reason，可附诊断或部分输出 Evidence
* `ready|waiting_customer|waiting_authorization|blocked -> excluded`

`excluded` 在当前状态机中是不可逆 terminal。为避免 AI 在没有可验证 confirmation authority 时排除人工或历史工作，Runtime 只能排除当前 Run 自己通过 completed `task_create` 创建的 Task；人工 API 仍按既有状态机工作。

Task lifecycle status 是 workflow state，不是 confirmed investigation fact。`completed` 不会自动创建 Claim；最终事实仍必须通过 `claim_propose` 和 Evidence Gate。Runtime mutation 使用 Task+Audit 同事务、deterministic replay 和 `outcome_unknown` fail-closed。

---
