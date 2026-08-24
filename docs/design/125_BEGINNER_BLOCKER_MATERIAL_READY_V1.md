# Beginner Blocker Material Ready v1

## 1. 目标

当操作员已经把至少一项材料加入当前待发送消息时，exact current-Case `waiting_customer` Mission blocker不应继续
要求“补充此项材料”。卡片应原地说明：材料已加入本次消息，但仍未发送、未核验，也没有解除blocker；唯一近端动作
改为`回到输入框`。

本切片只关闭message-scoped UI反馈断点，不改变Task、Mission、Attachment、Evidence、Claim或Runtime authority。

## 2. Authority与状态投影

blocker动作authority继续完全复用设计124：

```text
Mission.case_id == Active Case
AND current Mission read epoch is valid
AND blocker.type == task_blocker
AND blocker.severity == waiting_customer
AND blocker.task_id is non-empty
```

在上述authority成立后，显示模式只由当前Composer的process-local selection决定：

```text
turnMaterials.length == 0  -> collect
turnMaterials.length > 0   -> selected_unverified
```

`selected_unverified`只表示至少一项Attachment或Evidence ref已排入本次消息。它不证明材料与blocker相关、满足缺口、
已经发送、已经被AI核验、形成新Evidence或解除Task blocker。历史staged Attachment不能单独触发该状态。

## 3. 交互契约

### 3.1 collect

保持设计124的`补充此项材料 / 暂时拿不到`双路径。

### 3.2 selected_unverified

卡片显示：

- 状态：`材料已加入本次消息，但尚未核验`；
- 说明：材料仍需由操作员显式发送，当前blocker继续保留；
- 唯一CTA：`回到输入框`。

点击CTA必须重新验证current Case、current Mission read epoch、exact blocker task id与`turnMaterials.length > 0`，然后只关闭
Drawer；Drawer关闭动画完成后聚焦并滚动到Composer，通过既有`aria-live`说明材料仍未发送。不得修改草稿、自动发送、
刷新或改变任何领域状态。

移除全部本次材料后，打开中的blocker卡应立即恢复collect双路径。

## 4. 不变量

- 不调用`submit()`、`sendAgentChat()`、provider、Command或任何mutation API；
- 不本地过滤、递减或解除`mission.blockers`；
- 不把Attachment staging、current-turn selection或UI状态升级为Evidence、Claim或confirmed fact；
- 不新增API、DB schema、Runtime Tool、审批Gate或第43个Tool；
- Mission loading/error/refresh/stale、generic blocked、`waiting_authorization`、unknown与cross-Case继续fail closed；
- 保持zh-CN/en-US、390px单列按钮、键盘焦点、Case fencing、Audit、secret boundary与exact 42。

## 5. 验收

### Focused

- 纯投影：0/负数/小数/NaN/字符串为collect，正整数为selected_unverified；
- selected状态只有单一`回到输入框`，不显示补料/暂缺CTA；collect状态保持原双CTA；
- handler重新验证exact blocker、current read epoch和positive current selection；
- 点击不改草稿、不调用send/API，Drawer关闭后Composer获得焦点与未发送live notice；
- 清空selection后恢复collect；双语文案完整。

### Regression / Browser

- frontend UI-state、Case fencing、TypeScript/Vite build与bundle Gate通过；
- exact waiting_customer正例及generic blocked/loading/error负例保持；
- zh-CN/en-US × desktop/mobile无横向溢出；
- 点击前后API POST与Audit/Task/Attachment/Run/ToolCall/Evidence/Command均不变。

## 6. 非目标

- 不判断当前材料是否真的回答blocker；
- 不自动发送、resume、complete、exclude或link blocker recovery；
- 不实现Turn-only `customer_input_required` continuation；
- 不声称真实客户、真实SSD、physical cross-host或release acceptance已验证。
