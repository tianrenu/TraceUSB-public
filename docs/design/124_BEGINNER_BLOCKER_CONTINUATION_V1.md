# Beginner Blocker Continuation v1

## 1. 目标

当 `AI Investigation Console` 的 current-Case Mission 明确显示正在等待客户补充材料时，操作员应在 blocker 原因附近直接看到两条可理解、可撤销且不自动执行的路径：

1. `补充此项材料`：复用现有 Composer file picker 与 staged attachment 流程；
2. `暂时拿不到`：只把固定限制说明追加到 Composer，并把焦点带回输入框。

本切片解决“看见缺口后仍需自己猜附件入口”的 beginner UX 断点，不改变 Task、Mission、Evidence、Claim 或 Runtime 的权威语义。

## 2. 动作 Authority

材料恢复动作只能由 closed structured fields 启用：

```text
Mission.case_id == Active Case
AND blocker.type == task_blocker
AND blocker.severity == waiting_customer
AND blocker.task_id is non-empty
```

`title` 与 `message` 只用于显示，不能通过“缺少”“日志”“材料”等关键词推断动作类型。

以下状态必须 fail closed，不显示这组材料 CTA：

- generic `severity=blocked`；
- `waiting_authorization`；
- `audit_blocker`、`runtime_run_outcome_unknown`、authority warning；
- 缺少 `task_id`、unknown type/severity 或 cross-Case payload。

Turn-only exact `customer_input_required` 与 durable Mission Task 是不同 authority；本 v1 不把前者冒充为 Case-level Task，也不扩大其产品路径。

## 3. 交互契约

### 3.1 补充此项材料

点击后：

1. 向当前 Case 的 process-local Composer 追加一次固定核验提示，保留已有草稿并受 16,000 字符上限约束；
2. 关闭 blocker Drawer；
3. 在同一用户 click stack 内打开既有 `multiple` file picker；
4. 用户真正选文件后，继续走现有 `/api/agent/attachments` staging、SHA256 与 Audit 契约。

打开或取消 picker 本身不产生 POST，不形成 Evidence，也不解除 blocker。上传成功仍只代表材料已 staged；只有用户显式发送后 AI 才能重新核验。

### 3.2 暂时拿不到

点击后只做以下本地动作：

1. 保留已有草稿；
2. 幂等追加固定说明：保留当前 blocker、不得视为已解决、继续不依赖该材料的检查并说明结论限制；
3. 关闭 Drawer；
4. 聚焦并滚动到 Composer；
5. 通过 `aria-live` 告知“尚未发送”。

该动作不得调用 Chat、Task transition、Request Pack、Blocker Recovery、Evidence 或 Runtime API。

当 Composer 剩余容量不足以完整加入固定说明时，必须保留原草稿、拒绝静默截断，并聚焦 Composer 明确提示先缩短
草稿。幂等判断覆盖两种受支持语言，切换 UI 语言不能重复加入同一语义说明。

## 4. 不变量

- 不调用 `submit()`、`sendAgentChat()` 或 provider；
- 不本地过滤、隐藏或递减 `mission.blockers`；
- 不自动 `resume`、`complete`、`exclude` 或改变 Task 状态；
- 不新增 API、DB schema、Runtime Tool 或审批 Gate；
- 继续复用 Active Case、Mission `case_id`、read generation 与 `task_id` fence；Mission loading/error/refresh/stale
  时材料 CTA fail closed；
- fixed draft 不复制自由文本 blocker 内容，避免把 workflow 文本悄然升级为事实；
- blocker 始终是 advisory workflow information，不是 Evidence、Claim 或 confirmed fact。

## 5. 验收

### Focused

- pure projector：`waiting_customer` 正例；generic `blocked`、`waiting_authorization`、audit/unknown、空 `task_id` 负例；
- callback source gate：current-Case + current Mission + exact Task + current read epoch，loading/error/refresh/stale负例；
- 双语 copy、跨语言草稿幂等、15999/16000字符完整拒绝、no-auto-send、390px 单列按钮与无横向溢出。

### Browser / durable state

- 使用 production Task service 形成的 isolated `waiting_customer` Mission fixture；
- `暂时拿不到` 与取消 picker：所有 API POST 为 0，DB/Audit/Task/Attachment/Run/ToolCall/Evidence/Command 不变；
- 选择文件：只允许 existing Attachment 与对应 Audit 增长；Chat/Run/ToolCall/Evidence/Command/Task 不变；
- 重新 GET Mission 后仍为同一 current-Case blocker；
- generic `blocked` 与 `waiting_authorization` fixture 不出现材料 CTA；
- zh-CN/en-US × 1280×720/390×844 可达、可读、焦点正确；Browser surface暴露console读取时要求error为0，
  未暴露时必须明确记录`not captured`并以build、DOM状态和Backend stderr补充验证，不得伪造`0/0`。

## 6. 非目标

- 不在本切片实现 Turn-only `customer_input_required` continuation；
- 不自动选择 Case historical material；
- 不生成 Customer Request Pack 或 Recovery Link；
- 不声称真实客户、真实 SSD、跨主机或 release acceptance 已验证。
