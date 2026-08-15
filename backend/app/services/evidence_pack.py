from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.paths import RuntimePaths
from app.services.ai_context import list_agent_loop_contexts, read_agent_loop_context
from app.services.case_read import list_commands
from app.services.cases import safe_case_dir
from app.services.evidence_search import search_evidence


SCHEMA_VERSION = "traceusb.evidence_pack.v1"
DEFAULT_LIMIT = 8
MAX_LIMIT = 12
DEFAULT_SNIPPET_CHARS = 700
MAX_SNIPPET_CHARS = 1200
ARTIFACT_MAX_BYTES = 1024 * 1024

SIDE_EFFECTS = {
    "writes_case_db": False,
    "writes_files": False,
    "writes_audit": False,
    "calls_llm": False,
    "executes_commands": False,
    "writes_graph": False,
    "writes_tasks": False,
    "creates_confirmed_fact": False,
}

ARTIFACT_PATTERNS = (
    "derived/**/*.json",
    "reports/progress-notes/*.md",
    "reports/final-drafts/*.md",
    "reports/request-packs/*.md",
    "reports/request-packs/*.json",
    "ai/recommendations/*.md",
    "ai/recommendations/*.json",
    "recovery/blocker-links/*.json",
)

SECRET_SEGMENT_EXACT = {".env", "config", "local.env"}
SECRET_SEGMENT_CONTAINS = (
    "secret",
    "token",
    "password",
    "passwd",
    "private-key",
    "apikey",
    "api_key",
)
SECRET_VALUE_PATTERN = re.compile(
    r"(?i)\b("
    r"MiniMax_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|api_key|password|token"
    r")\b\s*[:=]\s*[\"']?[^\"'\s,}]+"
)
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_.:/@-]+")


@dataclass(frozen=True)
class CorpusItem:
    source_type: str
    source_ref: str
    title: str
    text: str
    rel_path: str = ""
    abs_path: str = ""
    sha256: str = ""
    evidence_ids: list[str] = field(default_factory=list)
    source_priority: int = 50


def retrieve_evidence_pack(
    runtime: RuntimePaths,
    case_id: str,
    query: str,
    limit: int = DEFAULT_LIMIT,
    snippet_chars: int = DEFAULT_SNIPPET_CHARS,
) -> dict[str, Any]:
    normalized_query = _normalize_query(query)
    normalized_limit = _normalize_limit(limit)
    normalized_snippet_chars = _normalize_snippet_chars(snippet_chars)
    case_dir = _existing_case_dir(runtime, case_id)
    warnings: list[str] = []

    corpus = _build_corpus(runtime, case_id, case_dir, normalized_query, warnings)
    ranked = _rank_corpus(
        corpus,
        normalized_query,
        normalized_limit,
        normalized_snippet_chars,
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "case_id": case_id,
        "query": normalized_query,
        "limit": normalized_limit,
        "snippet_chars": normalized_snippet_chars,
        "results": ranked,
        "side_effects": dict(SIDE_EFFECTS),
        "warnings": warnings,
    }


def _existing_case_dir(runtime: RuntimePaths, case_id: str) -> Path:
    case_dir = safe_case_dir(runtime, case_id)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_id}")
    if not (case_dir / "case.db").is_file():
        raise FileNotFoundError(f"Case database not found: {case_id}")
    return case_dir


def _normalize_query(query: str) -> str:
    normalized = str(query or "").strip()
    if not normalized:
        raise ValueError("query must not be empty.")
    return normalized


def _normalize_limit(limit: int) -> int:
    if int(limit) < 1:
        raise ValueError("limit must be >= 1.")
    return min(int(limit), MAX_LIMIT)


def _normalize_snippet_chars(snippet_chars: int) -> int:
    if int(snippet_chars) < 120:
        raise ValueError("snippet_chars must be >= 120.")
    return min(int(snippet_chars), MAX_SNIPPET_CHARS)


def _build_corpus(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    query: str,
    warnings: list[str],
) -> list[CorpusItem]:
    corpus: list[CorpusItem] = []
    corpus.extend(_evidence_items(runtime, case_id, query, warnings))
    corpus.extend(_command_items(runtime, case_id, warnings))
    corpus.extend(_ai_context_items(runtime, case_id, warnings))
    corpus.extend(_artifact_items(runtime, case_id, case_dir, warnings))
    return corpus


def _evidence_items(
    runtime: RuntimePaths,
    case_id: str,
    query: str,
    warnings: list[str],
) -> list[CorpusItem]:
    try:
        payload = search_evidence(runtime, case_id, query, limit=MAX_LIMIT)
    except ValueError:
        return []

    items: list[CorpusItem] = []
    for result in payload.get("results", []):
        snippets = result.get("snippets") if isinstance(result.get("snippets"), list) else []
        snippet_text = "\n".join(
            str(snippet.get("text", ""))
            for snippet in snippets
            if isinstance(snippet, dict) and str(snippet.get("text", "")).strip()
        )
        metadata_text = json.dumps(
            {
                "evidence_id": result.get("evidence_id"),
                "source_type": result.get("source_type"),
                "original_filename": result.get("original_filename"),
                "stored_rel_path": result.get("stored_rel_path"),
                "matched_fields": result.get("matched_fields"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        text = "\n".join(part for part in (metadata_text, snippet_text) if part)
        _append_if_hygienic(
            items,
            CorpusItem(
                source_type="evidence",
                source_ref=str(result.get("evidence_id", "")),
                title=str(result.get("original_filename") or result.get("evidence_id") or ""),
                text=text,
                rel_path=str(result.get("stored_rel_path") or ""),
                abs_path=str(result.get("stored_abs_path") or ""),
                sha256=str(result.get("sha256") or ""),
                evidence_ids=[str(result.get("evidence_id"))]
                if result.get("evidence_id")
                else [],
                source_priority=10,
            ),
            case_id=case_id,
            warnings=warnings,
        )
    return items


def _command_items(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> list[CorpusItem]:
    items: list[CorpusItem] = []
    for command in list_commands(runtime, case_id):
        text = json.dumps(
            {
                "command_id": command.get("command_id"),
                "command_text": command.get("command_text"),
                "shell_type": command.get("shell_type"),
                "exit_code": command.get("exit_code"),
                "evidence_id": command.get("evidence_id"),
                "stdout_rel_path": command.get("stdout_rel_path"),
                "stderr_rel_path": command.get("stderr_rel_path"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        _append_if_hygienic(
            items,
            CorpusItem(
                source_type="command",
                source_ref=str(command.get("command_id") or ""),
                title=str(command.get("command_text") or command.get("command_id") or ""),
                text=text,
                rel_path=str(command.get("evidence_rel_path") or ""),
                abs_path=str(command.get("evidence_abs_path") or ""),
                sha256=str(command.get("output_sha256") or ""),
                evidence_ids=[str(command.get("evidence_id"))]
                if command.get("evidence_id")
                else [],
                source_priority=20,
            ),
            case_id=case_id,
            warnings=warnings,
        )
    return items


def _ai_context_items(
    runtime: RuntimePaths,
    case_id: str,
    warnings: list[str],
) -> list[CorpusItem]:
    items: list[CorpusItem] = []
    for context in list_agent_loop_contexts(runtime, case_id).get("contexts", []):
        context_id = str(context.get("context_id") or "")
        try:
            packet = read_agent_loop_context(runtime, case_id, context_id)
        except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError) as exc:
            warnings.append(f"AI context skipped: {context_id}: {exc}")
            continue
        text = json.dumps(
            {
                "context_id": packet.get("context_id"),
                "objective": packet.get("objective"),
                "status": packet.get("status"),
                "summary": packet.get("summary"),
                "evidence_ids": packet.get("evidence_ids"),
                "steps": packet.get("steps"),
                "progress_note": packet.get("progress_note"),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        _append_if_hygienic(
            items,
            CorpusItem(
                source_type="ai_context",
                source_ref=context_id,
                title=str(packet.get("objective") or context_id),
                text=text,
                rel_path=str(context.get("rel_path") or ""),
                abs_path=str(context.get("abs_path") or ""),
                sha256=str(context.get("sha256") or ""),
                evidence_ids=_string_list(packet.get("evidence_ids")),
                source_priority=30,
            ),
            case_id=case_id,
            warnings=warnings,
        )
    return items


def _artifact_items(
    runtime: RuntimePaths,
    case_id: str,
    case_dir: Path,
    warnings: list[str],
) -> list[CorpusItem]:
    items: list[CorpusItem] = []
    for pattern in ARTIFACT_PATTERNS:
        for path in sorted(case_dir.glob(pattern)):
            if not path.is_file():
                continue
            rel_path = runtime.rel_to_home(path).as_posix()
            if not _safe_case_rel_path(case_id, rel_path):
                warnings.append(f"Artifact skipped for credential/path hygiene: {rel_path}")
                continue
            try:
                size = path.stat().st_size
            except OSError as exc:
                warnings.append(f"Artifact skipped because it is not readable: {path.name}: {exc}")
                continue
            if size > ARTIFACT_MAX_BYTES:
                warnings.append(f"Artifact skipped because it is too large: {rel_path}")
                continue
            try:
                data = path.read_bytes()
            except OSError as exc:
                warnings.append(f"Artifact skipped because it is not readable: {path.name}: {exc}")
                continue
            if b"\x00" in data[:4096]:
                warnings.append(f"Artifact skipped because it appears binary: {rel_path}")
                continue
            text = data.decode("utf-8-sig", errors="replace")
            if _looks_like_secret(text):
                warnings.append(f"Artifact skipped for credential hygiene: {rel_path}")
                continue
            items.append(
                CorpusItem(
                    source_type=_artifact_source_type(path),
                    source_ref=rel_path,
                    title=path.name,
                    text=text,
                    rel_path=rel_path,
                    abs_path=str(path.resolve()),
                    sha256=_sha256_bytes(data),
                    evidence_ids=_extract_evidence_ids(text),
                    source_priority=40,
                )
            )
    return items


def _append_if_hygienic(
    items: list[CorpusItem],
    item: CorpusItem,
    *,
    case_id: str,
    warnings: list[str],
) -> None:
    if item.rel_path and not _safe_case_rel_path(case_id, item.rel_path):
        warnings.append(
            f"{item.source_type} skipped for credential/path hygiene: {item.source_ref}"
        )
        return
    if _looks_like_secret("\n".join([item.title, item.text])):
        warnings.append(f"{item.source_type} skipped for credential hygiene: {item.source_ref}")
        return
    items.append(item)


def _rank_corpus(
    corpus: list[CorpusItem],
    query: str,
    limit: int,
    snippet_chars: int,
) -> list[dict[str, Any]]:
    query_cf = query.casefold()
    tokens = _query_tokens(query)
    scored: list[tuple[int, int, str, str, CorpusItem, list[str]]] = []

    for item in corpus:
        haystack = "\n".join([item.source_ref, item.title, item.rel_path, item.text])
        haystack_cf = haystack.casefold()
        matched_terms = _matched_terms(query_cf, tokens, haystack_cf)
        if not matched_terms:
            continue
        score = _score_item(item, query_cf, matched_terms, haystack_cf)
        scored.append(
            (
                -score,
                item.source_priority,
                item.source_ref,
                item.rel_path,
                item,
                matched_terms,
            )
        )

    scored.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
    results: list[dict[str, Any]] = []
    for rank, row in enumerate(scored[:limit], start=1):
        score = -row[0]
        item = row[4]
        matched_terms = row[5]
        results.append(
            {
                "rank": rank,
                "score": score,
                "source_type": item.source_type,
                "source_ref": item.source_ref,
                "title": item.title,
                "rel_path": item.rel_path,
                "abs_path": item.abs_path,
                "sha256": item.sha256,
                "evidence_ids": item.evidence_ids,
                "matched_terms": matched_terms,
                "snippet": _snippet(item.text, query, matched_terms, snippet_chars),
                "advisory": True,
                "confirmed_fact": False,
            }
        )
    return results


def _score_item(
    item: CorpusItem,
    query_cf: str,
    matched_terms: list[str],
    haystack_cf: str,
) -> int:
    score = 0
    if query_cf in haystack_cf:
        score += 12
    source_cf = item.source_ref.casefold()
    title_cf = item.title.casefold()
    rel_cf = item.rel_path.casefold()
    text_cf = item.text.casefold()
    for term in matched_terms:
        term_cf = term.casefold()
        if term_cf in source_cf:
            score += 10
        if term_cf in title_cf or term_cf in rel_cf:
            score += 6
        if _is_ioc_like(term) and term_cf in text_cf:
            score += 8
        elif term_cf in text_cf:
            score += 3
    if item.evidence_ids:
        score += 2
    return score


def _query_tokens(query: str) -> list[str]:
    seen: set[str] = set()
    tokens: list[str] = []
    for match in TOKEN_PATTERN.finditer(query):
        token = match.group(0).strip(".,;()[]{}\"'")
        if len(token) < 2:
            continue
        key = token.casefold()
        if key not in seen:
            tokens.append(token)
            seen.add(key)
    return tokens


def _matched_terms(query_cf: str, tokens: list[str], haystack_cf: str) -> list[str]:
    matched: list[str] = []
    if query_cf in haystack_cf:
        matched.append(query_cf)
    for token in tokens:
        if token.casefold() in haystack_cf and token not in matched:
            matched.append(token)
    return matched


def _snippet(text: str, query: str, matched_terms: list[str], max_chars: int) -> str:
    if not text:
        return ""
    text_cf = text.casefold()
    anchors = [query, *matched_terms]
    first_index = -1
    for anchor in anchors:
        if not anchor:
            continue
        index = text_cf.find(str(anchor).casefold())
        if index != -1 and (first_index == -1 or index < first_index):
            first_index = index
    if first_index == -1:
        return _trim(text.strip(), max_chars)
    start = max(0, first_index - max_chars // 3)
    end = min(len(text), start + max_chars)
    return _trim(text[start:end].strip(), max_chars)


def _trim(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3] + "..."


def _safe_case_rel_path(case_id: str, rel_path: str) -> bool:
    path = Path(rel_path)
    if path.is_absolute() or path.drive or path.root:
        return False
    normalized = path.as_posix()
    if ".." in path.parts:
        return False
    if not normalized.startswith(f"cases/{case_id}/"):
        return False
    for segment in path.parts:
        segment_cf = segment.casefold()
        if segment_cf in SECRET_SEGMENT_EXACT:
            return False
        if any(marker in segment_cf for marker in SECRET_SEGMENT_CONTAINS):
            return False
    return True


def _looks_like_secret(text: str) -> bool:
    return SECRET_VALUE_PATTERN.search(text) is not None


def _artifact_source_type(path: Path) -> str:
    parts = {part.casefold() for part in path.parts}
    if "derived" in parts:
        return "derived_artifact"
    if "reports" in parts:
        return "report_artifact"
    if "ai" in parts:
        return "ai_recommendation_artifact"
    if "recovery" in parts:
        return "blocker_recovery_artifact"
    return "case_artifact"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract_evidence_ids(text: str) -> list[str]:
    return _ordered_unique(re.findall(r"\bEV-[A-Za-z0-9_.-]+\b", text))


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for value in values:
        if value not in seen:
            unique.append(value)
            seen.add(value)
    return unique


def _is_ioc_like(term: str) -> bool:
    return any(char.isdigit() for char in term) or "." in term or ":" in term
