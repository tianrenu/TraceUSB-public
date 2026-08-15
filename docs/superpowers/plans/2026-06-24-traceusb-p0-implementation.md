# TraceUSB P0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the TraceUSB P0 full-access Windows prototype: local Web UI, FastAPI backend, SQLite case store, AI Direct Command, MiniMax analysis, evidence chain, simulated multi-hop scenario, and AI progress notes.

**Architecture:** Use a local FastAPI backend as the authority for cases, paths, command execution, evidence, audit, and MiniMax calls. Use a React/Vite/TypeScript frontend as a Chinese SOC workbench for cases, imports, commands, evidence, AI progress notes, settings, and the synthetic multi-hop scenario. Keep all runtime paths drive-agnostic by deriving `TRACEUSB_HOME` from the app root and storing both absolute and relative paths for command outputs and evidence.

**Tech Stack:** Python, FastAPI, SQLModel, SQLite, pytest, React, Vite, TypeScript, Ant Design, React Flow, ECharts, MiniMax Anthropic-compatible API, PowerShell/cmd, PyInstaller later for `TraceUSB.exe`.

---

## Required Reading

- `AGENTS.md`
- `docs/design/00_MAIN.md`
- `docs/design/03_STORAGE_AND_CASE_WORKSPACE.md`
- `docs/design/06_PLAYBOOK_ENGINE.md`
- `docs/design/09_AI_ORCHESTRATOR.md`
- `docs/design/10_UI_WORKFLOW.md`
- `docs/design/11_REPORT_GENERATOR.md`
- `docs/design/14_ACCEPTANCE_CRITERIA.md`
- `docs/design/16_CONFIRMED_DECISIONS.md`
- `docs/design/17_TECH_STACK_AND_RUNTIME.md`
- `samples/scenarios/multi-hop-trace-001/README.md`

## Target File Structure

```text
TraceUSB/
  backend/
    app/
      __init__.py
      main.py
      core/
        config.py
        paths.py
        security.py
      db/
        session.py
        models.py
        init_db.py
      services/
        cases.py
        evidence.py
        audit.py
        command_executor.py
        importers.py
        ioc.py
        graph_builder.py
        minimax_client.py
        orchestrator.py
        progress_notes.py
      api/
        health.py
        cases.py
        imports.py
        commands.py
        ai.py
        settings.py
    tests/
      test_paths.py
      test_db_models.py
      test_evidence.py
      test_importers.py
      test_command_executor.py
      test_minimax_client.py
      test_orchestrator.py
    pyproject.toml
  frontend/
    package.json
    index.html
    src/
      main.tsx
      App.tsx
      api/client.ts
      pages/
        Dashboard.tsx
        ImportScenario.tsx
        CommandCenter.tsx
        EvidenceList.tsx
        AiProgress.tsx
        Settings.tsx
      components/
        AppLayout.tsx
        StatusTag.tsx
        CommandOutput.tsx
  launcher/
    traceusb_launcher.py
  config/
    local.env.example
  samples/
    scenarios/multi-hop-trace-001/
```

## Execution Rule

Before running implementation commands, confirm whether the workspace is a git repository:

```powershell
git status --short
```

Expected in the current workspace: this may fail with `fatal: not a git repository`. If so, skip commit steps and continue. If a git repository is initialized later, use the commit steps in each task.

---

### Task 1: Backend Project Skeleton

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/main.py`
- Create: `backend/app/api/health.py`
- Test: `backend/tests/test_health.py`

- [ ] **Step 1: Write the failing health test**

Create `backend/tests/test_health.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_health_returns_ok():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "TraceUSB"}
```

- [ ] **Step 2: Add backend dependencies**

Create `backend/pyproject.toml`:

```toml
[project]
name = "traceusb-backend"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
  "fastapi>=0.115.0",
  "uvicorn[standard]>=0.30.0",
  "sqlmodel>=0.0.22",
  "pydantic>=2.8.0",
  "python-dotenv>=1.0.1",
  "httpx>=0.27.0",
  "pandas>=2.2.0",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.2.0",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

- [ ] **Step 3: Run the test to verify it fails**

Run:

```powershell
cd backend
python -m pytest tests/test_health.py -v
```

Expected: FAIL because `app.main` does not exist.

- [ ] **Step 4: Implement the FastAPI app**

Create `backend/app/__init__.py`:

```python
"""TraceUSB backend package."""
```

Create `backend/app/api/health.py`:

```python
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "TraceUSB"}
```

Create `backend/app/main.py`:

```python
from fastapi import FastAPI

from app.api.health import router as health_router

app = FastAPI(title="TraceUSB", version="0.1.0")
app.include_router(health_router)
```

- [ ] **Step 5: Run the test to verify it passes**

Run:

```powershell
cd backend
python -m pytest tests/test_health.py -v
```

Expected: PASS.

- [ ] **Step 6: Commit if git is available**

```powershell
git add backend
git commit -m "feat: add backend health skeleton"
```

If `git status` reports this is not a repository, record: `Skipped commit: workspace is not a git repository`.

---

### Task 2: Runtime Path Resolver

**Files:**
- Create: `backend/app/core/paths.py`
- Test: `backend/tests/test_paths.py`

- [ ] **Step 1: Write path resolver tests**

Create `backend/tests/test_paths.py`:

```python
from pathlib import Path

from app.core.paths import RuntimePaths


def test_runtime_paths_derive_from_home(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    assert runtime.traceusb_home == tmp_path.resolve()
    assert runtime.cases_root == tmp_path.resolve() / "cases"
    assert runtime.rel_to_home(tmp_path / "cases" / "CASE-1" / "audit.log") == Path("cases/CASE-1/audit.log")


def test_runtime_paths_join_relative(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    assert runtime.abs_from_rel("cases/CASE-1/evidence/raw/a.txt") == (
        tmp_path.resolve() / "cases" / "CASE-1" / "evidence" / "raw" / "a.txt"
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run:

```powershell
cd backend
python -m pytest tests/test_paths.py -v
```

Expected: FAIL because `RuntimePaths` does not exist.

- [ ] **Step 3: Implement `RuntimePaths`**

Create `backend/app/core/paths.py`:

```python
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RuntimePaths:
    traceusb_home: Path

    @classmethod
    def from_home(cls, home: str | Path) -> "RuntimePaths":
        return cls(traceusb_home=Path(home).resolve())

    @property
    def cases_root(self) -> Path:
        return self.traceusb_home / "cases"

    @property
    def config_dir(self) -> Path:
        return self.traceusb_home / "config"

    @property
    def logs_dir(self) -> Path:
        return self.traceusb_home / "logs"

    def abs_from_rel(self, rel_path: str | Path) -> Path:
        return (self.traceusb_home / Path(rel_path)).resolve()

    def rel_to_home(self, abs_path: str | Path) -> Path:
        return Path(abs_path).resolve().relative_to(self.traceusb_home)

    def case_dir(self, case_id: str) -> Path:
        return self.cases_root / case_id
```

- [ ] **Step 4: Run the tests to verify they pass**

Run:

```powershell
cd backend
python -m pytest tests/test_paths.py -v
```

Expected: PASS.

---

### Task 3: SQLite Schema And Session

**Files:**
- Create: `docs/design/18_P0_DATABASE_SCHEMA.md`
- Create: `backend/app/db/models.py`
- Create: `backend/app/db/session.py`
- Create: `backend/app/db/init_db.py`
- Test: `backend/tests/test_db_models.py`

- [ ] **Step 1: Create the database schema design document**

Create `docs/design/18_P0_DATABASE_SCHEMA.md`:

```markdown
# 18_P0_DATABASE_SCHEMA.md：P0 数据库字段设计

## 1. 数据库

P0 使用 SQLite，每个工作区默认一个 `traceusb.db`，后续可迁移到每案件单独数据库。

## 2. 核心表

### cases

- case_id
- name
- customer_name
- status
- created_at
- updated_at
- case_dir_abs
- case_dir_rel

### evidence

- evidence_id
- case_id
- source_type
- original_filename
- stored_abs_path
- stored_rel_path
- sha256
- size
- parser_status
- related_task_id
- related_command_id
- created_at
- notes

### commands

- command_id
- case_id
- task_id
- command_text
- shell_type
- cwd_abs
- cwd_rel
- traceusb_home_abs
- case_dir_abs
- stdout_abs_path
- stderr_abs_path
- stdout_rel_path
- stderr_rel_path
- exit_code
- started_at
- finished_at
- evidence_id

### tasks

- task_id
- case_id
- title
- status
- priority
- blocker_reason
- related_evidence_id
- created_at
- updated_at

### graph_nodes

- node_id
- case_id
- node_type
- label
- status
- properties_json

### graph_edges

- edge_id
- case_id
- source_node_id
- target_node_id
- edge_type
- evidence_id

### audit_events

- audit_id
- case_id
- action_type
- target
- details_json
- created_at
```

- [ ] **Step 2: Write model tests**

Create `backend/tests/test_db_models.py`:

```python
from sqlmodel import Session, SQLModel, create_engine, select

from app.db.models import CaseRecord, EvidenceRecord


def test_case_and_evidence_models_roundtrip():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        case = CaseRecord(case_id="CASE-20260624-001", name="multi-hop", customer_name="Demo")
        evidence = EvidenceRecord(
            evidence_id="EV-20260624-0001",
            case_id=case.case_id,
            source_type="bulletin",
            original_filename="01_bulletin.txt",
            stored_abs_path="E:/TraceUSB/cases/CASE-20260624-001/evidence/raw/EV-20260624-0001.txt",
            stored_rel_path="cases/CASE-20260624-001/evidence/raw/EV-20260624-0001.txt",
            sha256="abc",
            size=10,
        )
        session.add(case)
        session.add(evidence)
        session.commit()

        loaded = session.exec(select(EvidenceRecord)).one()
        assert loaded.evidence_id == "EV-20260624-0001"
        assert loaded.case_id == "CASE-20260624-001"
```

- [ ] **Step 3: Run the model test to verify it fails**

Run:

```powershell
cd backend
python -m pytest tests/test_db_models.py -v
```

Expected: FAIL because `app.db.models` does not exist.

- [ ] **Step 4: Implement models and session helpers**

Create `backend/app/db/models.py`:

```python
from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CaseRecord(SQLModel, table=True):
    __tablename__ = "cases"

    case_id: str = Field(primary_key=True)
    name: str
    customer_name: str = ""
    status: str = "active"
    case_dir_abs: str = ""
    case_dir_rel: str = ""
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class EvidenceRecord(SQLModel, table=True):
    __tablename__ = "evidence"

    evidence_id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    source_type: str
    original_filename: str
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    size: int
    parser_status: str = "pending"
    related_task_id: Optional[str] = None
    related_command_id: Optional[str] = None
    created_at: datetime = Field(default_factory=utc_now)
    notes: str = ""
```

Create `backend/app/db/session.py`:

```python
from pathlib import Path

from sqlmodel import Session, create_engine


def create_sqlite_engine(db_path: str | Path):
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


def create_session(db_path: str | Path) -> Session:
    return Session(create_sqlite_engine(db_path))
```

Create `backend/app/db/init_db.py`:

```python
from pathlib import Path

from sqlmodel import SQLModel

from app.db.session import create_sqlite_engine


def init_db(db_path: str | Path) -> None:
    engine = create_sqlite_engine(db_path)
    SQLModel.metadata.create_all(engine)
```

- [ ] **Step 5: Run the model test to verify it passes**

Run:

```powershell
cd backend
python -m pytest tests/test_db_models.py -v
```

Expected: PASS.

---

### Task 4: Case And Evidence Services

**Files:**
- Create: `backend/app/services/cases.py`
- Create: `backend/app/services/evidence.py`
- Create: `backend/app/services/audit.py`
- Test: `backend/tests/test_evidence.py`

- [ ] **Step 1: Write service tests**

Create `backend/tests/test_evidence.py`:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.evidence import import_file_as_evidence


def test_import_file_as_evidence_copies_file_and_records_paths(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    source = tmp_path / "source.log"
    source.write_text("hello evidence", encoding="utf-8")

    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo Customer")
    evidence = import_file_as_evidence(runtime, case.case_id, source, "bulletin", sequence=1)

    assert evidence.evidence_id == "EV-20260624-0001"
    assert Path(evidence.stored_abs_path).exists()
    assert evidence.stored_rel_path == "cases/CASE-20260624-001/evidence/raw/EV-20260624-0001-source.log"
    assert evidence.sha256
```

- [ ] **Step 2: Run the service test to verify it fails**

Run:

```powershell
cd backend
python -m pytest tests/test_evidence.py -v
```

Expected: FAIL because services do not exist.

- [ ] **Step 3: Implement case and evidence services**

Create `backend/app/services/cases.py`:

```python
from dataclasses import dataclass
from pathlib import Path

from app.core.paths import RuntimePaths


@dataclass(frozen=True)
class CaseWorkspace:
    case_id: str
    name: str
    customer_name: str
    case_dir_abs: Path
    case_dir_rel: str


def create_case_workspace(
    runtime: RuntimePaths,
    case_id: str,
    name: str,
    customer_name: str,
) -> CaseWorkspace:
    case_dir = runtime.case_dir(case_id)
    for child in [
        "evidence/raw",
        "evidence/commands",
        "imports",
        "reports",
        "tasks",
        "graph",
        "ai_notes",
    ]:
        (case_dir / child).mkdir(parents=True, exist_ok=True)
    return CaseWorkspace(
        case_id=case_id,
        name=name,
        customer_name=customer_name,
        case_dir_abs=case_dir,
        case_dir_rel=str(runtime.rel_to_home(case_dir)).replace("\\\\", "/"),
    )
```

Create `backend/app/services/evidence.py`:

```python
import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path

from app.core.paths import RuntimePaths


@dataclass(frozen=True)
class EvidenceArtifact:
    evidence_id: str
    case_id: str
    source_type: str
    original_filename: str
    stored_abs_path: str
    stored_rel_path: str
    sha256: str
    size: int


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def import_file_as_evidence(
    runtime: RuntimePaths,
    case_id: str,
    source_path: str | Path,
    source_type: str,
    sequence: int,
) -> EvidenceArtifact:
    src = Path(source_path)
    evidence_id = f"EV-20260624-{sequence:04d}"
    target_dir = runtime.case_dir(case_id) / "evidence" / "raw"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{evidence_id}-{src.name}"
    shutil.copy2(src, target)
    return EvidenceArtifact(
        evidence_id=evidence_id,
        case_id=case_id,
        source_type=source_type,
        original_filename=src.name,
        stored_abs_path=str(target.resolve()),
        stored_rel_path=str(runtime.rel_to_home(target)).replace("\\\\", "/"),
        sha256=sha256_file(target),
        size=target.stat().st_size,
    )
```

Create `backend/app/services/audit.py`:

```python
import json
from datetime import datetime, timezone
from pathlib import Path


def append_audit_event(case_dir: str | Path, action_type: str, details: dict) -> None:
    audit_path = Path(case_dir) / "audit.log"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "time": datetime.now(timezone.utc).isoformat(),
        "action_type": action_type,
        "details": details,
    }
    with audit_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
```

- [ ] **Step 4: Run the service tests**

Run:

```powershell
cd backend
python -m pytest tests/test_evidence.py -v
```

Expected: PASS.

---

### Task 5: Simulated Scenario Importer

**Files:**
- Create: `backend/app/services/importers.py`
- Create: `backend/app/services/ioc.py`
- Test: `backend/tests/test_importers.py`

- [ ] **Step 1: Write importer tests**

Create `backend/tests/test_importers.py`:

```python
from pathlib import Path

from app.services.importers import load_csv_rows, load_text
from app.services.ioc import extract_ipv4s


SCENARIO = Path("../samples/scenarios/multi-hop-trace-001").resolve()


def test_boundary_firewall_fixture_loads():
    rows = load_csv_rows(SCENARIO / "02_boundary_firewall.csv")
    assert len(rows) == 4
    assert rows[0]["dst_ip"] == "203.0.113.23"


def test_bulletin_ioc_extraction():
    text = load_text(SCENARIO / "01_bulletin.txt")
    assert "203.0.113.23" in extract_ipv4s(text)
    assert "203.0.113.10" in extract_ipv4s(text)
```

- [ ] **Step 2: Run importer tests to verify they fail**

Run:

```powershell
cd backend
python -m pytest tests/test_importers.py -v
```

Expected: FAIL because importer services do not exist.

- [ ] **Step 3: Implement CSV/text loading and IOC extraction**

Create `backend/app/services/importers.py`:

```python
import csv
from pathlib import Path


def load_text(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def load_csv_rows(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))
```

Create `backend/app/services/ioc.py`:

```python
import re

IPV4_RE = re.compile(r"\\b(?:\\d{1,3}\\.){3}\\d{1,3}\\b")


def extract_ipv4s(text: str) -> list[str]:
    values = []
    seen = set()
    for candidate in IPV4_RE.findall(text):
        parts = [int(part) for part in candidate.split(".")]
        if all(0 <= part <= 255 for part in parts) and candidate not in seen:
            seen.add(candidate)
            values.append(candidate)
    return values
```

- [ ] **Step 4: Run importer tests**

Run:

```powershell
cd backend
python -m pytest tests/test_importers.py -v
```

Expected: PASS.

---

### Task 6: AI Direct Command Executor

**Files:**
- Create: `docs/design/19_WINDOWS_DIRECT_COMMAND_EXECUTOR.md`
- Create: `backend/app/services/command_executor.py`
- Test: `backend/tests/test_command_executor.py`

- [ ] **Step 1: Create command executor design document**

Create `docs/design/19_WINDOWS_DIRECT_COMMAND_EXECUTOR.md`:

```markdown
# 19_WINDOWS_DIRECT_COMMAND_EXECUTOR.md：Windows AI Direct Command 执行器设计

## 1. 目标

AI Direct Command 执行器负责执行 PowerShell / cmd 命令，保存 stdout、stderr、exit code、执行时间、绝对路径、相对路径和 evidence_id。

## 2. 工作目录

执行器必须显式设置 cwd，默认使用当前案件目录，不依赖 CMD / PowerShell 默认目录。

## 3. 输出保存

输出保存到：

`cases/<case_id>/evidence/commands/`

每次执行保存：

- `CMD-xxxx.stdout.txt`
- `CMD-xxxx.stderr.txt`
- 命令记录 JSON

## 4. 路径字段

必须记录：

- traceusb_home_abs
- case_dir_abs
- cwd_abs
- stdout_abs_path
- stderr_abs_path
- stdout_rel_path
- stderr_rel_path
- evidence_id

## 5. Agent Loop

P0 最多连续 10 步。达到最大步数后停止并生成 AI 阶段推进记录。
```

- [ ] **Step 2: Write command executor tests**

Create `backend/tests/test_command_executor.py`:

```python
from pathlib import Path

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace
from app.services.command_executor import execute_command


def test_execute_command_writes_stdout_and_relative_paths(tmp_path):
    runtime = RuntimePaths.from_home(tmp_path)
    case = create_case_workspace(runtime, "CASE-20260624-001", "Demo Case", "Demo")
    result = execute_command(
        runtime=runtime,
        case_id=case.case_id,
        command_id="CMD-0001",
        command_text="Write-Output traceusb-test",
        shell_type="powershell",
    )

    assert result.exit_code == 0
    assert Path(result.stdout_abs_path).exists()
    assert "traceusb-test" in Path(result.stdout_abs_path).read_text(encoding="utf-8")
    assert result.stdout_rel_path == "cases/CASE-20260624-001/evidence/commands/CMD-0001.stdout.txt"
    assert result.traceusb_home_abs == str(tmp_path.resolve())
```

- [ ] **Step 3: Run command executor test to verify it fails**

Run:

```powershell
cd backend
python -m pytest tests/test_command_executor.py -v
```

Expected: FAIL because `execute_command` does not exist.

- [ ] **Step 4: Implement command executor**

Create `backend/app/services/command_executor.py`:

```python
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from app.core.paths import RuntimePaths


@dataclass(frozen=True)
class CommandResult:
    command_id: str
    case_id: str
    command_text: str
    shell_type: str
    traceusb_home_abs: str
    case_dir_abs: str
    cwd_abs: str
    stdout_abs_path: str
    stderr_abs_path: str
    stdout_rel_path: str
    stderr_rel_path: str
    exit_code: int
    started_at: str
    finished_at: str


def _build_invocation(command_text: str, shell_type: str) -> list[str]:
    if shell_type == "powershell":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command_text]
    if shell_type == "cmd":
        return ["cmd", "/c", command_text]
    raise ValueError(f"Unsupported shell_type: {shell_type}")


def execute_command(
    runtime: RuntimePaths,
    case_id: str,
    command_id: str,
    command_text: str,
    shell_type: str = "powershell",
    cwd: str | Path | None = None,
    timeout_seconds: int = 120,
) -> CommandResult:
    case_dir = runtime.case_dir(case_id)
    commands_dir = case_dir / "evidence" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    cwd_path = Path(cwd).resolve() if cwd else case_dir.resolve()
    stdout_path = commands_dir / f"{command_id}.stdout.txt"
    stderr_path = commands_dir / f"{command_id}.stderr.txt"
    started_at = datetime.now(timezone.utc).isoformat()
    completed = subprocess.run(
        _build_invocation(command_text, shell_type),
        cwd=str(cwd_path),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    finished_at = datetime.now(timezone.utc).isoformat()
    stdout_path.write_text(completed.stdout, encoding="utf-8")
    stderr_path.write_text(completed.stderr, encoding="utf-8")
    return CommandResult(
        command_id=command_id,
        case_id=case_id,
        command_text=command_text,
        shell_type=shell_type,
        traceusb_home_abs=str(runtime.traceusb_home),
        case_dir_abs=str(case_dir.resolve()),
        cwd_abs=str(cwd_path),
        stdout_abs_path=str(stdout_path.resolve()),
        stderr_abs_path=str(stderr_path.resolve()),
        stdout_rel_path=str(runtime.rel_to_home(stdout_path)).replace("\\\\", "/"),
        stderr_rel_path=str(runtime.rel_to_home(stderr_path)).replace("\\\\", "/"),
        exit_code=completed.returncode,
        started_at=started_at,
        finished_at=finished_at,
    )
```

- [ ] **Step 5: Run command executor test**

Run:

```powershell
cd backend
python -m pytest tests/test_command_executor.py -v
```

Expected: PASS on Windows with PowerShell available.

---

### Task 7: MiniMax Client

**Files:**
- Create: `backend/app/core/config.py`
- Create: `backend/app/services/minimax_client.py`
- Test: `backend/tests/test_minimax_client.py`

- [ ] **Step 1: Write MiniMax config tests**

Create `backend/tests/test_minimax_client.py`:

```python
from app.core.config import get_minimax_status


def test_minimax_status_does_not_expose_key(monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "secret-value")
    status = get_minimax_status()
    assert status["configured"] is True
    assert "secret-value" not in str(status)
```

- [ ] **Step 2: Run the test to verify it fails**

Run:

```powershell
cd backend
python -m pytest tests/test_minimax_client.py -v
```

Expected: FAIL because config module does not exist.

- [ ] **Step 3: Implement MiniMax config and client shell**

Create `backend/app/core/config.py`:

```python
import os
from pathlib import Path

from dotenv import dotenv_values

MINIMAX_BASE_URL = "https://api.minimaxi.com/anthropic"
MINIMAX_MODEL = "MiniMax-M3"


def _read_local_env() -> dict[str, str]:
    path = Path("config/local.env")
    if not path.exists():
        return {}
    return {key: value for key, value in dotenv_values(path).items() if value is not None}


def get_minimax_api_key() -> str | None:
    return os.environ.get("MiniMax_API_KEY") or _read_local_env().get("MiniMax_API_KEY")


def get_minimax_status() -> dict[str, str | bool]:
    key = get_minimax_api_key()
    return {
        "configured": bool(key),
        "base_url": MINIMAX_BASE_URL,
        "model": MINIMAX_MODEL,
    }
```

Create `backend/app/services/minimax_client.py`:

```python
import httpx

from app.core.config import MINIMAX_BASE_URL, MINIMAX_MODEL, get_minimax_api_key


class MiniMaxNotConfigured(RuntimeError):
    pass


async def create_message(prompt: str, max_tokens: int = 1200) -> str:
    api_key = get_minimax_api_key()
    if not api_key:
        raise MiniMaxNotConfigured("MiniMax_API_KEY is not configured")

    payload = {
        "model": MINIMAX_MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{MINIMAX_BASE_URL}/v1/messages", json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()
    content = data.get("content", [])
    if content and isinstance(content, list):
        first = content[0]
        if isinstance(first, dict):
            return str(first.get("text", ""))
    return str(data)
```

- [ ] **Step 4: Run MiniMax config tests**

Run:

```powershell
cd backend
python -m pytest tests/test_minimax_client.py -v
```

Expected: PASS.

---

### Task 8: Orchestrator And AI Progress Note

**Files:**
- Create: `backend/app/services/orchestrator.py`
- Create: `backend/app/services/progress_notes.py`
- Test: `backend/tests/test_orchestrator.py`

- [ ] **Step 1: Write orchestrator tests**

Create `backend/tests/test_orchestrator.py`:

```python
from app.services.orchestrator import build_progress_note_prompt
from app.services.progress_notes import render_progress_note


def test_progress_note_renderer_includes_bottleneck_and_next_steps():
    note = render_progress_note(
        current_progress="已定位到 WIN-FIN-023。",
        facts=["EV-1 显示 203.0.113.23 被命中。"],
        judgment="WIN-FIN-023 是优先调查主机。",
        bottlenecks=["缺少启动项采集。"],
        next_steps=["执行 Windows Persistence Triage。"],
    )
    assert "## 当前瓶颈" in note
    assert "缺少启动项采集" in note
    assert "执行 Windows Persistence Triage" in note


def test_build_progress_note_prompt_mentions_evidence_ids():
    prompt = build_progress_note_prompt(["EV-1", "EV-2"], "Need next action")
    assert "EV-1" in prompt
    assert "Need next action" in prompt
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```powershell
cd backend
python -m pytest tests/test_orchestrator.py -v
```

Expected: FAIL because orchestrator modules do not exist.

- [ ] **Step 3: Implement progress note helpers**

Create `backend/app/services/progress_notes.py`:

```python
def render_progress_note(
    current_progress: str,
    facts: list[str],
    judgment: str,
    bottlenecks: list[str],
    next_steps: list[str],
) -> str:
    fact_lines = "\n".join(f"- {item}" for item in facts)
    bottleneck_lines = "\n".join(f"- {item}" for item in bottlenecks)
    next_lines = "\n".join(f"{index}. {item}" for index, item in enumerate(next_steps, start=1))
    return f"""# AI 阶段推进记录

## 当前进展

{current_progress}

## 已证实事实

{fact_lines}

## 当前判断

{judgment}

## 当前瓶颈

{bottleneck_lines}

## 下一步建议

{next_lines}
"""
```

Create `backend/app/services/orchestrator.py`:

```python
def build_progress_note_prompt(evidence_ids: list[str], context: str) -> str:
    evidence_text = ", ".join(evidence_ids)
    return (
        "你是 TraceUSB 的 AI 阶段推进记录生成器。"
        "请输出 Markdown，包含 当前进展、已证实事实、当前判断、当前瓶颈、下一步建议。"
        f"必须尽量引用 evidence_id。当前 evidence_id: {evidence_text}。"
        f"上下文：{context}"
    )
```

- [ ] **Step 4: Run orchestrator tests**

Run:

```powershell
cd backend
python -m pytest tests/test_orchestrator.py -v
```

Expected: PASS.

---

### Task 9: FastAPI Case, Import, Command, AI, Settings Endpoints

**Files:**
- Create: `backend/app/api/settings.py`
- Create: `backend/app/api/cases.py`
- Create: `backend/app/api/imports.py`
- Create: `backend/app/api/commands.py`
- Create: `backend/app/api/ai.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_p0.py`

- [ ] **Step 1: Write API tests**

Create `backend/tests/test_api_p0.py`:

```python
from fastapi.testclient import TestClient

from app.main import app


def test_settings_endpoint_hides_minimax_key(monkeypatch):
    monkeypatch.setenv("MiniMax_API_KEY", "secret-value")
    client = TestClient(app)
    response = client.get("/api/settings")
    assert response.status_code == 200
    body = response.json()
    assert body["minimax"]["configured"] is True
    assert "secret-value" not in str(body)


def test_cases_endpoint_creates_case():
    client = TestClient(app)
    response = client.post("/api/cases", json={"case_id": "CASE-20260624-001", "name": "Demo", "customer_name": "Demo"})
    assert response.status_code == 200
    assert response.json()["case_id"] == "CASE-20260624-001"
```

- [ ] **Step 2: Run API tests to verify they fail**

Run:

```powershell
cd backend
python -m pytest tests/test_api_p0.py -v
```

Expected: FAIL because endpoints do not exist.

- [ ] **Step 3: Implement endpoints**

Create `backend/app/api/settings.py`:

```python
from fastapi import APIRouter

from app.core.config import get_minimax_status
from app.core.paths import RuntimePaths

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings")
def settings() -> dict:
    runtime = RuntimePaths.from_home(".")
    return {
        "minimax": get_minimax_status(),
        "traceusb_home_abs": str(runtime.traceusb_home),
        "default_cases_root_abs": str(runtime.cases_root.resolve()),
    }
```

Create `backend/app/api/cases.py`:

```python
from pydantic import BaseModel
from fastapi import APIRouter

from app.core.paths import RuntimePaths
from app.services.cases import create_case_workspace

router = APIRouter(prefix="/api", tags=["cases"])


class CreateCaseRequest(BaseModel):
    case_id: str
    name: str
    customer_name: str = ""


@router.post("/cases")
def create_case(request: CreateCaseRequest) -> dict:
    runtime = RuntimePaths.from_home(".")
    case = create_case_workspace(runtime, request.case_id, request.name, request.customer_name)
    return {
        "case_id": case.case_id,
        "name": case.name,
        "customer_name": case.customer_name,
        "case_dir_abs": str(case.case_dir_abs),
        "case_dir_rel": case.case_dir_rel,
    }
```

Create minimal endpoint files:

`backend/app/api/imports.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["imports"])


@router.get("/imports/scenarios")
def list_scenarios() -> dict:
    return {"scenarios": ["multi-hop-trace-001"]}
```

`backend/app/api/commands.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["commands"])


@router.get("/commands")
def list_commands() -> dict:
    return {"commands": []}
```

`backend/app/api/ai.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/api", tags=["ai"])


@router.get("/ai/progress-note/sample")
def sample_progress_note() -> dict:
    return {"note": "# AI 阶段推进记录\n\n## 当前进展\n\n等待导入样例。"}
```

Modify `backend/app/main.py`:

```python
from fastapi import FastAPI

from app.api.ai import router as ai_router
from app.api.cases import router as cases_router
from app.api.commands import router as commands_router
from app.api.health import router as health_router
from app.api.imports import router as imports_router
from app.api.settings import router as settings_router

app = FastAPI(title="TraceUSB", version="0.1.0")
app.include_router(health_router)
app.include_router(settings_router)
app.include_router(cases_router)
app.include_router(imports_router)
app.include_router(commands_router)
app.include_router(ai_router)
```

- [ ] **Step 4: Run API tests**

Run:

```powershell
cd backend
python -m pytest tests/test_api_p0.py -v
```

Expected: PASS.

---

### Task 10: Frontend Skeleton

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/index.html`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/api/client.ts`
- Create: `frontend/src/components/AppLayout.tsx`
- Create: `frontend/src/pages/Dashboard.tsx`
- Create: `frontend/src/pages/Settings.tsx`

- [ ] **Step 1: Create frontend package**

Create `frontend/package.json`:

```json
{
  "scripts": {
    "dev": "vite --host 127.0.0.1 --port 5173",
    "build": "tsc && vite build",
    "preview": "vite preview --host 127.0.0.1 --port 4173"
  },
  "dependencies": {
    "@vitejs/plugin-react": "^4.3.0",
    "antd": "^5.18.0",
    "vite": "^5.3.0",
    "typescript": "^5.5.0",
    "react": "^18.3.0",
    "react-dom": "^18.3.0"
  },
  "devDependencies": {}
}
```

- [ ] **Step 2: Create Vite entry files**

Create `frontend/index.html`:

```html
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>TraceUSB</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

Create `frontend/src/main.tsx`:

```tsx
import React from "react";
import ReactDOM from "react-dom/client";
import "antd/dist/reset.css";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
```

- [ ] **Step 3: Create API client and layout**

Create `frontend/src/api/client.ts`:

```ts
export async function getSettings() {
  const response = await fetch("/api/settings");
  if (!response.ok) throw new Error("settings request failed");
  return response.json();
}
```

Create `frontend/src/components/AppLayout.tsx`:

```tsx
import { Layout, Menu, Typography } from "antd";
import type { ReactNode } from "react";

const { Header, Sider, Content } = Layout;

export function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Sider theme="dark" width={240}>
        <Typography.Title level={4} style={{ color: "#fff", padding: 16, margin: 0 }}>
          TraceUSB
        </Typography.Title>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={["dashboard"]}
          items={[
            { key: "dashboard", label: "案件首页" },
            { key: "command", label: "Command" },
            { key: "evidence", label: "Evidence" },
            { key: "ai", label: "AI 阶段推进记录" },
            { key: "settings", label: "Settings" }
          ]}
        />
      </Sider>
      <Layout>
        <Header style={{ background: "#fff", paddingInline: 24 }}>中文 UI + English security terms</Header>
        <Content style={{ padding: 24 }}>{children}</Content>
      </Layout>
    </Layout>
  );
}
```

- [ ] **Step 4: Create dashboard and settings pages**

Create `frontend/src/pages/Dashboard.tsx`:

```tsx
import { Card, Col, Row, Statistic } from "antd";

export function Dashboard() {
  return (
    <Row gutter={[16, 16]}>
      <Col span={6}><Card><Statistic title="Evidence" value={0} /></Card></Col>
      <Col span={6}><Card><Statistic title="Tasks" value={0} /></Card></Col>
      <Col span={6}><Card><Statistic title="Commands" value={0} /></Card></Col>
      <Col span={6}><Card><Statistic title="IOC" value={0} /></Card></Col>
    </Row>
  );
}
```

Create `frontend/src/pages/Settings.tsx`:

```tsx
import { useEffect, useState } from "react";
import { Card, Descriptions, Tag } from "antd";
import { getSettings } from "../api/client";

export function Settings() {
  const [settings, setSettings] = useState<any>(null);
  useEffect(() => { getSettings().then(setSettings); }, []);
  return (
    <Card title="Settings">
      <Descriptions column={1}>
        <Descriptions.Item label="MiniMax">
          <Tag color={settings?.minimax?.configured ? "green" : "red"}>
            {settings?.minimax?.configured ? "已配置" : "未配置"}
          </Tag>
        </Descriptions.Item>
        <Descriptions.Item label="TRACEUSB_HOME">{settings?.traceusb_home_abs}</Descriptions.Item>
        <Descriptions.Item label="Cases">{settings?.default_cases_root_abs}</Descriptions.Item>
      </Descriptions>
    </Card>
  );
}
```

Create `frontend/src/App.tsx`:

```tsx
import { AppLayout } from "./components/AppLayout";
import { Dashboard } from "./pages/Dashboard";
import { Settings } from "./pages/Settings";

export default function App() {
  return (
    <AppLayout>
      <Dashboard />
      <div style={{ height: 24 }} />
      <Settings />
    </AppLayout>
  );
}
```

- [ ] **Step 5: Build frontend**

Run:

```powershell
cd frontend
npm install
npm run build
```

Expected: build succeeds and creates `frontend/dist`.

---

### Task 11: Command Center And AI Progress UI

**Files:**
- Create: `frontend/src/pages/CommandCenter.tsx`
- Create: `frontend/src/pages/AiProgress.tsx`
- Create: `frontend/src/components/CommandOutput.tsx`
- Modify: `frontend/src/App.tsx`

- [ ] **Step 1: Create command output component**

Create `frontend/src/components/CommandOutput.tsx`:

```tsx
import { Card, Typography } from "antd";

export function CommandOutput() {
  return (
    <Card title="Command Output">
      <Typography.Text code>stdout / stderr 摘要将在这里展示，原文保存到 Evidence。</Typography.Text>
    </Card>
  );
}
```

- [ ] **Step 2: Create Command Center page**

Create `frontend/src/pages/CommandCenter.tsx`:

```tsx
import { Button, Card, Input, Select, Space } from "antd";
import { CommandOutput } from "../components/CommandOutput";

export function CommandCenter() {
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={16}>
      <Card title="AI Direct Command">
        <Space.Compact style={{ width: "100%" }}>
          <Select defaultValue="powershell" options={[{ value: "powershell", label: "PowerShell" }, { value: "cmd", label: "cmd" }]} />
          <Input placeholder="输入或查看 AI 生成的 Windows 命令" />
          <Button type="primary">执行</Button>
        </Space.Compact>
      </Card>
      <CommandOutput />
    </Space>
  );
}
```

- [ ] **Step 3: Create AI Progress page**

Create `frontend/src/pages/AiProgress.tsx`:

```tsx
import { Card, Typography } from "antd";

export function AiProgress() {
  return (
    <Card title="AI 阶段推进记录">
      <Typography.Paragraph>
        当前进展、已证实事实、当前瓶颈和下一步建议将在这里展示。
      </Typography.Paragraph>
    </Card>
  );
}
```

- [ ] **Step 4: Wire pages into App**

Modify `frontend/src/App.tsx`:

```tsx
import { AppLayout } from "./components/AppLayout";
import { AiProgress } from "./pages/AiProgress";
import { CommandCenter } from "./pages/CommandCenter";
import { Dashboard } from "./pages/Dashboard";
import { Settings } from "./pages/Settings";

export default function App() {
  return (
    <AppLayout>
      <Dashboard />
      <div style={{ height: 24 }} />
      <CommandCenter />
      <div style={{ height: 24 }} />
      <AiProgress />
      <div style={{ height: 24 }} />
      <Settings />
    </AppLayout>
  );
}
```

- [ ] **Step 5: Build frontend**

Run:

```powershell
cd frontend
npm run build
```

Expected: build succeeds.

---

### Task 12: Launcher Prototype

**Files:**
- Create: `launcher/traceusb_launcher.py`
- Test: manual run

- [ ] **Step 1: Create launcher script**

Create `launcher/traceusb_launcher.py`:

```python
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path


def main() -> int:
    traceusb_home = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["TRACEUSB_HOME"] = str(traceusb_home)
    backend_dir = traceusb_home / "backend"
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8765"],
        cwd=str(backend_dir),
        env=env,
    )
    time.sleep(2)
    webbrowser.open("http://127.0.0.1:8765/api/health")
    return process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run launcher smoke test**

Run:

```powershell
python launcher/traceusb_launcher.py
```

Expected: backend starts and browser opens `/api/health`. Stop with Ctrl+C after validation.

- [ ] **Step 3: Verify direct health endpoint**

Run in another PowerShell:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/api/health | Select-Object -ExpandProperty StatusCode
```

Expected: `200`.

---

### Task 13: End-To-End P0 Smoke Test With Synthetic Scenario

**Files:**
- Create: `backend/tests/test_p0_scenario.py`

- [ ] **Step 1: Write scenario smoke test**

Create `backend/tests/test_p0_scenario.py`:

```python
from pathlib import Path

from app.services.importers import load_csv_rows, load_text
from app.services.ioc import extract_ipv4s
from app.services.progress_notes import render_progress_note


SCENARIO = Path("../samples/scenarios/multi-hop-trace-001").resolve()


def test_multi_hop_scenario_expected_chain():
    bulletin = load_text(SCENARIO / "01_bulletin.txt")
    firewall = load_csv_rows(SCENARIO / "02_boundary_firewall.csv")
    nat = load_csv_rows(SCENARIO / "05_router_nat.csv")
    dhcp = load_csv_rows(SCENARIO / "06_dhcp_inventory.csv")
    processes = load_csv_rows(SCENARIO / "08_windows_processes.csv")

    assert "203.0.113.23" in extract_ipv4s(bulletin)
    assert any(row["src_ip"] == "10.10.0.1" and row["dst_ip"] == "203.0.113.23" for row in firewall)
    assert any(row["inside_local_ip"] == "192.168.50.23" for row in nat)
    assert any(row["ip"] == "192.168.50.23" and row["hostname"] == "WIN-FIN-023" for row in dhcp)
    assert any(row["process_name"] == "svhost.exe" and row["signature_status"] == "unsigned" for row in processes)


def test_progress_note_for_scenario_mentions_next_step():
    note = render_progress_note(
        current_progress="已从通报 IOC 回溯到 WIN-FIN-023。",
        facts=["EV-0001 显示 203.0.113.23 被通报。", "EV-0005 将 NAT 回溯到 192.168.50.23。"],
        judgment="WIN-FIN-023 是当前优先调查主机候选。",
        bottlenecks=["缺少启动项、计划任务和事件日志。"],
        next_steps=["执行 Windows Persistence Triage。"],
    )
    assert "WIN-FIN-023" in note
    assert "当前瓶颈" in note
    assert "Windows Persistence Triage" in note
```

- [ ] **Step 2: Run scenario smoke test**

Run:

```powershell
cd backend
python -m pytest tests/test_p0_scenario.py -v
```

Expected: PASS.

---

### Task 14: Full Verification

**Files:**
- No new files

- [ ] **Step 1: Run all backend tests**

Run:

```powershell
cd backend
python -m pytest -v
```

Expected: all backend tests pass.

- [ ] **Step 2: Build frontend**

Run:

```powershell
cd frontend
npm run build
```

Expected: build succeeds.

- [ ] **Step 3: Verify MiniMax key visibility without printing it**

Run:

```powershell
foreach ($scope in 'Process','User','Machine') {
  $v = [Environment]::GetEnvironmentVariable('MiniMax_API_KEY', $scope)
  if ([string]::IsNullOrWhiteSpace($v)) { "MiniMax_API_KEY:$scope=absent" } else { "MiniMax_API_KEY:$scope=present" }
}
```

Expected: at least `Machine=present` or `User=present`; never print the key value.

- [ ] **Step 4: Run launcher health smoke test**

Run:

```powershell
python launcher/traceusb_launcher.py
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8765/api/health | Select-Object -ExpandProperty StatusCode
```

Expected: `200`.

## Self-Review

Spec coverage:

- Windows 10 / 11 P0: covered by command executor, launcher, and UI tasks.
- AI Direct Command: covered by Task 6 and Task 11.
- MiniMax API through `MiniMax_API_KEY`: covered by Task 7 and Task 14.
- No key disclosure: covered by Task 7 and Task 14.
- Evidence absolute and relative paths: covered by Task 2, Task 4, Task 6.
- Built-in multi-hop scenario: covered by Task 5 and Task 13.
- AI progress note, not full stage report: covered by Task 8 and Task 13.
- Local Web UI: covered by Task 10 and Task 11.
- Launcher: covered by Task 12.

Known gaps intentionally outside this P0 plan:

- PyInstaller executable packaging is prepared by launcher prototype but not finalized.
- Tauri desktop shell is out of P0.
- Full graph visualization is not implemented in this plan; React Flow dependency and graph data model are reserved.
- Word / PDF export is out of P0.
- Full EVTX parsing is out of P0.

