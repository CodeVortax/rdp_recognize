"""
Structured logging module for RDP Recognize.

Outputs to both stdout (human-readable) and a JSON log file.
"""

from __future__ import annotations

import json
import sys
import threading
from datetime import datetime
from pathlib import Path

from models import SessionResult, Status

# ANSI color codes for terminal output
_COLORS = {
    Status.SUCCESS: "\033[92m",       # Green
    Status.AUTH_FAILED: "\033[91m",   # Red
    Status.ACCOUNT_LOCKED: "\033[93m",  # Yellow
    Status.TIMEOUT: "\033[33m",       # Orange
    Status.UNREACHABLE: "\033[35m",   # Magenta
    Status.CRASH: "\033[91;1m",       # Bold Red
    Status.ERROR: "\033[91m",         # Red
}
_RESET = "\033[0m"
_BOLD = "\033[1m"


class SessionLogger:
    """Thread-safe logger that writes to stdout and a JSON log file."""

    def __init__(self, log_file: str = "session_log.json", resume: bool = False):
        self.log_file = Path(log_file)
        self._lock = threading.Lock()
        self._results: list[dict] = []
        self._completed_keys: set[tuple[str, int, str]] = set()

        # Ensure log directory exists
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

        if resume and self.log_file.is_file():
            self._load_existing()

    def _load_existing(self) -> None:
        """Load previous results from log_file for --resume support."""
        try:
            data = json.loads(self.log_file.read_text())
            prev = data.get("results", [])
            if isinstance(prev, list):
                self._results = prev
                for item in prev:
                    key = (
                        str(item.get("ip", "")),
                        int(item.get("port", 0)),
                        str(item.get("username", "")),
                    )
                    self._completed_keys.add(key)
        except Exception:
            pass

    def is_completed(self, ip: str, port: int, username: str) -> bool:
        """Return True if target was already logged in a previous resumed run."""
        return (ip, port, username) in self._completed_keys

    def log(self, result: SessionResult) -> None:
        """Log a session result to stdout and buffer for file."""
        self._print_result(result)
        with self._lock:
            self._results.append(result.to_dict())

    def _print_result(self, result: SessionResult) -> None:
        """Print a formatted result line to stdout."""
        color = _COLORS.get(result.status, "")
        status_str = result.status.value.ljust(15)
        target_str = str(result.target).ljust(40)

        line = (
            f"{color}[{status_str}]{_RESET} "
            f"{_BOLD}{target_str}{_RESET} "
            f"({result.duration_seconds:.1f}s) "
            f"{result.message}"
        )
        # Thread-safe print
        with self._lock:
            print(line, flush=True)

    def save(self, quiet: bool = False) -> None:
        """Write all buffered results to the JSON log file."""
        with self._lock:
            data = {
                "run_timestamp": datetime.now().isoformat(),
                "total": len(self._results),
                "summary": self._build_summary(),
                "results": self._results,
            }
            self.log_file.write_text(json.dumps(data, indent=2, ensure_ascii=False))

        if not quiet:
            print(f"\n📋 Log saved to: {self.log_file}", flush=True)

    def _build_summary(self) -> dict:
        """Build a summary count of each status."""
        summary: dict[str, int] = {}
        for r in self._results:
            status = r["status"]
            summary[status] = summary.get(status, 0) + 1
        return summary

    def print_summary(self) -> None:
        """Print a final summary table to stdout."""
        with self._lock:
            summary = self._build_summary()

        print(f"\n{'=' * 60}")
        print(f"{_BOLD}  RDP Session Summary{_RESET}")
        print(f"{'=' * 60}")
        total = sum(summary.values())
        for status_name, count in sorted(summary.items()):
            try:
                status = Status(status_name)
                color = _COLORS.get(status, "")
            except ValueError:
                color = ""
            bar = "█" * count
            pct = (count / total * 100) if total else 0
            print(f"  {color}{status_name.ljust(16)}{_RESET} {bar} {count} ({pct:.0f}%)")
        print(f"{'─' * 60}")
        print(f"  {'Total'.ljust(16)} {total}")
        print(f"{'=' * 60}\n")
