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
        relative_path = Path(rel_path)
        if relative_path.is_absolute() or relative_path.drive or relative_path.root:
            raise ValueError("Path must be relative to TRACEUSB_HOME.")

        resolved_path = (self.traceusb_home / relative_path).resolve()
        try:
            resolved_path.relative_to(self.traceusb_home)
        except ValueError as exc:
            raise ValueError("Path escapes TRACEUSB_HOME.") from exc

        return resolved_path

    def rel_to_home(self, abs_path: str | Path) -> Path:
        return Path(abs_path).resolve().relative_to(self.traceusb_home)

    def case_dir(self, case_id: str) -> Path:
        return self.cases_root / case_id
