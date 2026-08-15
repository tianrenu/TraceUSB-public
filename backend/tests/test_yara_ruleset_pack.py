from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import zipfile

import pytest

from app.services.yara_ruleset_pack import (
    YaraRuleSource,
    YaraRulesetPackError,
    YaraRulesetPolicyRejected,
    build_yara_ruleset_manifest,
    load_yara_ruleset_pack,
    preview_yara_ruleset,
)


LICENSE = b"Apache License 2.0 synthetic fixture\n"
RULE = b'''import "pe"

rule TraceUSB_Synthetic_Marker : synthetic benign {
  meta:
    author = "TraceUSB"
    description = "Synthetic marker"
    license = "Apache-2.0"
  strings:
    $marker = /TRACEUSB_[0-9]+/ ascii
    $text = "include \\\"ignored.yar\\\""
  condition:
    $marker and filesize / 2 > 0 and pe.is_pe
}
'''


def _rule(path: str = "rules/synthetic.yar", content: bytes = RULE) -> YaraRuleSource:
    return YaraRuleSource(
        path=path,
        size=len(content),
        sha256=sha256(content).hexdigest(),
        content=content,
    )


def _manifest(
    rules: list[YaraRuleSource] | None = None,
) -> dict:
    return build_yara_ruleset_manifest(
        name="TraceUSB Synthetic Rules",
        version="1.0",
        source_kind="local_curated",
        source_uri="https://example.invalid/traceusb-rules",
        source_revision="synthetic-v1",
        license_expression="Apache-2.0",
        license_bytes=LICENSE,
        rules=rules or [_rule()],
    )


def _unchecked_manifest(
    rules: list[YaraRuleSource],
    *,
    imported_modules: list[str] | None = None,
) -> dict:
    manifest = _manifest(
        [_rule(content=b"rule Safe_Builder_Seed { condition: true }\n")]
    )
    manifest["rules"] = [
        {"path": item.path, "size": item.size, "sha256": item.sha256}
        for item in rules
    ]
    manifest["total_rule_bytes"] = sum(item.size for item in rules)
    manifest["compile_policy"]["imported_modules"] = imported_modules or []
    entries = [
        {
            "path": "licenses/RULESET_LICENSE.txt",
            "size": len(LICENSE),
            "sha256": sha256(LICENSE).hexdigest(),
        },
        *manifest["rules"],
    ]
    canonical = "".join(
        f"{item['path']}|{item['size']}|{item['sha256']}\n"
        for item in sorted(entries, key=lambda item: item["path"])
    )
    manifest["payload_files_manifest_sha256"] = sha256(
        canonical.encode("utf-8")
    ).hexdigest()
    return manifest


def _zip_bytes(
    *,
    manifest: dict | bytes | None = None,
    rules: list[YaraRuleSource] | None = None,
    license_bytes: bytes = LICENSE,
    extra_members: list[tuple[str, bytes]] | None = None,
    compression: int = zipfile.ZIP_STORED,
    unknown_extra_on: str | None = None,
) -> bytes:
    rule_list = rules or [_rule()]
    manifest_value = manifest if manifest is not None else _manifest(rule_list)
    manifest_bytes = (
        manifest_value
        if isinstance(manifest_value, bytes)
        else json.dumps(
            manifest_value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )
    entries = [
        ("manifest.json", manifest_bytes),
        ("licenses/RULESET_LICENSE.txt", license_bytes),
        *[(item.path, item.content) for item in rule_list],
        *(extra_members or []),
    ]
    stream = io.BytesIO()
    with zipfile.ZipFile(
        stream,
        "w",
        compression=compression,
        allowZip64=True,
    ) as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = compression
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            if unknown_extra_on == name:
                info.extra = struct.pack("<HH", 0xCAFE, 0)
            archive.writestr(info, content)
    return stream.getvalue()


def _patch_flags(value: bytes, flag: int) -> bytes:
    data = bytearray(value)
    cursor = 0
    while True:
        cursor = data.find(b"PK\x03\x04", cursor)
        if cursor < 0:
            break
        current = struct.unpack_from("<H", data, cursor + 6)[0]
        struct.pack_into("<H", data, cursor + 6, current | flag)
        cursor += 4
    cursor = 0
    while True:
        cursor = data.find(b"PK\x01\x02", cursor)
        if cursor < 0:
            break
        current = struct.unpack_from("<H", data, cursor + 8)[0]
        struct.pack_into("<H", data, cursor + 8, current | flag)
        cursor += 4
    return bytes(data)


def test_yara_ruleset_pack_validates_and_projects_safe_metadata(
    tmp_path: Path,
) -> None:
    value = _zip_bytes(compression=zipfile.ZIP_DEFLATED)

    pack = load_yara_ruleset_pack(io.BytesIO(value))
    path = tmp_path / "synthetic.yarpack.zip"
    path.write_bytes(value)
    preview = preview_yara_ruleset(path)

    assert pack.name == "TraceUSB Synthetic Rules"
    assert pack.namespace == "traceusb_rules"
    assert pack.imported_modules == ("pe",)
    assert pack.rules[0].content == RULE
    assert preview["format"] == "yara_ruleset_pack"
    assert preview["binary"] is True
    assert preview["rule_file_count"] == 1
    assert preview["license"]["expression"] == "Apache-2.0"
    assert preview["operator_declaration_only"] is True
    assert preview["license_legality_not_verified"] is True
    assert preview["rule_source_not_returned"] is True
    assert RULE.decode("utf-8") not in json.dumps(preview)


@pytest.mark.parametrize(
    "name",
    [
        "../escape.yar",
        "/absolute.yar",
        "C:/drive.yar",
        "rules/CON.yar",
        "rules/trailing .yar",
        "rules/back\\slash.yar",
    ],
)
def test_yara_ruleset_pack_rejects_unsafe_member_paths(name: str) -> None:
    value = _zip_bytes(extra_members=[(name, b"rule X { condition: true }")])
    with pytest.raises(YaraRulesetPackError) as captured:
        load_yara_ruleset_pack(io.BytesIO(value))
    assert captured.value.code == "yara_ruleset_pack_invalid"


def test_yara_ruleset_pack_rejects_casefold_collisions() -> None:
    rules = [
        _rule("rules/Alpha.yar", b"rule Alpha { condition: true }"),
        _rule("rules/alpha.yar", b"rule Beta { condition: true }"),
    ]
    value = _zip_bytes(rules=rules)
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(io.BytesIO(value))


@pytest.mark.parametrize("flag", [0x1, 0x8])
def test_yara_ruleset_pack_rejects_encryption_and_data_descriptor_flags(
    flag: int,
) -> None:
    value = _patch_flags(_zip_bytes(), flag)
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(io.BytesIO(value))


def test_yara_ruleset_pack_rejects_unknown_zip_extra_field() -> None:
    value = _zip_bytes(unknown_extra_on="rules/synthetic.yar")
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(io.BytesIO(value))


@pytest.mark.parametrize(
    "mutation",
    [
        "unknown_root",
        "namespace",
        "provenance",
        "license",
        "redistribution",
        "module",
        "rule_hash",
        "payload_hash",
        "unsorted_rules",
    ],
)
def test_yara_ruleset_manifest_drift_fails_closed(mutation: str) -> None:
    rules = [
        _rule("rules/a.yar", RULE),
        _rule("rules/b.yar", b"rule B { condition: true }"),
    ]
    manifest = _manifest(rules)
    if mutation == "unknown_root":
        manifest["unexpected"] = True
    elif mutation == "namespace":
        manifest["ruleset"]["namespace"] = "operator_namespace"
    elif mutation == "provenance":
        manifest["source"]["provenance_status"] = "verified"
    elif mutation == "license":
        manifest["license"]["expression"] = "unknown"
    elif mutation == "redistribution":
        manifest["license"]["redistribution_in_traceusb"] = True
    elif mutation == "module":
        manifest["compile_policy"]["imported_modules"] = ["console"]
    elif mutation == "rule_hash":
        manifest["rules"][0]["sha256"] = "0" * 64
    elif mutation == "payload_hash":
        manifest["payload_files_manifest_sha256"] = "0" * 64
    else:
        manifest["rules"].reverse()
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(
            io.BytesIO(_zip_bytes(manifest=manifest, rules=rules))
        )


def test_yara_ruleset_manifest_rejects_duplicate_json_keys() -> None:
    base = json.dumps(_manifest(), separators=(",", ":"))
    duplicate = base[:-1] + ',"schema_version":"duplicate"}'
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(
            io.BytesIO(_zip_bytes(manifest=duplicate.encode("utf-8")))
        )


@pytest.mark.parametrize(
    ("member", "content"),
    [
        ("manifest", b"\xff"),
        ("manifest", b"\xef\xbb\xbf{}"),
        ("manifest", b'{"schema_version":"x"}\x00'),
        ("license", b"\xff"),
        ("license", b"license\x00text"),
        ("license", b" \r\n\t"),
    ],
)
def test_yara_ruleset_manifest_and_license_text_errors_are_pack_invalid(
    member: str,
    content: bytes,
) -> None:
    kwargs = (
        {"manifest": content}
        if member == "manifest"
        else {"license_bytes": content}
    )

    with pytest.raises(YaraRulesetPackError) as captured:
        load_yara_ruleset_pack(io.BytesIO(_zip_bytes(**kwargs)))

    assert not isinstance(captured.value, YaraRulesetPolicyRejected)
    assert captured.value.code == "yara_ruleset_pack_invalid"


@pytest.mark.parametrize(
    "content",
    [
        b'include "outside.yar"\nrule X { condition: true }\n',
        b"rule X { condition: true }\ninclude /* gap */ \"x.yar\"\n",
        b"rule X { strings: $a = /unterminated condition: $a }\n",
        b"\xef\xbb\xbfrule X { condition: true }\n",
        b"rule X { condition: true }\x00",
        b'import "console"\nrule X { condition: true }\n',
    ],
)
def test_yara_ruleset_lexical_policy_rejects_unsafe_sources(
    content: bytes,
) -> None:
    rules = [_rule(content=content)]
    manifest = _unchecked_manifest(rules)
    with pytest.raises(YaraRulesetPolicyRejected) as captured:
        load_yara_ruleset_pack(
            io.BytesIO(_zip_bytes(manifest=manifest, rules=rules))
        )
    assert captured.value.code == "yara_ruleset_policy_rejected"


def test_yara_ruleset_policy_rejects_protected_runtime_value() -> None:
    secret = "TRACEUSB_SYNTHETIC_PROTECTED_VALUE"
    content = (
        f'rule X {{ strings: $a = "{secret}" condition: $a }}\n'
    ).encode()
    rules = [_rule(content=content)]
    value = _zip_bytes(manifest=_manifest(rules), rules=rules)

    with pytest.raises(YaraRulesetPolicyRejected):
        load_yara_ruleset_pack(
            io.BytesIO(value),
            protected_values=(secret,),
        )


def test_yara_ruleset_pack_rejects_crc_corruption() -> None:
    value = bytearray(_zip_bytes())
    marker = value.find(b"Apache License 2.0 synthetic fixture")
    assert marker > 0
    value[marker] ^= 0x01
    with pytest.raises(YaraRulesetPackError):
        load_yara_ruleset_pack(io.BytesIO(value))
