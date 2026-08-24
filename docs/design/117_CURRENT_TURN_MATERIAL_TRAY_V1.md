# Current-Turn Material Tray v1

<!-- traceusb:current_turn_materials schema=traceusb.runtime_turn_materials.v1 max_refs=8 -->

## 1. 触发证据

Conversation Attachment Intake UX v1补齐了paste、Drag & Drop与multiple picker，但Composer直接渲染
`GET /api/agent/attachments`返回的current Case完整历史列表。2026-08-23 synthetic Browser复核发现：

- 8个历史附件时，1366x768 Composer约高270 px；
- 390x844 Composer约高464 px，约占55% viewport；
- 刷新后历史材料继续常驻，且没有“只从本次消息解除关联”的动作；
- 同一完整列表已在“调查详情 / 案件材料”中提供，Composer重复承载Case inspector职责；
- Evidence Bundle只把Evidence ID拼进可编辑文本，普通附件则显示Case级chip，缺少统一Turn receipt。

该问题属于internal-v1 pre-freeze UX/intent缺陷修复，不新增第43个Tool或analysis能力。

## 2. 目标与非目标

### 目标

1. 明确分离Case材料authority与本次消息焦点材料。
2. 新上传普通附件、粘贴截图与Evidence Bundle导入结果自动加入本次消息托盘。
3. 用户可解除本次关联而不删除Case文件、Evidence、SHA256或Audit。
4. Agent Turn durable记录本次material refs，并在历史Turn中恢复receipt。
5. 小屏保持Composer bounded，不再随Case历史材料数量线性增长。

### 非目标

- 不新增删除staged attachment或Evidence的API。
- 不把material selection升级为Evidence、confirmed fact、安全授权或独占调查范围。
- 不向MiniMax直接上传文件bytes，不暴露host path。
- 不新增Runtime Tool、DB schema、upload endpoint、第二套authority、Graph/Task/Claim写入。
- 不改变Runtime Registry exact 42、10-step、production `REJECT`、Full-Access Prototype或外部验证边界。

## 3. 双层状态模型

```text
Case Material Authority
  attachment/Evidence record + SHA256 + Audit + current-Case binding
                         |
                         | operator selects / upload completes
                         v
Composer Turn Selection (ephemeral before submit)
  ordered unique [{kind, id}] <= 8
                         |
                         | accepted Agent request
                         v
InvestigationRun.bootstrap_refs (durable)
  schema + ordered refs + count + SHA256
                         |
                         +--> bounded Runtime focal context
                         +--> terminal Agent response receipt
```

关闭页面或刷新时，未发送的Turn selection不恢复；Case材料仍由Case authority保存。Case切换必须清空
selection。发送成功后只清除已dispatch的引用；在Run期间新添加的材料保留给下一条消息。

## 4. Additive Chat契约

`POST /api/agent/chat`与`POST /api/agent/runs`增加可选字段：

```json
{
  "material_refs": [
    {"kind": "attachment", "id": "ATT-..."},
    {"kind": "evidence", "id": "EV-..."}
  ]
}
```

约束：

- 最多8项，保持用户顺序，`{kind,id}`唯一；item拒绝额外字段；
- attachment必须为current Case中的`staged|importing|imported`记录；
- evidence必须为current Case EvidenceRecord；
- missing、cross-Case、invalid/outcome_unknown attachment、未知kind与伪造ID在创建Run/provider preflight前拒绝；
- legacy deterministic backend对非空`material_refs` fail closed，不能静默忽略。

## 5. Durable与Runtime语义

服务端把已解析引用写入既有`InvestigationRun.bootstrap_refs`：

```text
turn_materials_schema_version=traceusb.runtime_turn_materials.v1
turn_materials_count=1..8
turn_material_refs=[{kind,id}, ...]
turn_materials_sha256=<canonical sha256>
```

Runtime input只加入server-resolved ID/kind JSON，固定标注：

- current-turn focal context only；
- 不是raw content、Evidence、confirmed fact或独占授权边界；
- 每个ref仍必须通过current TraceUSB Tool与Evidence Gate解析/复核。

terminal Agent response在`runtime_context.turn_materials`返回相同refs/count/SHA256和
`advisory=true / confirmed_fact=false`。metadata不完整、digest冲突或非法ID必须fail closed，不能渲染伪造receipt。

## 6. UX契约

### Composer

- 只显示“本次消息材料”，不显示current Case完整列表；
- 每项显示用户可识别label与opaque ID；Evidence和attachment使用不同颜色；
- “从本次消息移除”只修改ephemeral selection；
- 列表有bounded max-height和内部滚动；390px宽视口进一步压缩说明与高度；
- upload queue/ZIP intent pending继续禁用Send。

### 调查详情

- “案件材料”继续显示Case完整attachment authority与状态；
- selectable附件提供“加入本次消息”；已关联项显示“已关联”；
- invalid/outcome_unknown附件不能加入正常材料焦点，但仍保留可审查状态。

### Turn History

- terminal Turn的用户消息下展示durable material receipt；
- receipt只显示ref，不声称已读取、已导入、已验证或已形成事实。

## 7. 失败与恢复

1. 上传失败继续使用既有“先刷新Case authority、再决定是否重传”的outcome-unknown恢复语义。
2. material ref在submit前失效时，服务端返回bounded 400；不得创建Run或调用provider。
3. Agent request未被接受时保留selection；已接受并完成poll后清除已dispatch refs。
4. Case切换 generation guard清空旧selection并丢弃旧异步UI结果。
5. 移除本次引用不执行DELETE，不写Case DB或Audit，因为Case authority没有变化。

## 8. 验收条件

1. API closed/unique/bounded schema、cross-Case/missing/unavailable与metadata tamper均有负向测试。
2. current Case解析发生在provider preflight/Run reservation前。
3. bootstrap、Runtime input、terminal response可恢复同一ordered refs与digest。
4. Composer source不再map完整`attachments`列表；Case inspector仍可查看和重新选择。
5. 普通附件与Bundle Evidence都生成message-scoped ref；Turn显示durable receipt。
6. zh-CN/en-US、1366x768/390x844、remove/reselect/refresh/Case switch与console error/warning通过。
7. Backend focused/direct regression、frontend UI-state/case-fencing/build/bundle、docs governance与diff check通过。
8. 不声称真实客户、physical cross-host、code signing、public binary或release acceptance完成。
