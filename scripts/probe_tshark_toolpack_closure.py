from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import mmap
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any


MAX_LOCK_BYTES = 512 * 1024
MAX_PE_NAME_BYTES = 260
MAX_IMPORT_DESCRIPTORS = 4096
MAX_FIELD_OUTPUT_BYTES = 64 * 1024 * 1024
REPARSE_ATTRIBUTE = 0x400


class ClosureProbeError(RuntimeError):
    pass


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Verify the locked TShark PE import closure and exact protocol fields."
        )
    )
    parser.add_argument("--pack-root", required=True)
    parser.add_argument("--lock", required=True)
    parser.add_argument("--skip-field-probe", action="store_true")
    parser.add_argument("--json-output")
    args = parser.parse_args()

    try:
        pack_root = canonical_directory(Path(args.pack_root))
        lock_path = canonical_file(Path(args.lock))
        lock = read_lock(lock_path)
        expected_files = verify_locked_files(pack_root, lock)
        pe_graph = parse_pe_graph(pack_root, expected_files)
        closure = verify_pe_closure(lock, pe_graph)
        fields = (
            {"field_count": 0, "field_probe_skipped": True}
            if args.skip_field_probe
            else verify_locked_fields(pack_root, lock)
        )
        result = {
            "status": "pass",
            "pack_root_name": pack_root.name,
            "lock_schema": lock.get("schema_version"),
            **closure,
            **fields,
        }
        if args.json_output:
            output = Path(args.json_output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print("tshark_closure_probe=True")
        print(f"pe_file_count={result['pe_file_count']}")
        print(f"reachable_pe_file_count={result['reachable_pe_file_count']}")
        print(f"system_dependency_count={result['system_dependency_count']}")
        print(f"field_count={result['field_count']}")
        return 0
    except (ClosureProbeError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"tshark_closure_probe=False", file=sys.stderr)
        print(f"reason={type(exc).__name__}", file=sys.stderr)
        return 1


def canonical_directory(path: Path) -> Path:
    requested = Path(os.path.abspath(path))
    resolved = requested.resolve(strict=True)
    if requested != resolved or not resolved.is_dir() or is_reparse(resolved):
        raise ClosureProbeError("Directory must be canonical and non-reparse.")
    return resolved


def canonical_file(path: Path) -> Path:
    requested = Path(os.path.abspath(path))
    resolved = requested.resolve(strict=True)
    if requested != resolved or not resolved.is_file() or is_reparse(resolved):
        raise ClosureProbeError("File must be canonical and non-reparse.")
    return resolved


def is_reparse(path: Path) -> bool:
    value = path.lstat()
    return path.is_symlink() or bool(
        getattr(value, "st_file_attributes", 0) & REPARSE_ATTRIBUTE
    )


def read_lock(path: Path) -> dict[str, Any]:
    if path.stat().st_size > MAX_LOCK_BYTES:
        raise ClosureProbeError("Lock exceeds the bounded size.")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ClosureProbeError("Lock must be an object.")
    if (
        value.get("schema_version") != "traceusb.tshark_toolpack_lock.v1"
        or value.get("component") != "wireshark-tshark"
        or value.get("engine_version") != "4.6.7"
        or value.get("platform") != "windows-x64"
    ):
        raise ClosureProbeError("Lock identity is invalid.")
    return value


def verify_locked_files(
    root: Path,
    lock: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    files = lock.get("files")
    if not isinstance(files, list) or not files:
        raise ClosureProbeError("Lock file list is invalid.")
    expected: dict[str, dict[str, Any]] = {}
    for item in files:
        if (
            not isinstance(item, dict)
            or set(item) != {"path", "size", "sha256"}
            or not isinstance(item["path"], str)
            or "/" in item["path"]
            or "\\" in item["path"]
            or item["path"] in {"", ".", ".."}
            or not isinstance(item["size"], int)
            or item["size"] < 0
            or not isinstance(item["sha256"], str)
            or len(item["sha256"]) != 64
        ):
            raise ClosureProbeError("Lock file entry is invalid.")
        folded = item["path"].casefold()
        if folded in expected:
            raise ClosureProbeError("Lock file paths collide case-insensitively.")
        expected[folded] = item
    actual_entries = list(root.iterdir())
    if len(actual_entries) != len(expected):
        raise ClosureProbeError("Pack file count does not match the lock.")
    total = 0
    for entry in actual_entries:
        canonical = canonical_file(entry)
        item = expected.get(entry.name.casefold())
        if item is None:
            raise ClosureProbeError("Pack contains an unexpected file.")
        if entry.name != item["path"] or canonical.stat().st_size != item["size"]:
            raise ClosureProbeError("Pack file identity does not match the lock.")
        digest = sha256_file(canonical)
        if digest != item["sha256"]:
            raise ClosureProbeError("Pack file hash does not match the lock.")
        total += int(item["size"])
    if total != lock.get("total_bytes"):
        raise ClosureProbeError("Pack aggregate size does not match the lock.")
    return expected


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_pe_graph(
    root: Path,
    expected_files: dict[str, dict[str, Any]],
) -> dict[str, dict[str, list[str]]]:
    graph: dict[str, dict[str, list[str]]] = {}
    for folded, item in expected_files.items():
        path = root / item["path"]
        if path.suffix.casefold() not in {".exe", ".dll"}:
            continue
        try:
            normal, delayed = parse_pe_imports(path)
        except ClosureProbeError:
            raise
        graph[folded] = {
            "normal": sorted(set(normal)),
            "delay": sorted(set(delayed)),
        }
    return graph


def parse_pe_imports(path: Path) -> tuple[list[str], list[str]]:
    with path.open("rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            if len(data) < 0x40 or data[:2] != b"MZ":
                raise ClosureProbeError("Locked executable is not a PE file.")
            pe_offset = read_u32(data, 0x3C)
            if pe_offset + 24 > len(data) or data[pe_offset : pe_offset + 4] != b"PE\0\0":
                raise ClosureProbeError("Locked executable PE signature is invalid.")
            coff = pe_offset + 4
            section_count = read_u16(data, coff + 2)
            optional_size = read_u16(data, coff + 16)
            optional = coff + 20
            if optional + optional_size > len(data):
                raise ClosureProbeError("PE optional header is truncated.")
            magic = read_u16(data, optional)
            if magic == 0x20B:
                data_directory = optional + 112
                directory_count = read_u32(data, optional + 108)
                image_base = read_u64(data, optional + 24)
            elif magic == 0x10B:
                data_directory = optional + 96
                directory_count = read_u32(data, optional + 92)
                image_base = read_u32(data, optional + 28)
            else:
                raise ClosureProbeError("PE optional header magic is unsupported.")
            section_offset = optional + optional_size
            sections: list[tuple[int, int, int, int]] = []
            for index in range(section_count):
                offset = section_offset + index * 40
                if offset + 40 > len(data):
                    raise ClosureProbeError("PE section table is truncated.")
                sections.append(
                    (
                        read_u32(data, offset + 12),
                        read_u32(data, offset + 8),
                        read_u32(data, offset + 20),
                        read_u32(data, offset + 16),
                    )
                )

            normal = parse_import_directory(
                data,
                directory_entry(data, data_directory, directory_count, 1),
                sections,
            )
            delayed = parse_delay_import_directory(
                data,
                directory_entry(data, data_directory, directory_count, 13),
                sections,
                image_base=image_base,
            )
            return normal, delayed


def directory_entry(
    data: mmap.mmap,
    directory_offset: int,
    directory_count: int,
    index: int,
) -> tuple[int, int]:
    if index >= directory_count:
        return (0, 0)
    offset = directory_offset + index * 8
    if offset + 8 > len(data):
        raise ClosureProbeError("PE data directory is truncated.")
    return read_u32(data, offset), read_u32(data, offset + 4)


def parse_import_directory(
    data: mmap.mmap,
    directory: tuple[int, int],
    sections: list[tuple[int, int, int, int]],
) -> list[str]:
    rva, _size = directory
    if not rva:
        return []
    offset = rva_to_offset(data, rva, sections)
    result: list[str] = []
    for _ in range(MAX_IMPORT_DESCRIPTORS):
        if offset + 20 > len(data):
            raise ClosureProbeError("PE import descriptor is truncated.")
        descriptor = data[offset : offset + 20]
        if descriptor == b"\0" * 20:
            return result
        name_rva = read_u32(data, offset + 12)
        result.append(read_dll_name(data, name_rva, sections))
        offset += 20
    raise ClosureProbeError("PE import descriptor count exceeds the bound.")


def parse_delay_import_directory(
    data: mmap.mmap,
    directory: tuple[int, int],
    sections: list[tuple[int, int, int, int]],
    *,
    image_base: int,
) -> list[str]:
    rva, _size = directory
    if not rva:
        return []
    offset = rva_to_offset(data, rva, sections)
    result: list[str] = []
    for _ in range(MAX_IMPORT_DESCRIPTORS):
        if offset + 32 > len(data):
            raise ClosureProbeError("PE delay import descriptor is truncated.")
        descriptor = data[offset : offset + 32]
        if descriptor == b"\0" * 32:
            return result
        attributes = read_u32(data, offset)
        name_value = read_u32(data, offset + 4)
        name_rva = (
            name_value
            if attributes & 1
            else name_value - image_base
        )
        if name_rva <= 0:
            raise ClosureProbeError("PE delay import name is invalid.")
        result.append(read_dll_name(data, name_rva, sections))
        offset += 32
    raise ClosureProbeError("PE delay import descriptor count exceeds the bound.")


def read_dll_name(
    data: mmap.mmap,
    rva: int,
    sections: list[tuple[int, int, int, int]],
) -> str:
    offset = rva_to_offset(data, rva, sections)
    end = data.find(b"\0", offset, min(len(data), offset + MAX_PE_NAME_BYTES + 1))
    if end < 0:
        raise ClosureProbeError("PE import DLL name exceeds the bound.")
    try:
        name = data[offset:end].decode("ascii").lower()
    except UnicodeDecodeError as exc:
        raise ClosureProbeError("PE import DLL name is not ASCII.") from exc
    if (
        not name
        or "/" in name
        or "\\" in name
        or ":" in name
        or not name.endswith(".dll")
    ):
        raise ClosureProbeError("PE import DLL name is unsafe.")
    return name


def rva_to_offset(
    data: mmap.mmap,
    rva: int,
    sections: list[tuple[int, int, int, int]],
) -> int:
    for virtual_address, virtual_size, raw_offset, raw_size in sections:
        span = max(virtual_size, raw_size)
        if virtual_address <= rva < virtual_address + span:
            delta = rva - virtual_address
            if delta >= raw_size:
                raise ClosureProbeError("PE RVA points outside raw section data.")
            result = raw_offset + delta
            if result >= len(data):
                raise ClosureProbeError("PE RVA points outside the file.")
            return result
    if 0 <= rva < len(data):
        return rva
    raise ClosureProbeError("PE RVA cannot be mapped.")


def read_u16(data: mmap.mmap, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        raise ClosureProbeError("PE integer read is out of bounds.")
    return struct.unpack_from("<H", data, offset)[0]


def read_u32(data: mmap.mmap, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ClosureProbeError("PE integer read is out of bounds.")
    return struct.unpack_from("<I", data, offset)[0]


def read_u64(data: mmap.mmap, offset: int) -> int:
    if offset < 0 or offset + 8 > len(data):
        raise ClosureProbeError("PE integer read is out of bounds.")
    return struct.unpack_from("<Q", data, offset)[0]


def verify_pe_closure(
    lock: dict[str, Any],
    graph: dict[str, dict[str, list[str]]],
) -> dict[str, Any]:
    closure = lock.get("closure")
    expected = closure.get("pe_imports") if isinstance(closure, dict) else None
    if not isinstance(expected, dict):
        raise ClosureProbeError("Lock PE import closure is missing.")
    root = expected.get("root")
    if not isinstance(root, str) or root.casefold() not in graph:
        raise ClosureProbeError("Lock PE import root is unavailable.")
    reachable: set[str] = set()
    queue: deque[str] = deque([root.casefold()])
    system_dependencies: set[str] = set()
    missing_local: set[str] = set()
    locked_names = {
        str(item["path"]).casefold()
        for item in lock.get("files", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    while queue:
        name = queue.popleft()
        if name in reachable:
            continue
        node = graph.get(name)
        if node is None:
            missing_local.add(name)
            continue
        reachable.add(name)
        for dependency in (*node["normal"], *node["delay"]):
            if dependency in graph:
                queue.append(dependency)
            elif dependency in locked_names:
                missing_local.add(dependency)
            else:
                system_dependencies.add(dependency)

    actual_pe_files = sorted(graph, key=str.casefold)
    expected_pe_files = expected.get("pe_files")
    expected_system = expected.get("system_dependencies")
    if actual_pe_files != expected_pe_files:
        raise ClosureProbeError("PE file set does not match the locked closure.")
    if sorted(reachable, key=str.casefold) != expected_pe_files:
        raise ClosureProbeError("Not every locked PE file is reachable from tshark.exe.")
    if sorted(system_dependencies, key=str.casefold) != expected_system:
        raise ClosureProbeError("System PE dependencies drifted from the lock.")
    if sorted(missing_local, key=str.casefold) != expected.get(
        "missing_local_dependencies"
    ):
        raise ClosureProbeError("Local PE dependency closure is incomplete.")
    if (
        expected.get("pe_file_count") != len(actual_pe_files)
        or expected.get("reachable_pe_file_count") != len(reachable)
    ):
        raise ClosureProbeError("PE closure counts do not match the lock.")
    return {
        "pe_file_count": len(actual_pe_files),
        "reachable_pe_file_count": len(reachable),
        "system_dependency_count": len(system_dependencies),
        "missing_local_dependency_count": len(missing_local),
    }


def verify_locked_fields(
    pack_root: Path,
    lock: dict[str, Any],
) -> dict[str, Any]:
    protocol = lock.get("protocol_analysis")
    fields = protocol.get("fields") if isinstance(protocol, dict) else None
    if (
        not isinstance(fields, list)
        or not fields
        or protocol.get("field_count") != len(fields)
    ):
        raise ClosureProbeError("Locked protocol fields are invalid.")
    canonical = json.dumps(
        fields,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if hashlib.sha256(canonical).hexdigest() != protocol.get("fields_sha256"):
        raise ClosureProbeError("Locked protocol field digest is invalid.")

    executable = pack_root / "tshark.exe"
    with tempfile.TemporaryDirectory(
        prefix=".traceusb-tshark-field-probe-",
        dir=pack_root.parent,
    ) as scratch_value:
        scratch = Path(scratch_value)
        for name in ("config", "plugins", "extcap", "temp"):
            (scratch / name).mkdir()
        environment = {
            key: os.environ[key]
            for key in (
                "SystemRoot",
                "WINDIR",
                "COMSPEC",
                "PATHEXT",
                "PROCESSOR_ARCHITECTURE",
            )
            if os.environ.get(key)
        }
        environment.update(
            {
                "PATH": str(pack_root),
                "WIRESHARK_CONFIG_DIR": str(scratch / "config"),
                "WIRESHARK_PLUGIN_DIR": str(scratch / "plugins"),
                "WIRESHARK_EXTCAP_DIR": str(scratch / "extcap"),
                "TEMP": str(scratch / "temp"),
                "TMP": str(scratch / "temp"),
            }
        )
        completed = subprocess.run(
            [str(executable), "-G", "fields"],
            cwd=scratch,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            check=False,
        )
    if (
        completed.returncode != 0
        or len(completed.stdout) > MAX_FIELD_OUTPUT_BYTES
    ):
        raise ClosureProbeError("TShark field probe did not complete safely.")
    try:
        output = completed.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ClosureProbeError("TShark field probe output is not UTF-8.") from exc
    counts: dict[str, int] = {}
    for line in output.splitlines():
        columns = line.split("\t")
        if len(columns) >= 3 and columns[0] == "F":
            counts[columns[2]] = counts.get(columns[2], 0) + 1
    invalid = [field for field in fields if counts.get(field) != 1]
    if invalid:
        raise ClosureProbeError("Locked TShark field population drifted.")
    return {
        "field_count": len(fields),
        "field_probe_skipped": False,
    }


if __name__ == "__main__":
    raise SystemExit(main())
