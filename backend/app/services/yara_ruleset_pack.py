from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import io
import ipaddress
import json
from pathlib import Path, PurePosixPath
import re
import struct
from typing import Any, BinaryIO, Iterable, Sequence
import unicodedata
from urllib.parse import urlsplit
import zipfile

from app.services.yara_x_profile import (
    YARA_RULESET_LICENSE_MAX_BYTES,
    YARA_RULESET_LICENSE_PATH,
    YARA_RULESET_LICENSE_REVIEW_STATUS,
    YARA_RULESET_MANIFEST_MAX_BYTES,
    YARA_RULESET_MEMBER_PATH_MAX_CHARS,
    YARA_RULESET_MEMBER_SEGMENT_MAX_CHARS,
    YARA_RULESET_PACK_MAX_BYTES,
    YARA_RULESET_PACK_SCHEMA,
    YARA_RULESET_PROVENANCE_STATUS,
    YARA_RULESET_SOURCE_KINDS,
    YARA_RULESET_UNCOMPRESSED_MAX_BYTES,
    YARA_RULE_SOURCE_MAX_BYTES,
    YARA_RULE_SOURCE_MAX_FILES,
    YARA_RULE_SOURCE_MIN_FILES,
    YARA_RULE_SOURCE_TOTAL_MAX_BYTES,
    YARA_X_ALLOWED_MODULES,
    YARA_X_NAMESPACE,
    YARA_X_STATIC_MODULES_PROFILE,
)


_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_YARA_IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CONTROL_PATTERN = re.compile(r"[\x00-\x1f\x7f]")
_WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{index}" for index in range(1, 10)}
    | {f"lpt{index}" for index in range(1, 10)}
)
_ROOT_KEYS = frozenset(
    {
        "schema_version",
        "ruleset",
        "source",
        "license",
        "compile_policy",
        "rules",
        "payload_files_manifest_algorithm",
        "payload_files_manifest_sha256",
        "total_rule_bytes",
    }
)
_RULESET_KEYS = frozenset({"name", "version", "namespace"})
_SOURCE_KEYS = frozenset(
    {"kind", "uri", "revision", "provenance_status"}
)
_LICENSE_KEYS = frozenset(
    {
        "expression",
        "file",
        "review_status",
        "redistribution_in_traceusb",
    }
)
_COMPILE_POLICY_KEYS = frozenset(
    {
        "includes_allowed",
        "external_variables_allowed",
        "module_data_allowed",
        "imported_modules",
        "allowed_modules_profile",
    }
)
_RULE_KEYS = frozenset({"path", "size", "sha256"})
_ALLOWED_COMPRESSION = frozenset(
    {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
)
_EOCD_SIGNATURE = b"PK\x05\x06"
_ZIP64_LOCATOR_SIGNATURE = b"PK\x06\x07"
_ZIP64_EOCD_SIGNATURE = b"PK\x06\x06"


class YaraRulesetPackError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class YaraRulesetPolicyRejected(YaraRulesetPackError):
    pass


@dataclass(frozen=True, slots=True)
class YaraRuleSource:
    path: str
    size: int
    sha256: str
    content: bytes


@dataclass(frozen=True, slots=True)
class YaraRulesetPack:
    name: str
    version: str
    namespace: str
    source_kind: str
    source_uri: str
    source_revision: str
    provenance_status: str
    license_expression: str
    license_review_status: str
    license_size: int
    license_sha256: str
    imported_modules: tuple[str, ...]
    rules: tuple[YaraRuleSource, ...]
    total_rule_bytes: int
    payload_files_manifest_sha256: str

    def public_metadata(self) -> dict[str, Any]:
        return {
            "schema_version": YARA_RULESET_PACK_SCHEMA,
            "name": self.name,
            "version": self.version,
            "namespace": self.namespace,
            "source": {
                "kind": self.source_kind,
                "uri": self.source_uri,
                "revision": self.source_revision,
                "provenance_status": self.provenance_status,
            },
            "license": {
                "expression": self.license_expression,
                "review_status": self.license_review_status,
                "file": YARA_RULESET_LICENSE_PATH,
                "size": self.license_size,
                "sha256": self.license_sha256,
                "redistribution_in_traceusb": False,
            },
            "compile_policy": {
                "includes_allowed": False,
                "external_variables_allowed": False,
                "module_data_allowed": False,
                "imported_modules": list(self.imported_modules),
                "allowed_modules_profile": YARA_X_STATIC_MODULES_PROFILE,
            },
            "rule_file_count": len(self.rules),
            "total_rule_bytes": self.total_rule_bytes,
            "rules": [
                {
                    "path": item.path,
                    "size": item.size,
                    "sha256": item.sha256,
                }
                for item in self.rules
            ],
            "payload_files_manifest_sha256": (
                self.payload_files_manifest_sha256
            ),
            "operator_declaration_only": True,
            "license_legality_not_verified": True,
            "rule_source_not_returned": True,
        }


def preview_yara_ruleset(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    with source.open("rb") as stream:
        pack = load_yara_ruleset_pack(stream)
    return {
        "format": "yara_ruleset_pack",
        "binary": True,
        "size": source.stat().st_size,
        **pack.public_metadata(),
    }


def load_yara_ruleset_pack(
    stream: BinaryIO,
    *,
    protected_values: Sequence[str] = (),
) -> YaraRulesetPack:
    size = _stream_size(stream)
    if not 1 <= size <= YARA_RULESET_PACK_MAX_BYTES:
        raise _invalid("YARA Ruleset Pack ZIP size is invalid.")
    _validate_single_disk_zip(stream, size)
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream, mode="r", allowZip64=True) as archive:
            if archive.comment:
                raise _invalid("YARA Ruleset Pack ZIP comments are not allowed.")
            infos = archive.infolist()
            normalized_infos = _validate_zip_members(infos)
            by_name = {item.filename: item for item in normalized_infos}
            names = set(by_name)
            if "manifest.json" not in names:
                raise _invalid("YARA Ruleset Pack manifest is missing.")
            if YARA_RULESET_LICENSE_PATH not in names:
                raise _invalid("YARA Ruleset Pack license is missing.")
            rule_paths = sorted(
                name
                for name in names
                if name.startswith("rules/")
                and name.lower().endswith((".yar", ".yara"))
            )
            expected_names = {
                "manifest.json",
                YARA_RULESET_LICENSE_PATH,
                *rule_paths,
            }
            if names != expected_names or not (
                YARA_RULE_SOURCE_MIN_FILES
                <= len(rule_paths)
                <= YARA_RULE_SOURCE_MAX_FILES
            ):
                raise _invalid(
                    "YARA Ruleset Pack exact member closure is invalid."
                )

            manifest_bytes = _read_zip_member(
                archive,
                by_name["manifest.json"],
                YARA_RULESET_MANIFEST_MAX_BYTES,
            )
            license_bytes = _read_zip_member(
                archive,
                by_name[YARA_RULESET_LICENSE_PATH],
                YARA_RULESET_LICENSE_MAX_BYTES,
            )
            _strict_utf8_text(
                license_bytes,
                "YARA Ruleset Pack license",
                allow_empty=False,
                pack_structure=True,
            )
            rules: list[YaraRuleSource] = []
            for path in rule_paths:
                content = _read_zip_member(
                    archive,
                    by_name[path],
                    YARA_RULE_SOURCE_MAX_BYTES,
                )
                rules.append(
                    YaraRuleSource(
                        path=path,
                        size=len(content),
                        sha256=sha256(content).hexdigest(),
                        content=content,
                    )
                )
    except YaraRulesetPackError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        OSError,
        RuntimeError,
        ValueError,
    ) as exc:
        raise _invalid("YARA Ruleset Pack ZIP is invalid.") from exc
    finally:
        stream.seek(0)

    total_rule_bytes = sum(item.size for item in rules)
    if (
        total_rule_bytes > YARA_RULE_SOURCE_TOTAL_MAX_BYTES
        or sum(item.file_size for item in normalized_infos)
        > YARA_RULESET_UNCOMPRESSED_MAX_BYTES
    ):
        raise _invalid("YARA Ruleset Pack uncompressed size exceeds the limit.")

    manifest = _parse_manifest(manifest_bytes)
    pack = _validate_manifest(
        manifest,
        license_bytes=license_bytes,
        rules=rules,
    )
    actual_imports: list[str] = []
    for rule in rules:
        text = _strict_utf8_text(
            rule.content,
            f"YARA rule source {rule.path}",
            allow_empty=False,
            reject_bom=True,
        )
        for protected in protected_values:
            if protected and protected in text:
                raise YaraRulesetPolicyRejected(
                    "yara_ruleset_policy_rejected",
                    "YARA rule source contains a protected runtime value.",
                )
        actual_imports.extend(_lexical_preflight(text))
    if len(actual_imports) != len(set(actual_imports)):
        raise YaraRulesetPolicyRejected(
            "yara_ruleset_policy_rejected",
            "YARA rules contain duplicate module imports.",
        )
    if tuple(sorted(actual_imports)) != pack.imported_modules:
        raise YaraRulesetPolicyRejected(
            "yara_ruleset_policy_rejected",
            "YARA rule imports do not match the manifest compile policy.",
        )
    return pack


def build_yara_ruleset_manifest(
    *,
    name: str,
    version: str,
    source_kind: str,
    source_uri: str,
    source_revision: str,
    license_expression: str,
    license_bytes: bytes,
    rules: Iterable[YaraRuleSource],
) -> dict[str, Any]:
    rule_list = sorted(rules, key=lambda item: item.path)
    imports: list[str] = []
    for rule in rule_list:
        text = _strict_utf8_text(
            rule.content,
            f"YARA rule source {rule.path}",
            allow_empty=False,
            reject_bom=True,
        )
        imports.extend(_lexical_preflight(text))
    if len(imports) != len(set(imports)):
        raise YaraRulesetPolicyRejected(
            "yara_ruleset_policy_rejected",
            "YARA rules contain duplicate module imports.",
        )
    payload_entries = [
        {
            "path": YARA_RULESET_LICENSE_PATH,
            "size": len(license_bytes),
            "sha256": sha256(license_bytes).hexdigest(),
        },
        *[
            {"path": item.path, "size": item.size, "sha256": item.sha256}
            for item in rule_list
        ],
    ]
    return {
        "schema_version": YARA_RULESET_PACK_SCHEMA,
        "ruleset": {
            "name": name,
            "version": version,
            "namespace": YARA_X_NAMESPACE,
        },
        "source": {
            "kind": source_kind,
            "uri": source_uri,
            "revision": source_revision,
            "provenance_status": YARA_RULESET_PROVENANCE_STATUS,
        },
        "license": {
            "expression": license_expression,
            "file": YARA_RULESET_LICENSE_PATH,
            "review_status": YARA_RULESET_LICENSE_REVIEW_STATUS,
            "redistribution_in_traceusb": False,
        },
        "compile_policy": {
            "includes_allowed": False,
            "external_variables_allowed": False,
            "module_data_allowed": False,
            "imported_modules": sorted(imports),
            "allowed_modules_profile": YARA_X_STATIC_MODULES_PROFILE,
        },
        "rules": [
            {"path": item.path, "size": item.size, "sha256": item.sha256}
            for item in rule_list
        ],
        "payload_files_manifest_algorithm": (
            "sha256-lf-path-size-sha256-v1"
        ),
        "payload_files_manifest_sha256": _payload_manifest_digest(
            payload_entries
        ),
        "total_rule_bytes": sum(item.size for item in rule_list),
    }


def _validate_zip_members(
    infos: Sequence[zipfile.ZipInfo],
) -> list[zipfile.ZipInfo]:
    if not infos:
        raise _invalid("YARA Ruleset Pack ZIP is empty.")
    names: set[str] = set()
    folded_names: set[str] = set()
    normalized_names: set[str] = set()
    total_uncompressed = 0
    result: list[zipfile.ZipInfo] = []
    for info in infos:
        name = _validate_member_path(info.filename)
        if name in names:
            raise _invalid("YARA Ruleset Pack contains a duplicate member.")
        folded = name.casefold()
        normalized = unicodedata.normalize("NFC", name)
        if folded in folded_names or normalized in normalized_names:
            raise _invalid(
                "YARA Ruleset Pack member paths collide canonically."
            )
        names.add(name)
        folded_names.add(folded)
        normalized_names.add(normalized)
        if (
            info.is_dir()
            or info.flag_bits & 0x1
            or info.flag_bits & 0x8
            or info.compress_type not in _ALLOWED_COMPRESSION
            or info.file_size < 0
            or info.compress_size < 0
            or int(getattr(info, "volume", 0)) != 0
        ):
            raise _invalid(
                "YARA Ruleset Pack ZIP member flags are not allowed."
            )
        if any(ord(char) > 127 for char in name) and not (
            info.flag_bits & 0x800
        ):
            raise _invalid(
                "Non-ASCII YARA Ruleset Pack paths require UTF-8 encoding."
            )
        _validate_zip_extra(info.extra)
        _validate_zip_member_type(info)
        total_uncompressed += info.file_size
        if total_uncompressed > YARA_RULESET_UNCOMPRESSED_MAX_BYTES:
            raise _invalid(
                "YARA Ruleset Pack uncompressed size exceeds the limit."
            )
        result.append(info)
    return result


def _validate_zip_member_type(info: zipfile.ZipInfo) -> None:
    unix_mode = (info.external_attr >> 16) & 0xFFFF
    unix_type = unix_mode & 0o170000
    if info.create_system == 3 and unix_type not in {0, 0o100000}:
        raise _invalid(
            "YARA Ruleset Pack members must be regular files."
        )
    dos_attributes = info.external_attr & 0xFFFF
    if dos_attributes & 0x10 or dos_attributes & 0x400:
        raise _invalid(
            "YARA Ruleset Pack directory or reparse members are not allowed."
        )


def _validate_zip_extra(value: bytes) -> None:
    cursor = 0
    while cursor < len(value):
        if len(value) - cursor < 4:
            raise _invalid("YARA Ruleset Pack ZIP extra field is invalid.")
        field_id, field_size = struct.unpack_from("<HH", value, cursor)
        cursor += 4
        if cursor + field_size > len(value):
            raise _invalid("YARA Ruleset Pack ZIP extra field is invalid.")
        if field_id != 0x0001:
            raise _invalid(
                "YARA Ruleset Pack ZIP contains an unsupported extra field."
            )
        cursor += field_size


def _validate_member_path(value: str) -> str:
    if (
        type(value) is not str
        or not value
        or len(value) > YARA_RULESET_MEMBER_PATH_MAX_CHARS
        or "\\" in value
        or "\x00" in value
        or unicodedata.normalize("NFC", value) != value
    ):
        raise _invalid("YARA Ruleset Pack member path is invalid.")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or str(path) != value
        or any(
            not part
            or part in {".", ".."}
            or len(part) > YARA_RULESET_MEMBER_SEGMENT_MAX_CHARS
            or part.endswith((" ", "."))
            or ":" in part
            or _CONTROL_PATTERN.search(part)
            or part.split(".", 1)[0].casefold() in _WINDOWS_RESERVED_NAMES
            for part in path.parts
        )
    ):
        raise _invalid("YARA Ruleset Pack member path is unsafe.")
    return value


def _read_zip_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    max_bytes: int,
) -> bytes:
    if info.file_size > max_bytes:
        raise _invalid("YARA Ruleset Pack member exceeds its size limit.")
    try:
        with archive.open(info, mode="r") as source:
            content = source.read(max_bytes + 1)
            extra = source.read(1)
    except (OSError, RuntimeError, zipfile.BadZipFile, ValueError) as exc:
        raise _invalid("YARA Ruleset Pack member integrity failed.") from exc
    if (
        len(content) != info.file_size
        or len(content) > max_bytes
        or extra
    ):
        raise _invalid("YARA Ruleset Pack member size is inconsistent.")
    return content


def _parse_manifest(value: bytes) -> dict[str, Any]:
    text = _strict_utf8_text(
        value,
        "YARA Ruleset Pack manifest",
        allow_empty=False,
        reject_bom=True,
        pack_structure=True,
    )
    try:
        manifest = json.loads(
            text,
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_non_finite,
        )
    except (json.JSONDecodeError, ValueError) as exc:
        raise _invalid("YARA Ruleset Pack manifest JSON is invalid.") from exc
    if type(manifest) is not dict:
        raise _invalid("YARA Ruleset Pack manifest root is invalid.")
    return manifest


def _validate_manifest(
    value: dict[str, Any],
    *,
    license_bytes: bytes,
    rules: Sequence[YaraRuleSource],
) -> YaraRulesetPack:
    if set(value) != _ROOT_KEYS:
        raise _invalid("YARA Ruleset Pack manifest root schema is invalid.")
    if value.get("schema_version") != YARA_RULESET_PACK_SCHEMA:
        raise _invalid("YARA Ruleset Pack manifest version is invalid.")

    ruleset = _exact_object(
        value.get("ruleset"),
        _RULESET_KEYS,
        "ruleset",
    )
    name = _bounded_manifest_text(ruleset.get("name"), 128, "ruleset.name")
    version = _bounded_manifest_text(
        ruleset.get("version"),
        64,
        "ruleset.version",
    )
    if ruleset.get("namespace") != YARA_X_NAMESPACE:
        raise _invalid("YARA Ruleset Pack namespace is invalid.")

    source = _exact_object(value.get("source"), _SOURCE_KEYS, "source")
    source_kind = source.get("kind")
    if source_kind not in YARA_RULESET_SOURCE_KINDS:
        raise _invalid("YARA Ruleset Pack source kind is invalid.")
    source_uri = _validate_source_uri(source.get("uri"))
    source_revision = _bounded_manifest_text(
        source.get("revision"),
        128,
        "source.revision",
        allow_empty=False,
    )
    if source.get("provenance_status") != YARA_RULESET_PROVENANCE_STATUS:
        raise _invalid("YARA Ruleset Pack provenance status is invalid.")

    license_value = _exact_object(
        value.get("license"),
        _LICENSE_KEYS,
        "license",
    )
    license_expression = _bounded_manifest_text(
        license_value.get("expression"),
        128,
        "license.expression",
    )
    if license_expression.casefold() in {"unknown", "none", "unlicensed"}:
        raise _invalid("YARA Ruleset Pack license declaration is invalid.")
    if (
        license_value.get("file") != YARA_RULESET_LICENSE_PATH
        or license_value.get("review_status")
        != YARA_RULESET_LICENSE_REVIEW_STATUS
        or license_value.get("redistribution_in_traceusb") is not False
    ):
        raise _invalid("YARA Ruleset Pack license policy is invalid.")

    compile_policy = _exact_object(
        value.get("compile_policy"),
        _COMPILE_POLICY_KEYS,
        "compile_policy",
    )
    imported_modules = compile_policy.get("imported_modules")
    if (
        compile_policy.get("includes_allowed") is not False
        or compile_policy.get("external_variables_allowed") is not False
        or compile_policy.get("module_data_allowed") is not False
        or compile_policy.get("allowed_modules_profile")
        != YARA_X_STATIC_MODULES_PROFILE
        or type(imported_modules) is not list
        or imported_modules != sorted(imported_modules)
        or len(imported_modules) != len(set(imported_modules))
        or any(
            type(item) is not str or item not in YARA_X_ALLOWED_MODULES
            for item in imported_modules
        )
    ):
        raise _invalid("YARA Ruleset Pack compile policy is invalid.")

    manifest_rules = value.get("rules")
    if (
        type(manifest_rules) is not list
        or not (
            YARA_RULE_SOURCE_MIN_FILES
            <= len(manifest_rules)
            <= YARA_RULE_SOURCE_MAX_FILES
        )
    ):
        raise _invalid("YARA Ruleset Pack rule manifest is invalid.")
    normalized_rules: list[dict[str, Any]] = []
    for item in manifest_rules:
        rule = _exact_object(item, _RULE_KEYS, "rule")
        path = _validate_member_path(rule.get("path"))
        if (
            not path.startswith("rules/")
            or not path.lower().endswith((".yar", ".yara"))
            or type(rule.get("size")) is not int
            or not 1 <= rule["size"] <= YARA_RULE_SOURCE_MAX_BYTES
            or type(rule.get("sha256")) is not str
            or not _SHA256_PATTERN.fullmatch(rule["sha256"])
        ):
            raise _invalid("YARA Ruleset Pack rule entry is invalid.")
        normalized_rules.append(
            {
                "path": path,
                "size": rule["size"],
                "sha256": rule["sha256"],
            }
        )
    if normalized_rules != sorted(
        normalized_rules,
        key=lambda item: item["path"],
    ):
        raise _invalid("YARA Ruleset Pack rules must be path-sorted.")
    if len({item["path"].casefold() for item in normalized_rules}) != len(
        normalized_rules
    ):
        raise _invalid("YARA Ruleset Pack rule paths collide.")

    actual_rules = [
        {"path": item.path, "size": item.size, "sha256": item.sha256}
        for item in rules
    ]
    if normalized_rules != actual_rules:
        raise _invalid(
            "YARA Ruleset Pack rule manifest does not match ZIP members."
        )
    total_rule_bytes = value.get("total_rule_bytes")
    if (
        type(total_rule_bytes) is not int
        or total_rule_bytes != sum(item.size for item in rules)
        or total_rule_bytes > YARA_RULE_SOURCE_TOTAL_MAX_BYTES
    ):
        raise _invalid("YARA Ruleset Pack total rule bytes are invalid.")
    if (
        value.get("payload_files_manifest_algorithm")
        != "sha256-lf-path-size-sha256-v1"
        or type(value.get("payload_files_manifest_sha256")) is not str
        or not _SHA256_PATTERN.fullmatch(
            value["payload_files_manifest_sha256"]
        )
    ):
        raise _invalid("YARA Ruleset Pack payload digest is invalid.")
    payload_entries = [
        {
            "path": YARA_RULESET_LICENSE_PATH,
            "size": len(license_bytes),
            "sha256": sha256(license_bytes).hexdigest(),
        },
        *actual_rules,
    ]
    if value["payload_files_manifest_sha256"] != _payload_manifest_digest(
        payload_entries
    ):
        raise _invalid(
            "YARA Ruleset Pack payload manifest does not match ZIP members."
        )
    return YaraRulesetPack(
        name=name,
        version=version,
        namespace=YARA_X_NAMESPACE,
        source_kind=source_kind,
        source_uri=source_uri,
        source_revision=source_revision,
        provenance_status=YARA_RULESET_PROVENANCE_STATUS,
        license_expression=license_expression,
        license_review_status=YARA_RULESET_LICENSE_REVIEW_STATUS,
        license_size=len(license_bytes),
        license_sha256=sha256(license_bytes).hexdigest(),
        imported_modules=tuple(imported_modules),
        rules=tuple(rules),
        total_rule_bytes=total_rule_bytes,
        payload_files_manifest_sha256=(
            value["payload_files_manifest_sha256"]
        ),
    )


def _lexical_preflight(value: str) -> list[str]:
    tokens: list[tuple[str, str]] = []
    cursor = 0
    length = len(value)
    previous_identifier = ""
    previous_significant = ""
    while cursor < length:
        char = value[cursor]
        if char.isspace():
            cursor += 1
            continue
        if char == "/" and cursor + 1 < length:
            next_char = value[cursor + 1]
            if next_char == "/":
                newline = value.find("\n", cursor + 2)
                cursor = length if newline < 0 else newline + 1
                continue
            if next_char == "*":
                end = value.find("*/", cursor + 2)
                if end < 0:
                    raise _policy("YARA rule contains an unterminated comment.")
                cursor = end + 2
                continue
        if char == '"':
            text, cursor = _consume_quoted_string(value, cursor)
            tokens.append(("string", text))
            previous_identifier = ""
            previous_significant = '"'
            continue
        if char == "/":
            if previous_significant in {"", "=", "(", ",", ":", "[", "{"} or (
                previous_identifier == "matches"
            ):
                cursor = _consume_regex(value, cursor)
                previous_identifier = ""
                previous_significant = "/"
                continue
            if previous_significant in {")", "]", "}"} or (
                previous_significant
                and (
                    previous_significant.isalnum()
                    or previous_significant in {"_", '"'}
                )
            ):
                cursor += 1
                previous_identifier = ""
                previous_significant = "/"
                continue
            raise _policy("YARA rule slash syntax is ambiguous.")
        if char.isalpha() or char == "_":
            end = cursor + 1
            while end < length and (
                value[end].isalnum() or value[end] == "_"
            ):
                end += 1
            identifier = value[cursor:end]
            tokens.append(("identifier", identifier))
            previous_identifier = identifier
            previous_significant = identifier[-1]
            cursor = end
            continue
        if ord(char) < 32 and char not in "\t\r\n":
            raise _policy("YARA rule contains a control character.")
        previous_identifier = ""
        previous_significant = char
        cursor += 1

    if not tokens:
        raise _policy("YARA rule contains no lexical token.")
    imports: list[str] = []
    for index, (kind, token) in enumerate(tokens):
        if kind != "identifier":
            continue
        folded = token.casefold()
        if folded == "include":
            raise _policy("YARA include directives are not allowed.")
        if folded != "import":
            continue
        if index + 1 >= len(tokens) or tokens[index + 1][0] != "string":
            raise _policy("YARA import directive is invalid.")
        module = tokens[index + 1][1]
        if (
            not _YARA_IDENTIFIER_PATTERN.fullmatch(module)
            or module not in YARA_X_ALLOWED_MODULES
        ):
            raise _policy("YARA imported module is not allowed.")
        imports.append(module)
    return imports


def _consume_quoted_string(value: str, start: int) -> tuple[str, int]:
    cursor = start + 1
    result: list[str] = []
    while cursor < len(value):
        char = value[cursor]
        if char in "\r\n":
            raise _policy("YARA quoted string is unterminated.")
        if char == "\\":
            if cursor + 1 >= len(value):
                raise _policy("YARA quoted string escape is unterminated.")
            escaped = value[cursor + 1]
            if escaped in {'"', "\\", "n", "r", "t"}:
                result.append(
                    {
                        "n": "\n",
                        "r": "\r",
                        "t": "\t",
                    }.get(escaped, escaped)
                )
                cursor += 2
                continue
            if escaped == "x":
                digits = value[cursor + 2 : cursor + 4]
                if len(digits) != 2 or not all(
                    item in "0123456789abcdefABCDEF" for item in digits
                ):
                    raise _policy("YARA quoted string hex escape is invalid.")
                result.append(chr(int(digits, 16)))
                cursor += 4
                continue
            raise _policy("YARA quoted string escape is unsupported.")
        if char == '"':
            return "".join(result), cursor + 1
        result.append(char)
        cursor += 1
    raise _policy("YARA quoted string is unterminated.")


def _consume_regex(value: str, start: int) -> int:
    cursor = start + 1
    escaped = False
    in_class = False
    while cursor < len(value):
        char = value[cursor]
        if char in "\r\n":
            raise _policy("YARA regex literal is unterminated.")
        if escaped:
            escaped = False
            cursor += 1
            continue
        if char == "\\":
            escaped = True
            cursor += 1
            continue
        if char == "[":
            in_class = True
            cursor += 1
            continue
        if char == "]" and in_class:
            in_class = False
            cursor += 1
            continue
        if char == "/" and not in_class:
            cursor += 1
            while cursor < len(value) and value[cursor] in {"i", "s"}:
                cursor += 1
            return cursor
        cursor += 1
    raise _policy("YARA regex literal is unterminated.")


def _strict_utf8_text(
    value: bytes,
    label: str,
    *,
    allow_empty: bool,
    reject_bom: bool = False,
    pack_structure: bool = False,
) -> str:
    error = _invalid if pack_structure else _policy
    if reject_bom and value.startswith(b"\xef\xbb\xbf"):
        raise error(f"{label} must not contain a UTF-8 BOM.")
    if b"\x00" in value:
        raise error(f"{label} must not contain NUL.")
    try:
        text = value.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise error(f"{label} must be strict UTF-8.") from exc
    if not allow_empty and not text.strip():
        raise error(f"{label} must not be empty.")
    return text


def _bounded_manifest_text(
    value: Any,
    limit: int,
    field: str,
    *,
    allow_empty: bool = False,
) -> str:
    if (
        type(value) is not str
        or (not allow_empty and not value)
        or len(value) > limit
        or unicodedata.normalize("NFC", value) != value
        or _CONTROL_PATTERN.search(value)
    ):
        raise _invalid(f"YARA Ruleset Pack {field} is invalid.")
    return value


def _validate_source_uri(value: Any) -> str:
    if value == "":
        return ""
    text = _bounded_manifest_text(value, 2048, "source.uri")
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except ValueError as exc:
        raise _invalid("YARA Ruleset Pack source URI is invalid.") from exc
    hostname = (parsed.hostname or "").casefold().rstrip(".")
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or port not in {None, 443}
        or not hostname
        or hostname == "localhost"
        or hostname.endswith(".localhost")
        or "\\" in text
    ):
        raise _invalid("YARA Ruleset Pack source URI is invalid.")
    try:
        address = ipaddress.ip_address(hostname.strip("[]"))
    except ValueError:
        address = None
    if address is not None and (
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_unspecified
    ):
        raise _invalid("YARA Ruleset Pack source URI is invalid.")
    return text


def _exact_object(
    value: Any,
    keys: frozenset[str],
    field: str,
) -> dict[str, Any]:
    if type(value) is not dict or set(value) != keys:
        raise _invalid(f"YARA Ruleset Pack {field} schema is invalid.")
    return value


def _payload_manifest_digest(files: Sequence[dict[str, Any]]) -> str:
    value = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(files, key=lambda item: item["path"])
    )
    return sha256(value.encode("utf-8")).hexdigest()


def _stream_size(stream: BinaryIO) -> int:
    stream.seek(0, io.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    return size


def _validate_single_disk_zip(stream: BinaryIO, size: int) -> None:
    read_size = min(size, 65_557)
    stream.seek(size - read_size)
    tail = stream.read(read_size)
    offset = tail.rfind(_EOCD_SIGNATURE)
    if offset < 0 or len(tail) - offset < 22:
        raise _invalid("YARA Ruleset Pack ZIP end record is missing.")
    absolute_offset = size - read_size + offset
    (
        disk_number,
        central_disk,
        disk_entries,
        total_entries,
        central_size,
        central_offset,
        comment_length,
    ) = struct.unpack_from("<HHHHIIH", tail, offset + 4)
    if absolute_offset + 22 + comment_length != size:
        raise _invalid("YARA Ruleset Pack ZIP trailing data is not allowed.")
    zip64 = (
        disk_number == 0xFFFF
        or central_disk == 0xFFFF
        or disk_entries == 0xFFFF
        or total_entries == 0xFFFF
        or central_size == 0xFFFFFFFF
        or central_offset == 0xFFFFFFFF
    )
    if not zip64:
        if (
            disk_number != 0
            or central_disk != 0
            or disk_entries != total_entries
        ):
            raise _invalid("YARA Ruleset Pack must be a single-disk ZIP.")
        return
    locator_offset = absolute_offset - 20
    if locator_offset < 0:
        raise _invalid("YARA Ruleset Pack ZIP64 locator is missing.")
    stream.seek(locator_offset)
    locator = stream.read(20)
    if len(locator) != 20 or locator[:4] != _ZIP64_LOCATOR_SIGNATURE:
        raise _invalid("YARA Ruleset Pack ZIP64 locator is invalid.")
    zip64_disk, zip64_eocd_offset, total_disks = struct.unpack_from(
        "<IQI",
        locator,
        4,
    )
    if zip64_disk != 0 or total_disks != 1:
        raise _invalid("YARA Ruleset Pack must be a single-disk ZIP64.")
    stream.seek(zip64_eocd_offset)
    header = stream.read(56)
    if len(header) < 56 or header[:4] != _ZIP64_EOCD_SIGNATURE:
        raise _invalid("YARA Ruleset Pack ZIP64 end record is invalid.")
    record_size = struct.unpack_from("<Q", header, 4)[0]
    disk_number64, central_disk64 = struct.unpack_from("<II", header, 16)
    disk_entries64, total_entries64 = struct.unpack_from("<QQ", header, 24)
    if (
        record_size < 44
        or disk_number64 != 0
        or central_disk64 != 0
        or disk_entries64 != total_entries64
    ):
        raise _invalid("YARA Ruleset Pack must be a single-disk ZIP64.")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate YARA Ruleset Pack manifest key.")
        result[key] = value
    return result


def _reject_non_finite(value: str) -> Any:
    raise ValueError(f"Non-finite YARA Ruleset Pack JSON value: {value}")


def _invalid(message: str) -> YaraRulesetPackError:
    return YaraRulesetPackError("yara_ruleset_pack_invalid", message)


def _policy(message: str) -> YaraRulesetPolicyRejected:
    return YaraRulesetPolicyRejected(
        "yara_ruleset_policy_rejected",
        message,
    )


__all__ = [
    "YaraRuleSource",
    "YaraRulesetPack",
    "YaraRulesetPackError",
    "YaraRulesetPolicyRejected",
    "build_yara_ruleset_manifest",
    "load_yara_ruleset_pack",
    "preview_yara_ruleset",
]
