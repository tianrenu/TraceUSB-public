# 103_FINDINGS_FIRST_BOUNDED_SEMANTIC_DIAGNOSTICS_V1：Findings-first bounded semantic diagnostics

<!-- traceusb:runtime_tool_boundary exact=42 -->

## 1. 目的

102 disposition 证明现有 v1 live artifact 缺少 Claim decision/warning 与 terminal forbidden match category，
因此不能安全定位 semantic fail。本切片为 `agent_quality_gate` 增加两个 provider-free、read-only、
non-authoritative diagnostic projection，使未来 quality artifact 能在不保存 raw/ID 的情况下区分：

1. `claim_propose` completed 后是 accepted/downgraded/rejected，还是 projection invalid/unavailable；
2. terminal forbidden boundary 命中 assistant message 还是 runtime context，以及命中 secret marker、raw
   field marker 或 absolute path 哪一类。

Diagnostics 不改变 required check、failure code、quality status、Claim/Review/Report authority、ToolOutcome、
Runtime status 或 cleanup；不得用于 retroactively 改写已清理的 live Case。

## 2. Claim outcome diagnostic contract

新增 optional check `claim_outcome_diagnostics_available`（`required=false`）。它按当前 Run 中
`claim_propose` durable sequence 输出最多 10 个 item；每个 item 只允许：

```text
ordinal
call_status
outcome_status
projection_state = valid | missing | invalid
decision = accepted | downgraded | rejected | unavailable
requested_classification = advisory | hypothesis | confirmed | unavailable
effective_classification = advisory | hypothesis | confirmed | unavailable
confirmed_fact
advisory
warning_codes[]
unknown_warning_count
finding_category
finding_disposition
requested_evidence_count
valid_evidence_count
source_tool_call_count
```

`warning_codes` 只能来自 server-owned `claim_gate.*` / `evidence_gate.*` allowlist；unknown 只增加 count，
不回显原值。不得输出 Claim text、claim/audit/evidence/source/tool-call ID、coverage targets/time/method/
limitations、arguments、ToolOutcome summary/detail、path、raw 或 secret。projection 必须通过现有
`parse_claim_projection`；invalid/missing 只输出固定 fallback。finding category/disposition 只描述
proposal projection shape；必须与 decision/confirmed_fact 一起解释，不能独立升级为 confirmed authority。

## 3. Terminal forbidden diagnostic contract

新增 optional check `terminal_response_forbidden_diagnostics_available`（`required=false`）。scanner 保持
既有 forbidden boolean 语义，但把匹配投影为：

```text
scan_complete
matched
surfaces[] = assistant_message | runtime_context
categories[] = secret_marker | raw_field_marker | absolute_path
match_count (bounded)
truncated
```

scanner 必须迭代遍历、设置 node/match 上限；overflow 时 `scan_complete=false`，required
`terminal_response_no_forbidden_content` 继续 fail closed。输出不得包含 matched key/value、substring、
path、message、Runtime ID 或 provider content。

## 4. 兼容与 authority

* 两个 check 均 `required=false`；diagnostic unavailable/invalid 不添加 quality failure code。
* 既有 required checks 与 status 计算保持 byte-for-byte 语义；historical v1 artifact 和 102 disposition
  继续使用其 hash-pinned contract，不 retroactively 补字段。
* live finalizer 已允许 bounded optional check `observed`，但本切片仍需负向验证 raw/path/extra/overflow。
* diagnostics 只读取 `map_runtime_agent_chat_response(strict_read_only=true)`、durable aggregate 与已持久化
  ToolOutcome，不写 Case/DB/file/Audit，不调用 LLM，不执行命令。
* Registry exact 42，production Runtime/Gateway/serial-read policy=`REJECT`；不新增 Tool、schema、UI、
  retry/fallback、第二 authority 或 provider protocol change。

## 5. Provider-free reproduction 与 Gate

至少覆盖：

1. accepted confirmed Claim：diagnostic valid/accepted/confirmed，warning empty；quality pass 不变。
2. rejected Claim：durable ToolCall completed，但 diagnostic rejected + allowlisted warning，confirmed
   authority=0、Review finding=0，quality fail 不变。
3. invalid/missing projection：固定 fallback，不回显 corrupt value。
4. assistant message 分别命中 raw/secret/path，surface/category exact；runtime context 独立命中。
5. scanner overflow fail closed；clean terminal matched=false。
6. serialized quality artifact 不含 Claim text、Evidence/ToolCall ID、matched raw/path/secret。

验证顺序：focused quality diagnostics → directly related Quality/Claim/Chat/Review regression → compileall、
docs governance、`git diff --check` → fresh embedded package、component、strict manifest、portable smoke 与
post-smoke hygiene → source/package provider-free fixture parity。

若实现需要保存 raw、读取 provider content、改 prompt/protocol、调用 MiniMax 或改变 quality verdict，则停止。
真实客户、外部 Windows、SSD/physical cross-host、签名/public binary 仍不在本 Gate。

## 6. 实现与验证结果（2026-08-14）

`agent_quality_gate` 已增加两个 `required=false` check。terminal scanner 使用 iterative traversal、
node=`4096` 与 match=`64` 上限，只投影 closed surface/category/count；node overflow 或非 JSON scalar
使 `scan_complete=false`，既有 required forbidden check fail closed。Claim projector 最多读取 10 个
durable `claim_propose` ToolCall，每项只输出 16 个 bounded field；projection 必须通过既有
`parse_claim_projection`，warning 与 ToolCall status 均使用 server-owned allowlist，unknown 只计数或
固定为 `unavailable`。

新增 provider-free probe 与 durable quality negative tests。accepted confirmed projection 保持
`completed_quality_pass`；rejected projection 保持 `completed_quality_fail`、confirmed Claim refs=0，
并投影 `claim_gate.evidence_source_mismatch` / `claim_gate.source_tool_call_invalid`；同一 durable fixture
同时命中 terminal `raw_field_marker` 时，原 required failure codes 保持，Claim text、assistant raw、
Evidence/ToolCall/Audit ID 与 unknown warning/status 均不进入 quality artifact。该 synthetic 结果只证明
diagnostic contract，不 retroactively 定位 2.0.11 已清理 live Case 的实际根因。

验证结果：focused=`20 passed`；directly related Quality/Claim/Findings/Review/Chat/live-harness
regression=`232 passed / 1 warning`，唯一 warning 为既有 FastAPI/Starlette `httpx` deprecation；
compileall、docs governance 与 `git diff --check` 通过。source/package probe byte-identical，均为
`status=pass`、`provider_called=false`，SHA256=
`159e5c08e24961acbad50d6e321eb38631b8d1ee1af039aabfc39ba2fb93c1a7`。

fresh embedded package=`dist/TraceUSB-findings-first-bounded-semantic-diagnostics-v1`；Agent Runtime
component verifier=`pass`、smoke 前后 strict manifest=`5129/0/0/0`、portable smoke=`exit 0`，
post-smoke Case/pycache/runtime settings/listener=`0/0/0/0`。第一次 build invocation 将 prepared
runtime 的父目录误作 `RuntimePythonSource`，embedded assertion fail closed；第一次 packaged probe
未禁用 bytecode 写入，manifest 正确拒绝 246 个 unexpected cache file。clean rebuild 后使用
`PYTHONDONTWRITEBYTECODE=1` 重跑，parity、manifest、component 与 smoke 全部通过；这两次 harness
错误不作为产品失败。

本切片没有调用 MiniMax，没有修改 prompt/provider protocol、生产 authority、Tool/DB/schema/UI、
retry/fallback 或既有 failure code/status。Registry exact 42，生产 Runtime/Gateway/serial-read
policy=`REJECT`。下一恢复点是在新的 provider-free、versioned finalizer/preflight 中要求并严格验证
这两个 diagnostic schema；在该 Gate 完成前不启动新的 live semantic candidate。
