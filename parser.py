"""
Target list file parser for RDP Recognize.

Supported formats:
  ip:port@username:password
  ip:port@username;password
  ip:port@DOMAIN\\user:password
  ip:port@DOMAIN\\user;password
  ip:port@DOMAIN\\user;          (no password)
  ip:port@rdp_nameuser
  ip:port | username:password
  ip:port | DOMAIN\\user:password
"""

from __future__ import annotations

import re
from pathlib import Path

from models import Target


def _parse_line(line: str) -> Target | None:
    """
    Parse a single target line. Supports multiple separators:
      - '@' or ' | ' between address and credentials
      - ':' or ';' between username and password
    """
    # Normalize: strip whitespace
    line = line.strip()

    # --- Split address from credentials ---
    # Try ' | ' separator first, then '|', then '@'
    cred_part = None
    addr_part = None

    if " | " in line:
        addr_part, cred_part = line.split(" | ", 1)
    elif "|" in line:
        addr_part, cred_part = line.split("|", 1)
    elif "@" in line:
        addr_part, cred_part = line.split("@", 1)
    else:
        return None

    addr_part = addr_part.strip()
    cred_part = cred_part.strip()

    if not addr_part or not cred_part:
        return None

    # --- Parse ip:port ---
    addr_match = re.match(r"^([^:]+):(\d+)$", addr_part)
    if not addr_match:
        return None

    ip = addr_match.group(1).strip()
    port = int(addr_match.group(2))

    # --- Parse username and password ---
    # Try ';' separator first (handles DOMAIN\user;pass and DOMAIN\user;)
    # Then try ':' but be careful: DOMAIN\user:pass — the ':' separates user from pass
    username = None
    password = None

    if ";" in cred_part:
        parts = cred_part.split(";", 1)
        username = parts[0].strip()
        pw = parts[1].strip() if len(parts) > 1 else ""
        password = pw if pw else None
    elif ":" in cred_part:
        # Need to handle DOMAIN\user:pass — split on LAST ':' only if
        # there's content after it. But also handle user:pass (no domain).
        # Strategy: split from the right on ':', max 1 split
        parts = cred_part.rsplit(":", 1)
        if len(parts) == 2 and parts[1].strip():
            username = parts[0].strip()
            password = parts[1].strip()
        else:
            username = cred_part.strip()
            password = None
    else:
        # No separator — entire cred_part is the username
        username = cred_part.strip()
        password = None

    if not username:
        return None

    return Target(ip=ip, port=port, username=username, password=password)


def parse_targets(filepath: str) -> list[Target]:
    """Parse a target list file and return a list of Target objects.

    Blank lines and lines starting with '#' are skipped.
    """
    path = Path(filepath)
    if not path.is_file():
        raise FileNotFoundError(f"Target file not found: {filepath}")

    targets: list[Target] = []
    errors: list[str] = []

    for lineno, raw_line in enumerate(path.read_text().splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        target = _parse_line(line)
        if target is None:
            errors.append(f"Line {lineno}: invalid format: {line!r}")
            continue

        targets.append(target)

    if errors:
        import sys
        for e in errors:
            print(f"[WARN] {e}", file=sys.stderr)

    return targets
