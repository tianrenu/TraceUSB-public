# Local RAG / Evidence Pack Context Retrieval v1 Design

## 1. Background

TraceUSB P0 已经完成案件、证据、任务、图谱、审计、AI Recommendations、AI Direct Command、Windows Quick Triage、Timeline、Report、Artifact Viewer 和 portable packaging 闭环。P1 又沉淀了 Investigation Notebook、AI Context、Customer Request Pack、Blocker Recovery、Web Log Analysis 和 Case Evidence Bundle。

当前 AI Recommendations 主要基于 `build_case_status(runtime, case_id)` 的聚合摘要构建 prompt。AI Direct Command Agent Loop 当前 prompt 只包含 objective、step_index 和 previous_results。它们能看到案件状态和本轮命令链路，但还不能按当前目标检索相关 Evidence、AI context、derived artifact、report artifact 或 recovery artifact 片段。

`docs/design/09_AI_ORCHESTRATOR.md` 明确要求 AI 每次分析应从案件数据库和 RAG 检索中恢复上下文。现在案件内已有足够多 deterministic artifact，适合补上一个小而确定的 Local RAG v1。

## 2. A. 问题澄清

本切片要解决的问题不是引入完整语义 RAG 平台，而是给 TraceUSB 的 AI 和操作员提供一个 case-local、只读、bounded 的 Evidence Pack：

* 给定 `query` / AI objective / 操作员问题；
* 从当前 Case 的 Evidence、IOC summary、AI context、derived analysis、report artifact、command summary 和 blocker recovery artifact 中检索相关片段；
* 每个片段都保留 `evidence_id`、`source_ref`、`rel_path`、SHA256 或可回溯引用；
* Evidence Pack 可以被人工查看，也可以可选注入 AI Recommendations / AI Direct Command prompt；
* 检索命中本身不构成 confirmed fact。

## 3. B. Claude 外部审查摘要

Claude 建议下一 P1 切片选择 **Local RAG / Evidence Pack Context Retrieval v1**，并强调 v1 必须严格限定为 deterministic lexical retrieval。

关键建议：

1. RAG 之前被多次推迟是合理的，因为当时 artifact 还不够多；现在 12 个 P1 切片后，case-local artifact 已经足够沉淀。
2. v1 不做 embeddings、vector DB、semantic search 或新依赖，只做 stdlib lexical retrieval。
3. Evidence Pack 必须 bounded，避免 prompt 过大和成本爆炸。
4. Evidence Pack 必须通过 case-local artifact 白名单和凭据排除规则，避免把 `MiniMax_API_KEY`、`.env` 或配置内容注入 LLM。
5. Evidence Pack 是 advisory context，不把检索结果升级为 confirmed fact。
6. AI 注入必须可选，默认行为不被破坏。

Codex 接受该建议，并进一步把实现边界收窄为：先实现只读 retrieval endpoint、可选 AI prompt 注入、Notebook / AI 页展示和 portable smoke。语义检索、持久向量索引和复杂 chunking 留给后续版本。

## 4. C. Codex 综合判断

Local RAG / Evidence Pack v1 是当前最高价值 P1 切片，原因：

* 它直接补齐 `09_AI_ORCHESTRATOR.md` 中 RAG / context recovery 的核心设计缺口。
* 它复用近期 P1 已落盘的 AI context、Notebook、derived analysis、request/recovery/report artifacts，而不是开新方向。
* 它能明显提升 AI Recommendations 和 AI Direct Command 的连续性：AI 不再只看聚合状态，还能看到与目标相关的 Evidence-backed snippet。
* 用 deterministic lexical retrieval 可以保持便携、可测、零新依赖，不增加 packaging 风险。

Linux Quick Triage、报告模板美化、Graph image export 和高级 Mapping Wizard 都继续保留为后续切片。

## 5. D. 推荐方案

实现 **Local RAG / Evidence Pack Context Retrieval v1**。

### 5.1 Core Service

新增 `backend/app/services/evidence_pack.py`：

* `retrieve_evidence_pack(runtime, case_id, query, limit=8, snippet_chars=700) -> dict`
* 只读，不写 case.db、不写文件、不写 audit。
* 复用现有 `list_evidence`、`search_evidence`、`list_commands`、`list_agent_loop_contexts` / `read_agent_loop_context` 和 case-local artifact path helpers。
* 对候选 corpus item 进行 stdlib lexical scoring。
* 返回按 score 排序的 bounded snippets。

### 5.2 Corpus Sources

v1 检索以下 case-local 语料：

1. Evidence metadata、IOC summary、bounded raw snippets。
2. Command summary：command_id、command_text、exit_code、evidence_id、stdout/stderr rel path。
3. AI context packet：objective、summary、progress_note、steps、evidence_ids、advisory fields。
4. Derived artifacts：`cases/<case_id>/derived/**/*.json`。
5. Report artifacts：`reports/progress-notes/*.md`、`reports/final-drafts/*.md`、`reports/request-packs/*.{md,json}`。
6. Recovery artifacts：`recovery/blocker-links/*.json`。
7. Existing AI recommendations artifact：`ai/recommendations/*.{md,json}`。

v1 不扫描 `config/`、runtime settings、portable package metadata、release package、`.env`、任何 `TRACEUSB_HOME` 非当前 case 文件。

### 5.3 API

新增：

* `POST /api/cases/{case_id}/evidence-pack/retrieve`

Request：

```json
{
  "query": "203.0.113.99 NAT downstream host",
  "limit": 8,
  "snippet_chars": 700
}
```

Response：

```json
{
  "schema_version": "traceusb.evidence_pack.v1",
  "case_id": "CASE-20260701-RAG",
  "query": "203.0.113.99 NAT downstream host",
  "limit": 8,
  "snippet_chars": 700,
  "results": [
    {
      "rank": 1,
      "score": 12,
      "source_type": "evidence",
      "source_ref": "EV-20260701-0001",
      "title": "firewall.csv",
      "rel_path": "cases/CASE-20260701-RAG/evidence/raw/firewall.csv",
      "abs_path": "E:\\TraceUSB\\cases\\CASE-20260701-RAG\\evidence\\raw\\firewall.csv",
      "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "evidence_ids": ["EV-20260701-0001"],
      "matched_terms": ["203.0.113.99"],
      "snippet": "2026-07-01T01:02:03Z allow 10.1.2.23 203.0.113.99 tcp/443",
      "advisory": true,
      "confirmed_fact": false
    }
  ],
  "side_effects": {
    "writes_case_db": false,
    "writes_files": false,
    "writes_audit": false,
    "calls_llm": false,
    "executes_commands": false,
    "writes_graph": false,
    "writes_tasks": false,
    "creates_confirmed_fact": false
  },
  "warnings": []
}
```

### 5.4 AI Prompt Injection

Add optional request fields:

* `POST /api/ai/recommendations`
  * `use_evidence_pack: bool = false`
  * `evidence_pack_query: str | null = null`
* `POST /api/ai/direct-command-loop`
  * `use_evidence_pack: bool = false`
  * `evidence_pack_query: str | null = null`

Behavior:

* Default remains unchanged.
* When enabled, backend retrieves Evidence Pack using `evidence_pack_query` or `focus` / `objective`.
* Prompt includes a compact `evidence_pack` JSON section with rank, source_ref, evidence_ids, rel_path and snippet.
* Result includes `evidence_pack` summary so UI and tests can verify the injected context.
* Evidence Pack is labelled advisory and does not alter confirmed fact generation.

### 5.5 UI

Add compact Evidence Pack controls:

1. Investigation Notebook:
   * input: `Evidence Pack query`
   * button: `检索 Evidence Pack`
   * results show rank、score、source_ref、Evidence ID、rel_path、snippet、advisory / not confirmed。
2. AI Recommendations:
   * checkbox: `使用 Evidence Pack context`
   * optional query input
   * generated result displays injected Evidence Pack refs when present。
3. Command Center:
   * checkbox: `使用 Evidence Pack context`
   * optional query input
   * Agent Loop result displays injected Evidence Pack refs when present。

UI copy uses Chinese UI + English security terms. It must not describe Evidence Pack as a confirmed conclusion.

## 6. E. 可执行任务拆解

1. Backend service TDD: create `test_evidence_pack.py`, then implement deterministic lexical retrieval service.
2. API TDD: add `POST /api/cases/{case_id}/evidence-pack/retrieve` and error handling.
3. AI injection TDD: extend recommendations and direct-command-loop request models and prompt builders with optional Evidence Pack context.
4. Frontend TDD: add client types/functions and UI-state tests for Notebook, AI Recommendations and Command Center controls.
5. Portable smoke: add keys for retrieval, bounded results, credential exclusion, advisory semantics and optional AI injection.
6. Docs/status: update design docs and status matrix after verification.
7. Checkpoint: write `logs/release_checkpoints/<UTC>-p1-evidence-pack-retrieval/`.

## 7. F. 风险与下一步

### 7.1 Risks

* Scope creep into embeddings/vector DB. v1 explicitly forbids this.
* Prompt too large. v1 uses `limit` and `snippet_chars` bounds with hard caps.
* Credential leakage into LLM. v1 uses current case path constraints plus credential-name/content filters before returning or injecting snippets.
* Retrieval hit mistaken as confirmed fact. Every result is `advisory=true` and `confirmed_fact=false`.
* Existing AI behavior regression. Evidence Pack injection is opt-in; defaults stay unchanged.

### 7.2 Non-Goals

This slice does not implement:

* embeddings, vector DB, semantic search, reranking model or persistent vector index;
* cross-case search;
* arbitrary file browser or arbitrary path read;
* default redaction;
* command restriction, dangerous-command blocking or approval gate;
* automatic Graph / Task / EvidenceRecord / Command writes;
* automatic confirmed fact creation;
* final report generation changes.

## 8. Scoring Rules

Lexical scoring is deterministic:

* Normalize query into tokens by casefolding and splitting on whitespace / punctuation, preserving IOC-like tokens such as IPs, domains and hashes.
* Exact full-string query match adds high weight.
* IOC-like token match adds high weight.
* Evidence ID / command_id / context_id match adds high weight.
* Title / metadata match adds medium weight.
* Snippet body match adds lower weight.
* Stable tie-breaker: source type priority, created path/name, source_ref.

The same case state and same query must produce stable result order.

## 9. Credential Hygiene

Evidence Pack is not default redaction, but it must not retrieve or inject system credentials.

Reject or skip corpus items when:

* rel_path is not under `cases/<case_id>/`;
* rel_path is absolute, drive-letter, UNC, or contains path traversal;
* path segments include `.env`, `config`, `local.env`, `secret`, `token`, `password`, `passwd`, `private-key`, `apikey`, `api_key`;
* text contains explicit credential assignment patterns with non-empty values, including `MiniMax_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `api_key:`, `password=` or `token=`.

Warnings should describe that a candidate was skipped for credential hygiene without echoing the secret value.

## 10. Acceptance

This slice is accepted when:

1. Retrieval endpoint returns deterministic bounded results for IOC / keyword queries.
2. Results include source_ref, rel_path, evidence_ids where available, score, matched_terms and snippet.
3. Retrieval is read-only and has no Graph / Task / Evidence / Command / Audit side effects.
4. Credential-looking case artifacts are skipped and not returned or injected.
5. AI Recommendations and AI Direct Command default behavior is unchanged.
6. Opt-in Evidence Pack injection puts compact evidence_pack context into LLM prompt and response metadata.
7. UI exposes Evidence Pack retrieval and opt-in AI context controls.
8. Portable smoke includes:

```text
evidence_pack_retrieve_status=200
evidence_pack_has_evidence_ref=True
evidence_pack_bounded=True
evidence_pack_no_credential_leak=True
evidence_pack_advisory_not_confirmed=True
evidence_pack_deterministic=True
evidence_pack_no_side_effect=True
evidence_pack_ai_recommendations_injected=True
evidence_pack_direct_command_injected=True
```

9. `09_AI_ORCHESTRATOR.md` documents Local RAG v1 as deterministic lexical retrieval.
10. `22_P0_STATUS_MATRIX.md` records exact test counts, smoke keys and checkpoint path.
