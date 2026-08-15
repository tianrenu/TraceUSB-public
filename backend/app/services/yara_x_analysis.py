from __future__ import annotations

import contextlib
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from threading import Event
from typing import Any, BinaryIO, Callable, Mapping, Sequence
import unicodedata

from app.core.paths import RuntimePaths
from app.services.bounded_process import (
    BoundedProcessLimits,
    BoundedProcessResult,
    BoundedProcessStartError,
    run_bounded_process,
)
from app.services.evidence_gate import open_verified_binary_evidence
from app.services.yara_ruleset_pack import (
    YaraRulesetPack,
    YaraRulesetPackError,
    YaraRulesetPolicyRejected,
    load_yara_ruleset_pack,
)
from app.services.yara_x_profile import (
    YARA_RULESET_SOURCE_TYPE,
    YARA_X_ENGINE_NAME,
    YARA_X_ENGINE_SOURCE_COMMIT,
    YARA_X_ENGINE_TAG,
    YARA_X_ENGINE_TIMEOUT_SECONDS,
    YARA_X_ENGINE_VERSION,
    YARA_X_MAX_MATCHES_PER_PATTERN,
    YARA_X_MAX_MATCHING_RULES,
    YARA_X_MAX_META_KEYS_PER_RULE,
    YARA_X_MAX_META_KEY_CHARS,
    YARA_X_MAX_META_TEXT_CHARS,
    YARA_X_MAX_META_VALUES_PER_KEY,
    YARA_X_MAX_RULE_IDENTIFIER_CHARS,
    YARA_X_MAX_STRING_IDENTIFIER_CHARS,
    YARA_X_MAX_STRING_OCCURRENCES,
    YARA_X_MAX_STRINGS_PER_RULE,
    YARA_X_MAX_TAGS_PER_RULE,
    YARA_X_MAX_TAG_CHARS,
    YARA_X_MEMORY_HARD_LIMIT_BYTES,
    YARA_X_MEMORY_SOFT_LIMIT_BYTES,
    YARA_X_META_ALLOWLIST,
    YARA_X_NAMESPACE,
    YARA_X_SAMPLE_MAX_BYTES,
    YARA_X_SAMPLE_SOURCE_TYPE,
    YARA_X_SCAN_SCHEMA,
    YARA_X_STDERR_LIMIT_BYTES,
    YARA_X_STDOUT_LIMIT_BYTES,
    YARA_X_STDOUT_LINE_LIMIT_BYTES,
    YARA_X_WALL_TIMEOUT_SECONDS,
)
from app.services.yara_x_toolpack import (
    YaraXToolPack,
    YaraXToolPackIntegrityError,
    resolve_yara_x_toolpack,
)


_REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_EVIDENCE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,255}$")
_YARA_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_YARA_STRING_IDENTIFIER_PATTERN = re.compile(
    r"^\$(?:[A-Za-z_][A-Za-z0-9_]*)?$"
)
_MATCH_LENGTH_PATTERN = re.compile(r"^ \.\.\. ([0-9]+) more bytes$")
_ROOT_KEYS = frozenset({"path", "rules"})
_RULE_KEYS = frozenset(
    {"identifier", "namespace", "meta", "tags", "strings"}
)
_STRING_KEYS = frozenset({"identifier", "offset", "match"})
_SYSTEM_ENV_KEYS = (
    "SystemRoot",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "PROCESSOR_ARCHITECTURE",
    "PROCESSOR_IDENTIFIER",
    "NUMBER_OF_PROCESSORS",
    "OS",
    "SYSTEMDRIVE",
)


class YaraXAnalysisError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        stdout_bytes: int = 0,
        stderr_bytes: int = 0,
        peak_private_commit_bytes: int = 0,
        pack_manifest_sha256: str = "",
        ruleset_pack_sha256: str = "",
        partial_results_discarded: bool = True,
    ):
        super().__init__(message)
        self.code = code
        self.stdout_bytes = max(0, int(stdout_bytes))
        self.stderr_bytes = max(0, int(stderr_bytes))
        self.peak_private_commit_bytes = max(
            0,
            int(peak_private_commit_bytes),
        )
        self.pack_manifest_sha256 = _opaque_digest(pack_manifest_sha256)
        self.ruleset_pack_sha256 = _opaque_digest(ruleset_pack_sha256)
        self.partial_results_discarded = bool(partial_results_discarded)


class YaraXEvidenceInvalid(YaraXAnalysisError):
    pass


class YaraXOutputInvalid(YaraXAnalysisError):
    pass


ProcessRunner = Callable[..., BoundedProcessResult]
ToolPackResolver = Callable[[RuntimePaths], YaraXToolPack]


def canonical_yara_x_evidence_ids(
    sample_evidence_id: str,
    ruleset_evidence_id: str,
    *,
    protected_values: Sequence[str] = (),
) -> tuple[str, str]:
    values = (sample_evidence_id, ruleset_evidence_id)
    if any(
        type(value) is not str
        or not _EVIDENCE_ID_PATTERN.fullmatch(value)
        or value != value.strip()
        for value in values
    ):
        raise ValueError("YARA-X Evidence IDs must be canonical.")
    if sample_evidence_id == ruleset_evidence_id:
        raise ValueError("YARA-X sample and Ruleset Evidence must differ.")
    for protected in protected_values:
        if protected and any(
            protected in value or value in protected for value in values
        ):
            raise ValueError("YARA-X Evidence ID contains a protected value.")
    return values


def analyze_yara_x_scoped(
    runtime: RuntimePaths,
    case_id: str,
    *,
    sample_evidence_id: str,
    ruleset_evidence_id: str,
    source_tool_call_id: str | None = None,
    protected_values: Sequence[str] = (),
    cancellation: Event | None = None,
    process_runner: ProcessRunner = run_bounded_process,
    toolpack_resolver: ToolPackResolver = resolve_yara_x_toolpack,
) -> dict[str, Any]:
    try:
        sample_evidence_id, ruleset_evidence_id = (
            canonical_yara_x_evidence_ids(
                sample_evidence_id,
                ruleset_evidence_id,
                protected_values=protected_values,
            )
        )
    except ValueError as exc:
        raise YaraXEvidenceInvalid(
            "yara_x_evidence_invalid",
            "YARA-X Evidence IDs are invalid.",
        ) from exc

    scratch: Path | None = None
    yara_root: Path | None = None
    runtime_root: Path | None = None
    yara_root_created = False
    runtime_root_created = False
    process_result: BoundedProcessResult | None = None
    pack_before = toolpack_resolver(runtime)
    try:
        with open_verified_binary_evidence(
            runtime,
            case_id,
            sample_evidence_id,
            deny_delete=True,
        ) as (sample_record, sample_file):
            if sample_record.source_type != YARA_X_SAMPLE_SOURCE_TYPE:
                raise YaraXEvidenceInvalid(
                    "yara_x_sample_source_type_invalid",
                    "YARA-X scan only accepts file_sample Evidence as sample.",
                    pack_manifest_sha256=pack_before.files_manifest_sha256,
                )
            sample_size = os.fstat(sample_file.fileno()).st_size
            sample_sha256 = _sha256_stream(sample_file)
            if (
                not 1 <= sample_size <= YARA_X_SAMPLE_MAX_BYTES
                or sample_size != sample_record.size
                or not hmac.compare_digest(
                    sample_sha256,
                    str(sample_record.sha256).lower(),
                )
            ):
                raise YaraXEvidenceInvalid(
                    "yara_x_sample_evidence_invalid",
                    "YARA-X sample failed pre-execution verification.",
                    pack_manifest_sha256=pack_before.files_manifest_sha256,
                )
            try:
                sample_path = runtime.abs_from_rel(
                    sample_record.stored_rel_path
                )
            except ValueError as exc:
                raise YaraXEvidenceInvalid(
                    "yara_x_sample_evidence_invalid",
                    "YARA-X sample path is invalid.",
                    pack_manifest_sha256=pack_before.files_manifest_sha256,
                ) from exc

            with open_verified_binary_evidence(
                runtime,
                case_id,
                ruleset_evidence_id,
                deny_delete=True,
            ) as (ruleset_record, ruleset_file):
                if ruleset_record.source_type != YARA_RULESET_SOURCE_TYPE:
                    raise YaraXEvidenceInvalid(
                        "yara_x_ruleset_source_type_invalid",
                        "YARA-X scan only accepts yara_ruleset Evidence.",
                        pack_manifest_sha256=(
                            pack_before.files_manifest_sha256
                        ),
                    )
                ruleset_size = os.fstat(ruleset_file.fileno()).st_size
                ruleset_sha256 = _sha256_stream(ruleset_file)
                if (
                    ruleset_size != ruleset_record.size
                    or not hmac.compare_digest(
                        ruleset_sha256,
                        str(ruleset_record.sha256).lower(),
                    )
                ):
                    raise YaraXEvidenceInvalid(
                        "yara_x_ruleset_evidence_invalid",
                        "YARA Ruleset Evidence failed pre-execution verification.",
                        pack_manifest_sha256=(
                            pack_before.files_manifest_sha256
                        ),
                        ruleset_pack_sha256=ruleset_sha256,
                    )
                ruleset = load_yara_ruleset_pack(
                    ruleset_file,
                    protected_values=protected_values,
                )

                (
                    scratch,
                    yara_root,
                    runtime_root,
                    yara_root_created,
                    runtime_root_created,
                ) = _create_scratch(runtime)
                config_path = scratch / "empty-config.toml"
                config_path.write_bytes(b"")
                expected_owned = {
                    config_path: sha256(b"").hexdigest(),
                }
                rule_paths: list[Path] = []
                rule_dir = scratch / "rules"
                rule_dir.mkdir()
                for index, rule in enumerate(ruleset.rules, start=1):
                    path = rule_dir / f"rule-{index:02d}.yar"
                    path.write_bytes(rule.content)
                    rule_paths.append(path)
                    expected_owned[path] = rule.sha256
                for path, digest in expected_owned.items():
                    _verify_owned_file(path, digest)

                invocation = build_yara_x_invocation(
                    pack_before,
                    config_path=config_path,
                    rule_paths=rule_paths,
                    sample_path=sample_path,
                )
                environment = build_yara_x_environment(
                    pack_before,
                    scratch,
                )
                try:
                    process_result = process_runner(
                        invocation,
                        cwd=scratch,
                        environment=environment,
                        limits=BoundedProcessLimits(
                            timeout_seconds=YARA_X_WALL_TIMEOUT_SECONDS,
                            stdout_limit_bytes=YARA_X_STDOUT_LIMIT_BYTES,
                            stderr_limit_bytes=YARA_X_STDERR_LIMIT_BYTES,
                            stdout_line_limit_bytes=(
                                YARA_X_STDOUT_LINE_LIMIT_BYTES
                            ),
                            memory_soft_limit_bytes=(
                                YARA_X_MEMORY_SOFT_LIMIT_BYTES
                            ),
                            memory_hard_limit_bytes=(
                                YARA_X_MEMORY_HARD_LIMIT_BYTES
                            ),
                        ),
                        cancellation=cancellation,
                    )
                except (
                    BoundedProcessStartError,
                    FileNotFoundError,
                    OSError,
                    RuntimeError,
                    ValueError,
                ) as exc:
                    raise YaraXAnalysisError(
                        "yara_x_engine_unavailable",
                        "The isolated YARA-X engine could not start.",
                        pack_manifest_sha256=(
                            pack_before.files_manifest_sha256
                        ),
                        ruleset_pack_sha256=ruleset_sha256,
                    ) from exc

                for path, digest in expected_owned.items():
                    _verify_owned_file(path, digest)
                pack_after = toolpack_resolver(runtime)
                _verify_toolpack_unchanged(pack_before, pack_after)
                _raise_for_process_result(
                    process_result,
                    pack_manifest_sha256=(
                        pack_before.files_manifest_sha256
                    ),
                    ruleset_pack_sha256=ruleset_sha256,
                )

                sample_after_size = os.fstat(sample_file.fileno()).st_size
                sample_after_sha256 = _sha256_stream(sample_file)
                ruleset_after_size = os.fstat(ruleset_file.fileno()).st_size
                ruleset_after_sha256 = _sha256_stream(ruleset_file)
                if (
                    sample_after_size != sample_size
                    or not hmac.compare_digest(
                        sample_after_sha256,
                        sample_sha256,
                    )
                ):
                    raise YaraXEvidenceInvalid(
                        "yara_x_sample_evidence_changed",
                        "YARA-X sample changed during analysis.",
                        stdout_bytes=process_result.stdout_bytes_observed,
                        stderr_bytes=process_result.stderr_bytes_observed,
                        peak_private_commit_bytes=(
                            process_result.peak_private_commit_bytes
                        ),
                        pack_manifest_sha256=(
                            pack_before.files_manifest_sha256
                        ),
                        ruleset_pack_sha256=ruleset_sha256,
                    )
                if (
                    ruleset_after_size != ruleset_size
                    or not hmac.compare_digest(
                        ruleset_after_sha256,
                        ruleset_sha256,
                    )
                ):
                    raise YaraXEvidenceInvalid(
                        "yara_x_ruleset_evidence_changed",
                        "YARA Ruleset Evidence changed during analysis.",
                        stdout_bytes=process_result.stdout_bytes_observed,
                        stderr_bytes=process_result.stderr_bytes_observed,
                        peak_private_commit_bytes=(
                            process_result.peak_private_commit_bytes
                        ),
                        pack_manifest_sha256=(
                            pack_before.files_manifest_sha256
                        ),
                        ruleset_pack_sha256=ruleset_sha256,
                    )

                matches = parse_yara_x_ndjson(
                    process_result.stdout,
                    expected_sample_path=str(sample_path),
                    sample_size=sample_size,
                    pack_manifest_sha256=(
                        pack_before.files_manifest_sha256
                    ),
                    ruleset_pack_sha256=ruleset_sha256,
                )
                return _project_analysis(
                    sample_evidence_id=sample_evidence_id,
                    sample_size=sample_size,
                    sample_sha256=sample_sha256,
                    ruleset_evidence_id=ruleset_evidence_id,
                    ruleset_size=ruleset_size,
                    ruleset_sha256=ruleset_sha256,
                    ruleset=ruleset,
                    pack=pack_before,
                    matches=matches,
                    source_tool_call_id=source_tool_call_id,
                    process_result=process_result,
                )
    except (YaraRulesetPackError, YaraRulesetPolicyRejected):
        raise
    except YaraXAnalysisError:
        raise
    except ValueError as exc:
        raise YaraXEvidenceInvalid(
            "yara_x_evidence_invalid",
            "YARA-X Evidence failed the current-Case integrity gate.",
            pack_manifest_sha256=pack_before.files_manifest_sha256,
        ) from exc
    finally:
        if (
            scratch is not None
            and yara_root is not None
            and runtime_root is not None
        ):
            _remove_owned_scratch(
                scratch,
                yara_root,
                runtime_root,
                remove_yara_root=yara_root_created,
                remove_runtime_root=runtime_root_created,
            )


def build_yara_x_invocation(
    pack: YaraXToolPack,
    *,
    config_path: Path,
    rule_paths: Sequence[Path],
    sample_path: Path,
) -> list[str]:
    if (
        not Path(pack.executable).is_absolute()
        or not config_path.is_absolute()
        or not sample_path.is_absolute()
        or not rule_paths
        or len(rule_paths) > 32
        or any(not path.is_absolute() for path in rule_paths)
    ):
        raise ValueError("YARA-X invocation paths must be absolute and bounded.")
    return [
        str(pack.executable),
        "-C",
        str(config_path),
        "scan",
        "--output-format",
        "ndjson",
        "--print-meta",
        "--print-namespace",
        "--print-tags",
        "--print-strings=0",
        "--max-matches-per-pattern",
        str(YARA_X_MAX_MATCHES_PER_PATTERN),
        "--threads",
        "1",
        "--timeout",
        str(YARA_X_ENGINE_TIMEOUT_SECONDS),
        "--no-mmap",
        "--disable-console-logs",
        *[f"{YARA_X_NAMESPACE}:{path}" for path in rule_paths],
        str(sample_path),
    ]


def build_yara_x_environment(
    pack: YaraXToolPack,
    scratch: Path,
    inherited: Mapping[str, str] | None = None,
) -> dict[str, str]:
    source = os.environ if inherited is None else inherited
    environment = {
        key: str(source[key])
        for key in _SYSTEM_ENV_KEYS
        if type(source.get(key)) is str and str(source[key])
    }
    path_parts = [str(pack.root)]
    system_root = environment.get("SystemRoot") or environment.get("WINDIR")
    if system_root:
        path_parts.append(str(Path(system_root) / "System32"))
    environment.update(
        {
            "PATH": os.pathsep.join(path_parts),
            "HOME": str(scratch),
            "USERPROFILE": str(scratch),
            "TEMP": str(scratch / "temp"),
            "TMP": str(scratch / "temp"),
            "NO_COLOR": "1",
        }
    )
    return environment


def parse_yara_x_ndjson(
    value: bytes,
    *,
    expected_sample_path: str,
    sample_size: int,
    pack_manifest_sha256: str = "",
    ruleset_pack_sha256: str = "",
) -> list[dict[str, Any]]:
    common = {
        "pack_manifest_sha256": pack_manifest_sha256,
        "ruleset_pack_sha256": ruleset_pack_sha256,
    }
    if (
        type(value) is not bytes
        or not value
        or len(value) > YARA_X_STDOUT_LIMIT_BYTES
        or type(expected_sample_path) is not str
        or not expected_sample_path
        or type(sample_size) is not int
        or sample_size < 1
    ):
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X output preconditions are invalid.",
            stdout_bytes=len(value) if isinstance(value, bytes) else 0,
            **common,
        )
    try:
        text = value.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X output is not strict UTF-8.",
            stdout_bytes=len(value),
            **common,
        ) from exc
    lines = text.splitlines()
    if len(lines) != 1 or not lines[0]:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X output must contain exactly one NDJSON record.",
            stdout_bytes=len(value),
            **common,
        )
    try:
        payload = json.loads(
            lines[0],
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X output JSON is invalid.",
            stdout_bytes=len(value),
            **common,
        ) from exc
    if (
        type(payload) is not dict
        or set(payload) != _ROOT_KEYS
        or payload.get("path") != expected_sample_path
        or type(payload.get("rules")) is not list
    ):
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X output root or sample identity is invalid.",
            stdout_bytes=len(value),
            **common,
        )
    raw_rules = payload["rules"]
    if len(raw_rules) > YARA_X_MAX_MATCHING_RULES:
        raise YaraXOutputInvalid(
            "yara_x_result_limit_exceeded",
            "YARA-X matching rule count exceeds the result boundary.",
            stdout_bytes=len(value),
            **common,
        )
    result: list[dict[str, Any]] = []
    seen_rules: set[str] = set()
    total_occurrences = 0
    for raw_rule in raw_rules:
        rule, occurrence_count = _strict_rule(
            raw_rule,
            sample_size=sample_size,
            stdout_bytes=len(value),
            **common,
        )
        folded = rule["identifier"].casefold()
        if folded in seen_rules:
            raise YaraXOutputInvalid(
                "yara_x_output_invalid",
                "YARA-X output contains a duplicate matching rule.",
                stdout_bytes=len(value),
                **common,
            )
        seen_rules.add(folded)
        total_occurrences += occurrence_count
        if total_occurrences > YARA_X_MAX_STRING_OCCURRENCES:
            raise YaraXOutputInvalid(
                "yara_x_result_limit_exceeded",
                "YARA-X string occurrence count exceeds the result boundary.",
                stdout_bytes=len(value),
                **common,
            )
        result.append(rule)
    return result


def _strict_rule(
    value: Any,
    *,
    sample_size: int,
    stdout_bytes: int,
    pack_manifest_sha256: str,
    ruleset_pack_sha256: str,
) -> tuple[dict[str, Any], int]:
    common = {
        "stdout_bytes": stdout_bytes,
        "pack_manifest_sha256": pack_manifest_sha256,
        "ruleset_pack_sha256": ruleset_pack_sha256,
    }
    if type(value) is not dict or set(value) != _RULE_KEYS:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X matching rule schema is invalid.",
            **common,
        )
    identifier = _strict_identifier(
        value["identifier"],
        _YARA_IDENTIFIER_PATTERN,
        YARA_X_MAX_RULE_IDENTIFIER_CHARS,
        "rule identifier",
        **common,
    )
    if value["namespace"] != YARA_X_NAMESPACE:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X rule namespace is invalid.",
            **common,
        )

    tags_value = value["tags"]
    if (
        type(tags_value) is not list
        or len(tags_value) > YARA_X_MAX_TAGS_PER_RULE
    ):
        raise YaraXOutputInvalid(
            "yara_x_result_limit_exceeded",
            "YARA-X rule tag count exceeds the result boundary.",
            **common,
        )
    tags = [
        _strict_identifier(
            item,
            _YARA_IDENTIFIER_PATTERN,
            YARA_X_MAX_TAG_CHARS,
            "tag",
            **common,
        )
        for item in tags_value
    ]
    if len(tags) != len(set(tags)):
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X rule tags contain duplicates.",
            **common,
        )

    meta_value = value["meta"]
    if type(meta_value) is not list or len(meta_value) > 64:
        raise YaraXOutputInvalid(
            "yara_x_result_limit_exceeded",
            "YARA-X rule metadata exceeds the result boundary.",
            **common,
        )
    meta: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for pair in meta_value:
        if type(pair) is not list or len(pair) != 2:
            raise YaraXOutputInvalid(
                "yara_x_output_invalid",
                "YARA-X rule metadata pair is invalid.",
                **common,
            )
        key = _strict_identifier(
            pair[0],
            _YARA_IDENTIFIER_PATTERN,
            YARA_X_MAX_META_KEY_CHARS,
            "metadata key",
            **common,
        )
        scalar = _strict_meta_scalar(pair[1], **common)
        if key not in YARA_X_META_ALLOWLIST:
            continue
        counts[key] = counts.get(key, 0) + 1
        if (
            len(counts) > YARA_X_MAX_META_KEYS_PER_RULE
            or counts[key] > YARA_X_MAX_META_VALUES_PER_KEY
        ):
            raise YaraXOutputInvalid(
                "yara_x_result_limit_exceeded",
                "YARA-X projected metadata exceeds the result boundary.",
                **common,
            )
        meta.append({"key": key, "value": scalar})

    strings_value = value["strings"]
    if (
        type(strings_value) is not list
        or len(strings_value) > YARA_X_MAX_STRINGS_PER_RULE
    ):
        raise YaraXOutputInvalid(
            "yara_x_result_limit_exceeded",
            "YARA-X rule string occurrences exceed the result boundary.",
            **common,
        )
    strings: list[dict[str, Any]] = []
    for occurrence in strings_value:
        strings.append(
            _strict_occurrence(
                occurrence,
                sample_size=sample_size,
                **common,
            )
        )
    return (
        {
            "identifier": identifier,
            "namespace": YARA_X_NAMESPACE,
            "tags": tags,
            "meta": meta,
            "strings": strings,
        },
        len(strings),
    )


def _strict_occurrence(
    value: Any,
    *,
    sample_size: int,
    stdout_bytes: int,
    pack_manifest_sha256: str,
    ruleset_pack_sha256: str,
) -> dict[str, Any]:
    common = {
        "stdout_bytes": stdout_bytes,
        "pack_manifest_sha256": pack_manifest_sha256,
        "ruleset_pack_sha256": ruleset_pack_sha256,
    }
    if type(value) is not dict or set(value) != _STRING_KEYS:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X string occurrence schema is invalid.",
            **common,
        )
    identifier = _strict_identifier(
        value["identifier"],
        _YARA_STRING_IDENTIFIER_PATTERN,
        YARA_X_MAX_STRING_IDENTIFIER_CHARS,
        "string identifier",
        **common,
    )
    offset = value["offset"]
    if type(offset) is not int or not 0 <= offset < sample_size:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X string occurrence offset is invalid.",
            **common,
        )
    match = value["match"]
    if match == "":
        match_length = 0
    elif type(match) is str and (
        matched := _MATCH_LENGTH_PATTERN.fullmatch(match)
    ):
        match_length = int(matched.group(1))
    else:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X matched bytes were not suppressed.",
            **common,
        )
    if match_length < 0 or offset + match_length > sample_size:
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            "YARA-X string occurrence length is outside the sample.",
            **common,
        )
    return {
        "identifier": identifier,
        "offset": offset,
        "match_length": match_length,
        "matched_bytes_returned": False,
    }


def _strict_identifier(
    value: Any,
    pattern: re.Pattern[str],
    limit: int,
    field: str,
    *,
    stdout_bytes: int,
    pack_manifest_sha256: str,
    ruleset_pack_sha256: str,
) -> str:
    if (
        type(value) is not str
        or len(value) > limit
        or not pattern.fullmatch(value)
        or unicodedata.normalize("NFC", value) != value
    ):
        raise YaraXOutputInvalid(
            "yara_x_output_invalid",
            f"YARA-X {field} is invalid.",
            stdout_bytes=stdout_bytes,
            pack_manifest_sha256=pack_manifest_sha256,
            ruleset_pack_sha256=ruleset_pack_sha256,
        )
    return value


def _strict_meta_scalar(
    value: Any,
    *,
    stdout_bytes: int,
    pack_manifest_sha256: str,
    ruleset_pack_sha256: str,
) -> str | int | bool:
    if type(value) is bool:
        return value
    if type(value) is int and -(2**63) <= value <= 2**63 - 1:
        return value
    if (
        type(value) is str
        and len(value) <= YARA_X_MAX_META_TEXT_CHARS
        and unicodedata.normalize("NFC", value) == value
        and not any(
            ord(char) < 32
            or ord(char) == 127
            or 0xD800 <= ord(char) <= 0xDFFF
            for char in value
        )
    ):
        return value
    raise YaraXOutputInvalid(
        "yara_x_output_invalid",
        "YARA-X metadata scalar is invalid.",
        stdout_bytes=stdout_bytes,
        pack_manifest_sha256=pack_manifest_sha256,
        ruleset_pack_sha256=ruleset_pack_sha256,
    )


def _project_analysis(
    *,
    sample_evidence_id: str,
    sample_size: int,
    sample_sha256: str,
    ruleset_evidence_id: str,
    ruleset_size: int,
    ruleset_sha256: str,
    ruleset: YaraRulesetPack,
    pack: YaraXToolPack,
    matches: list[dict[str, Any]],
    source_tool_call_id: str | None,
    process_result: BoundedProcessResult,
) -> dict[str, Any]:
    ruleset_metadata = ruleset.public_metadata()
    return {
        "content_type": "yara_x_scan",
        "schema_version": YARA_X_SCAN_SCHEMA,
        "requested_evidence_ids": [
            sample_evidence_id,
            ruleset_evidence_id,
        ],
        "consumed_evidence_ids": [
            sample_evidence_id,
            ruleset_evidence_id,
        ],
        "source_tool_call_id": source_tool_call_id,
        "sample": {
            "evidence_id": sample_evidence_id,
            "size": sample_size,
            "sha256": sample_sha256,
        },
        "ruleset": {
            "evidence_id": ruleset_evidence_id,
            "pack_size": ruleset_size,
            "pack_sha256": ruleset_sha256,
            **ruleset_metadata,
        },
        "engine": {
            "name": YARA_X_ENGINE_NAME,
            "version": pack.engine_version,
            "tag": pack.engine_tag,
            "source_commit": pack.source_commit,
            "pack_manifest_sha256": pack.files_manifest_sha256,
            "binary_authenticode_signed": False,
            "code_signing_verified": False,
            "public_binary_ready": False,
            "transitive_dependency_license_review_complete": False,
            "network_required": False,
        },
        "matching_rule_count": len(matches),
        "matches": matches,
        "coverage": {
            "sample_bytes": sample_size,
            "sample_sha256": sample_sha256,
            "ruleset_pack_sha256": ruleset_sha256,
            "rule_source_file_count": len(ruleset.rules),
            "rule_source_total_bytes": ruleset.total_rule_bytes,
            "imported_modules": list(ruleset.imported_modules),
            "include_allowed": False,
            "external_variables_used": False,
            "module_data_used": False,
            "namespace": YARA_X_NAMESPACE,
            "max_matches_per_pattern": YARA_X_MAX_MATCHES_PER_PATTERN,
            "matching_rule_limit": YARA_X_MAX_MATCHING_RULES,
            "string_occurrence_limit": YARA_X_MAX_STRING_OCCURRENCES,
            "match_bytes_returned": False,
            "sample_scan_complete": True,
            "result_truncated": False,
            "captured_stdout_bytes": (
                process_result.stdout_bytes_observed
            ),
            "captured_stderr_bytes": (
                process_result.stderr_bytes_observed
            ),
            "peak_private_commit_bytes": (
                process_result.peak_private_commit_bytes
            ),
            "job_object_used": process_result.job_object_used,
        },
        "limitations": [
            "ruleset_provenance_is_operator_declared_not_cryptographically_verified",
            "license_declaration_is_not_legal_or_compatibility_verification",
            "rule_match_is_not_malware_or_infection_verdict",
            "no_match_is_not_safety_or_historical_absence_proof",
            "static_pattern_scan_does_not_execute_or_unpack_the_sample",
            "matched_bytes_rule_source_raw_sample_and_host_path_not_returned",
            "no_reputation_sandbox_network_ioc_promotion_or_remediation",
        ],
        "advisory_only": True,
        "confirmed_fact": False,
        "malware_confirmed": False,
        "host_infection_confirmed": False,
        "incident_attribution": False,
        "sample_executed": False,
        "network_used": False,
        "external_lookup_performed": False,
        "raw_sample_not_returned": True,
        "raw_rules_not_returned": True,
        "matched_bytes_not_returned": True,
        "host_path_not_returned": True,
        "rule_match_is_not_malware_verdict": True,
        "no_match_is_not_safety_or_absence_proof": True,
        "ruleset_provenance_is_operator_declaration": True,
        "license_legality_not_verified": True,
        "partial_result_returned": False,
    }


def _raise_for_process_result(
    result: BoundedProcessResult,
    *,
    pack_manifest_sha256: str,
    ruleset_pack_sha256: str,
) -> None:
    common = {
        "stdout_bytes": result.stdout_bytes_observed,
        "stderr_bytes": result.stderr_bytes_observed,
        "peak_private_commit_bytes": result.peak_private_commit_bytes,
        "pack_manifest_sha256": pack_manifest_sha256,
        "ruleset_pack_sha256": ruleset_pack_sha256,
    }
    if result.cancelled:
        raise YaraXAnalysisError(
            "yara_x_cancelled",
            "YARA-X scan was cancelled.",
            **common,
        )
    if result.timed_out:
        raise YaraXAnalysisError(
            "yara_x_timed_out",
            "YARA-X scan timed out.",
            **common,
        )
    if result.memory_limit_exceeded:
        raise YaraXAnalysisError(
            "yara_x_memory_limit_exceeded",
            "YARA-X scan exceeded its memory boundary.",
            **common,
        )
    if result.output_limit_exceeded:
        raise YaraXAnalysisError(
            "yara_x_output_limit_exceeded",
            "YARA-X output exceeded its boundary.",
            **common,
        )
    if result.return_code != 0:
        code = (
            "yara_x_timed_out"
            if _is_exact_engine_timeout(result.stderr)
            else "yara_x_scan_failed"
        )
        raise YaraXAnalysisError(
            code,
            "YARA-X compilation or scan returned a controlled failure.",
            **common,
        )


def _is_exact_engine_timeout(stderr: bytes) -> bool:
    try:
        lines = [
            line.strip().casefold()
            for line in stderr.decode("utf-8", errors="strict").splitlines()
            if line.strip()
        ]
    except UnicodeDecodeError:
        return False
    return bool(lines) and lines[-1] in {
        "error: scan timeout",
        "error: scan error: timeout",
        "error: timeout",
    }


def _verify_toolpack_unchanged(
    before: YaraXToolPack,
    after: YaraXToolPack,
) -> None:
    if (
        os.path.normcase(str(before.root))
        != os.path.normcase(str(after.root))
        or os.path.normcase(str(before.executable))
        != os.path.normcase(str(after.executable))
        or before.engine_version != after.engine_version
        or before.engine_tag != after.engine_tag
        or before.source_commit != after.source_commit
        or before.file_count != after.file_count
        or before.total_bytes != after.total_bytes
        or not hmac.compare_digest(
            before.files_manifest_sha256,
            after.files_manifest_sha256,
        )
        or not hmac.compare_digest(before.lock_sha256, after.lock_sha256)
    ):
        raise YaraXToolPackIntegrityError(
            "yara_x_tool_pack_integrity_failed",
            "YARA-X Tool Pack changed during analysis.",
        )


def _verify_owned_file(path: Path, expected_sha256: str) -> None:
    try:
        value = path.lstat()
        actual = sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise YaraXAnalysisError(
            "yara_x_scratch_integrity_failed",
            "Server-owned YARA-X material is unavailable.",
        ) from exc
    if (
        not stat.S_ISREG(value.st_mode)
        or value.st_nlink != 1
        or path.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
        or not hmac.compare_digest(actual, expected_sha256)
    ):
        raise YaraXAnalysisError(
            "yara_x_scratch_integrity_failed",
            "Server-owned YARA-X material failed integrity verification.",
        )


def _sha256_stream(stream: BinaryIO) -> str:
    digest = sha256()
    stream.seek(0)
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def _create_scratch(
    runtime: RuntimePaths,
) -> tuple[Path, Path, Path, bool, bool]:
    runtime_root = runtime.traceusb_home / "_rt"
    yara_root = runtime_root / "yara-x"
    runtime_root_created = False
    yara_root_created = False
    scratch: Path | None = None
    try:
        home = runtime.traceusb_home.resolve(strict=True)
        _assert_directory_no_reparse(home)
        runtime_root = home / "_rt"
        if runtime_root.exists():
            _assert_directory_no_reparse(runtime_root)
        else:
            runtime_root.mkdir()
            runtime_root_created = True
        yara_root = runtime_root / "yara-x"
        if yara_root.exists():
            _assert_directory_no_reparse(yara_root)
        else:
            yara_root.mkdir()
            yara_root_created = True
        scratch = Path(tempfile.mkdtemp(prefix="run-", dir=yara_root))
        (scratch / "temp").mkdir()
        _assert_directory_no_reparse(scratch)
        _assert_directory_no_reparse(scratch / "temp")
        return (
            scratch,
            yara_root,
            runtime_root,
            yara_root_created,
            runtime_root_created,
        )
    except (OSError, ValueError) as exc:
        if scratch is not None:
            _remove_owned_scratch(
                scratch,
                yara_root,
                runtime_root,
                remove_yara_root=yara_root_created,
                remove_runtime_root=runtime_root_created,
            )
        else:
            if yara_root_created:
                with contextlib.suppress(OSError):
                    yara_root.rmdir()
            if runtime_root_created:
                with contextlib.suppress(OSError):
                    runtime_root.rmdir()
        raise YaraXAnalysisError(
            "yara_x_scratch_failed",
            "YARA-X scratch workspace could not be created.",
        ) from exc


def _assert_directory_no_reparse(path: Path) -> None:
    value = path.lstat()
    if (
        not stat.S_ISDIR(value.st_mode)
        or path.is_symlink()
        or int(getattr(value, "st_file_attributes", 0)) & _REPARSE_ATTRIBUTE
    ):
        raise ValueError("YARA-X scratch path must be canonical.")


def _remove_owned_scratch(
    scratch: Path,
    yara_root: Path,
    runtime_root: Path,
    *,
    remove_yara_root: bool,
    remove_runtime_root: bool,
) -> None:
    if (
        scratch.parent != yara_root
        or yara_root.parent != runtime_root
        or not scratch.name.startswith("run-")
    ):
        return
    with contextlib.suppress(OSError, ValueError):
        if scratch.exists():
            _assert_directory_no_reparse(scratch)
            shutil.rmtree(scratch)
    if remove_yara_root:
        with contextlib.suppress(OSError):
            yara_root.rmdir()
    if remove_runtime_root:
        with contextlib.suppress(OSError):
            runtime_root.rmdir()


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate YARA-X output JSON key.")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"Non-finite YARA-X JSON value: {value}")


def _opaque_digest(value: str) -> str:
    return value if re.fullmatch(r"[0-9a-f]{64}", value or "") else ""


__all__ = [
    "YaraXAnalysisError",
    "YaraXEvidenceInvalid",
    "YaraXOutputInvalid",
    "analyze_yara_x_scoped",
    "build_yara_x_environment",
    "build_yara_x_invocation",
    "canonical_yara_x_evidence_ids",
    "parse_yara_x_ndjson",
]
