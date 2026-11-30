"""
Data models for RDP Recognize.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime


class Status(enum.Enum):
    """Session result status categories."""
    SUCCESS = "SUCCESS"
    AUTH_FAILED = "AUTH_FAILED"
    ACCOUNT_LOCKED = "ACCOUNT_LOCKED"
    TIMEOUT = "TIMEOUT"
    UNREACHABLE = "UNREACHABLE"
    CRASH = "CRASH"
    ERROR = "ERROR"


@dataclass
class Target:
    """Parsed RDP target."""
    ip: str
    port: int
    username: str
    password: str | None = None  # None when format is ip:port@rdp_nameuser

    @property
    def address(self) -> str:
        return f"{self.ip}:{self.port}"

    @property
    def label(self) -> str:
        return f"{self.ip}_{self.port}_{self.username}"

    def __str__(self) -> str:
        return f"{self.ip}:{self.port}@{self.username}"


@dataclass
class SessionResult:
    """Result of an RDP session attempt."""
    target: Target
    status: Status
    screenshot_path: str | None = None
    message: str = ""
    timestamp: datetime = field(default_factory=datetime.now)
    duration_seconds: float = 0.0

    def to_dict(self) -> dict:
        return {
            "ip": self.target.ip,
            "port": self.target.port,
            "username": self.target.username,
            "status": self.status.value,
            "screenshot": self.screenshot_path,
            "message": self.message,
            "timestamp": self.timestamp.isoformat(),
            "duration_seconds": round(self.duration_seconds, 2),
        }
