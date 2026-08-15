# 50_RUNTIME_IOC_TO_CONCLUSION_GOLDEN_SCENARIO_V1.md：Runtime IOC-to-Conclusion Golden Scenario v1

## 1. 决策

新增一个独立的 pinned Codex Runtime synthetic Golden Scenario，但不新增 Runtime
Tool、不修改冻结的 `human-ai-field-ir-001`：

```text
staged Evidence
  -> evidence_import_staged_batch
  -> ioc_candidate_promote
  -> triage_correlation_analyze
  -> Evidence-backed Claim
  -> automatic confirmed Graph reconciliation
  -> Investigation Review
  -> Final Report Draft
```

该场景关闭的不是单个 Tool implementation 缺口，而是“exact 第32个 Tool 已暴露，
但真实 Agent Turn 是否能消费它并完成结论/报告闭环”的集成证据缺口。

## 2. 场景边界

场景固定使用：

* RFC 5737 IOC：`203.0.113.23`；
* RFC 1918 host：`192.168.50.23`；
* synthetic hostname：`HOST-DELTA`；
* 两个 staged CSV：`windows_netstat` 与 `windows_process`；
* loopback fake Responses gateway；
* pinned Codex Runtime executable；
* real stdio App Server、real HTTP MCP、real TraceUSB durable Store/Projector；
* 单个 Runtime Turn。

不得使用真实客户数据、外部网络、MiniMax live provider或主机命令。

## 3. ToolCall contract

model-visible domain ToolCall 顺序固定为：

```text
1. staged_attachment_list
2. evidence_import_staged_batch
3. ioc_candidate_promote
4. triage_correlation_analyze
5. claim_propose
6. investigation_review_generate
7. final_report_draft_generate
```

总领域 step 为7，低于既有单Turn 10-step上限。最后一个model response只生成
bounded narrative，不再调用Tool。

每一步的后续参数必须从前一步真实ToolOutcome解析：

* import使用`staged_attachment_list`返回的opaque attachment IDs；
* promotion使用batch result中`windows_netstat`对应Evidence ID；
* correlation使用batch result中两个Evidence IDs；
* Claim同时引用promotion和correlation durable ToolCall，并只引用两者真实返回的
  Evidence authority；
* Review和Report必须在Claim完成后生成。

## 4. 结论语义

场景只允许生成：

```text
finding_category = independent_security_finding
disposition = confirmed
```

确认内容限于：

> synthetic collection window内，HOST-DELTA的一个进程存在到
> `203.0.113.23:443`的bounded connection observation。

必须明确：

* IOC promotion只证明candidate来自Evidence；
* correlation只覆盖提交的两个Evidence；
* 不查询IOC reputation；
* 不证明IOC恶意；
* 不证明主机感染；
* 不证明历史活动；
* 不生成`incident_attribution/attributed`；
* 不生成confirmed source-host attribution edge。

## 5. Durable / Graph / artifact Gate

Scenario必须验证：

1. exact 32-tool namespace在每个model request保持稳定；
2. Runtime call metadata不暴露给model request；
3. 7个ToolCall均为真实MCP调用且与stdout/durable Store相关；
4. imported Evidence通过current-Case membership/path/size/SHA256 Gate；
5. promotion创建`ClueNode(status=candidate)`与
   `ioc.promoted_to_graph` Audit；
6. correlation返回exact一个bounded match且不返回raw rows；
7. Claim为accepted/confirmed Finding v2，并引用promotion+correlation source；
8. Turn完成后调用production相同的`reconcile_case_runtime_graph()`，confirmed Claim
   投影进入Graph；
9. Graph不存在incident-attribution/source-host attributed projection；
10. Review JSON/Markdown与brief Final Report Draft均为portable ArtifactRef且hash正确；
11. report包含independent finding和Evidence boundary；
12. capability、MiniMax key与`auth.json`不进入model request、状态文件或进程输出。

## 6. Packaging Gate

新增：

```text
scripts/check_agent_ioc_conclusion_runtime.py
```

`scripts/smoke_agent_runtime.ps1`必须在既有main Runtime bridge通过后，使用packaged
embedded Python、packaged pinned Runtime与packaged config再运行本Scenario，并把
结果纳入Agent Runtime smoke success Gate。

source focused tests、fresh pinned Runtime和packaged Runtime smoke完成前，不得声明
该Golden Scenario完整通过。

## 7. 非目标

本切片不：

* 新增第33个Tool；
* 修改`human-ai-field-ir-001`的12 Evidence / 10 ToolCalls冻结契约；
* 查询威胁情报；
* 自动确认恶意性、感染或incident attribution；
* 调用live MiniMax；
* 执行Windows命令；
* 修改repository visibility或发布binary；
* 证明真实客户Evidence、physical cross-host、RBAC、code signing或防篡改。

## 8. 实现与验证结果

实现新增：

```text
scripts/check_agent_ioc_conclusion_runtime.py
backend/tests/test_agent_ioc_conclusion_runtime_probe.py
backend/app/services/codex_test_provider.py
backend/tests/test_codex_test_provider.py
```

第一次真实source probe中，`claim_propose`因raw input与Pydantic canonical
`ClaimProposal`排序后的durable input不一致而按契约进入`outcome_unknown`。修复为
模型发送前执行`ClaimProposal.model_validate(...).model_dump(mode="json")`，之后
7个ToolCall全部durable completed。

为避免release smoke依赖live MiniMax额度或网络，新增显式
`traceusb.test_codex_provider_script.v1`。它验证request marker、真实translated
Tool manifest、前一步Tool result、唯一call ID、10-step上限、terminal text与secret
boundary；正式launcher不继承该环境，只有test-only launcher参数或
`test_only_environment`能够注入。它只替换provider stream，不替换Runtime、
Gateway、MCP、Command执行或durable writers。

最终证据：

```text
Golden focused = 339 passed, 1 warning
test-provider/composition/launcher/packaging focused = 92 passed
backend full = 1707 passed, 1 warning
frontend UI-state = 123 passed
frontend build = 8 JS chunks / max 479309 bytes
source async HTTP Command without live MiniMax key = pass / exactly once
source pinned Golden = pass / 8 model requests / 7 durable steps
clean embedded portable build = pass
packaged Agent Runtime smoke = pass / all required markers true
packaged Golden = pass / 8 model requests / 7 durable steps
portable full smoke = pass
strict manifest = 4988 / 0 missing / 0 mismatch / 0 unexpected
```

唯一warning为existing Starlette/httpx deprecation。上述结果不包含live MiniMax
round trip，不消耗provider额度，也不能替代真实客户Evidence、physical cross-host、
RBAC、code signing、binary release或public visibility Gate。
