"""
RDP connection engine using xfreerdp subprocess.

Handles lightweight TCP pre-checks, single-connection RDP sessions,
low-bandwidth optimizations, screenshot capture, and error classification.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from config import Config
from models import SessionResult, Status, Target
from screenshotter import annotate_screenshot, create_error_image


# FreeRDP 3.x exit code mappings (partial)
# https://github.com/FreeRDP/FreeRDP/blob/master/include/freerdp/error.h
_EXIT_CODE_MAP: dict[int, Status] = {
    0: Status.SUCCESS,
    1: Status.ERROR,
    2: Status.TIMEOUT,
    5: Status.TIMEOUT,         # CONNECT_TRANSPORT_FAILED
    132: Status.AUTH_FAILED,   # CONNECT_LOGON_FAILURE
    133: Status.ACCOUNT_LOCKED,  # CONNECT_ACCOUNT_LOCKED_OUT
}

# Patterns to detect errors from xfreerdp stderr/stdout
_ERROR_PATTERNS: list[tuple[re.Pattern, Status]] = [
    (re.compile(r"ERRCONNECT_LOGON_FAILURE", re.I), Status.AUTH_FAILED),
    (re.compile(r"ERRCONNECT_AUTHENTICATION_FAILED", re.I), Status.AUTH_FAILED),
    (re.compile(r"LOGON_FAILED", re.I), Status.AUTH_FAILED),
    (re.compile(r"STATUS_LOGON_FAILURE", re.I), Status.AUTH_FAILED),
    (re.compile(r"ERRCONNECT_ACCOUNT_LOCKED_OUT", re.I), Status.ACCOUNT_LOCKED),
    (re.compile(r"ACCOUNT.*LOCKED", re.I), Status.ACCOUNT_LOCKED),
    (re.compile(r"ACCOUNT.*DISABLED", re.I), Status.ACCOUNT_LOCKED),
    (re.compile(r"STATUS_ACCOUNT_DISABLED", re.I), Status.ACCOUNT_LOCKED),
    (re.compile(r"ERRCONNECT_CONNECT_TRANSPORT_FAILED", re.I), Status.UNREACHABLE),
    (re.compile(r"ERRCONNECT_DNS_NAME_NOT_FOUND", re.I), Status.UNREACHABLE),
    (re.compile(r"unable to connect", re.I), Status.UNREACHABLE),
    (re.compile(r"ERRCONNECT_CONNECT_FAILED", re.I), Status.UNREACHABLE),
    (re.compile(r"ConnectLayer.*failed", re.I), Status.UNREACHABLE),
    (re.compile(r"Couldn't get socket", re.I), Status.UNREACHABLE),
    (re.compile(r"Connection refused", re.I), Status.UNREACHABLE),
    (re.compile(r"No route to host", re.I), Status.UNREACHABLE),
    (re.compile(r"Network is unreachable", re.I), Status.UNREACHABLE),
    (re.compile(r"Connection timed out", re.I), Status.TIMEOUT),
    (re.compile(r"ERRCONNECT_CONNECT_CANCELLED", re.I), Status.TIMEOUT),
    (re.compile(r"ERRCONNECT_SECURITY_NEGO_CONNECT_FAILED", re.I), Status.ERROR),
]


def _classify_error(exit_code: int, output: str) -> tuple[Status, str]:
    """Determine status from xfreerdp exit code and output text."""
    for pattern, status in _ERROR_PATTERNS:
        if pattern.search(output):
            return status, f"Matched pattern: {pattern.pattern}"

    if exit_code in _EXIT_CODE_MAP:
        return _EXIT_CODE_MAP[exit_code], f"Exit code: {exit_code}"

    if exit_code != 0:
        return Status.ERROR, f"Unknown exit code: {exit_code}"

    return Status.SUCCESS, "OK"


def _split_domain_user(username: str) -> tuple[str | None, str]:
    """Split DOMAIN\\user into (domain, user). Returns (None, user) if no domain."""
    if "\\" in username:
        parts = username.split("\\", 1)
        return parts[0], parts[1]
    if "/" in username:
        parts = username.split("/", 1)
        return parts[0], parts[1]
    return None, username


def _check_tcp_reachable(
    ip: str,
    port: int,
    timeout: float,
) -> tuple[bool, Status | None, str]:
    """Perform a lightweight TCP handshake check before invoking xfreerdp."""
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True, None, "TCP reachable"
    except (socket.timeout, TimeoutError):
        return False, Status.TIMEOUT, f"TCP pre-check timed out ({timeout}s)"
    except ConnectionRefusedError:
        return False, Status.UNREACHABLE, "TCP connection refused"
    except socket.gaierror as exc:
        return False, Status.UNREACHABLE, f"DNS resolution failed: {exc}"
    except OSError as exc:
        return False, Status.UNREACHABLE, f"TCP unreachable: {exc}"


def _build_xfreerdp_cmd(
    target: Target,
    config: Config,
    *,
    auth_only: bool = False,
) -> tuple[list[str], str | None]:
    """
    Build the xfreerdp command line and optional stdin password.

    Uses /from-stdin:force when a password is present so credentials are
    never exposed in process arguments. Applies low-bandwidth flags when
    configured for slow links (e.g., ~20 KB/s).
    """
    domain, username = _split_domain_user(target.username)

    cmd = [
        config.xfreerdp_bin,
        f"/v:{target.ip}",
        f"/port:{target.port}",
        f"/u:{username}",
        f"/size:{config.screen_width}x{config.screen_height}",
        f"/timeout:{config.connection_timeout * 1000}",
        "/cert:ignore",
        "/log-level:ERROR",
    ]

    if domain:
        cmd.append(f"/d:{domain}")

    password = target.password or ""
    stdin_password: str | None = None
    if password:
        cmd.append("/from-stdin:force")
        stdin_password = f"{password}\n"
    else:
        cmd.append("/p:")

    if auth_only:
        cmd.append("+auth-only")
    else:
        cmd.append("-decorations")
        cmd.append(f"/bpp:{config.bpp}")
        if config.network_type != "auto":
            cmd.append(f"/network:{config.network_type}")
        if config.low_bandwidth or config.network_type == "modem":
            cmd.extend([
                "-wallpaper",
                "-themes",
                "-fonts",
                "/compression-level:2",
                "/audio-mode:none",
            ])

    return cmd, stdin_password


def _maybe_error_image(
    target: Target,
    label: str,
    config: Config,
    ts: datetime,
) -> str | None:
    """Create an error placeholder image unless disabled in config."""
    if config.no_error_images:
        return None
    return str(create_error_image(target, label, config, ts))


def _capture_display_screenshot(tmpdir: Path) -> Path | None:
    """Attempt to capture the local display using available X11/framebuffer tools."""
    screenshot_file = Path(tmpdir) / "capture.png"

    # Method 1: ImageMagick `import`
    try:
        res = subprocess.run(
            ["import", "-window", "root", str(screenshot_file)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode == 0 and screenshot_file.exists():
            return screenshot_file
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Method 2: `xwd` + `convert`
    try:
        xwd_file = Path(tmpdir) / "capture.xwd"
        xwd_res = subprocess.run(
            ["xwd", "-root", "-out", str(xwd_file)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if xwd_res.returncode == 0 and xwd_file.exists():
            conv_res = subprocess.run(
                ["convert", str(xwd_file), str(screenshot_file)],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if conv_res.returncode == 0 and screenshot_file.exists():
                return screenshot_file
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    # Method 3: `fbgrab` (Termux / framebuffer fallback)
    try:
        fb_res = subprocess.run(
            ["fbgrab", str(screenshot_file)],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if fb_res.returncode == 0 and screenshot_file.exists():
            return screenshot_file
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    return None


def _run_auth_only(
    target: Target,
    config: Config,
    ts: datetime,
    start_time: float,
) -> SessionResult:
    """Run xfreerdp in +auth-only mode without opening a desktop session."""
    cmd, stdin_pw = _build_xfreerdp_cmd(target, config, auth_only=True)
    env = os.environ.copy()

    try:
        res = subprocess.run(
            cmd,
            input=stdin_pw,
            capture_output=True,
            text=True,
            timeout=config.connection_timeout + 10,
            env=env,
        )
        duration = time.time() - start_time
        combined_output = f"{res.stdout}\n{res.stderr}"
        status, msg = _classify_error(res.returncode, combined_output)

        if status == Status.SUCCESS:
            img = _maybe_error_image(target, "SUCCESS (auth-only)", config, ts)
            return SessionResult(
                target=target,
                status=Status.SUCCESS,
                screenshot_path=img,
                message="Auth succeeded (auth-only mode)",
                timestamp=ts,
                duration_seconds=duration,
            )

        img = _maybe_error_image(target, status.value, config, ts)
        return SessionResult(
            target=target,
            status=status,
            screenshot_path=img,
            message=msg,
            timestamp=ts,
            duration_seconds=duration,
        )

    except subprocess.TimeoutExpired:
        duration = time.time() - start_time
        img = _maybe_error_image(target, "TIMEOUT", config, ts)
        return SessionResult(
            target=target,
            status=Status.TIMEOUT,
            screenshot_path=img,
            message="Auth-only connection timed out",
            timestamp=ts,
            duration_seconds=duration,
        )
    except Exception as exc:
        duration = time.time() - start_time
        img = _maybe_error_image(target, "CRASH", config, ts)
        return SessionResult(
            target=target,
            status=Status.CRASH,
            screenshot_path=img,
            message=f"Auth phase exception: {exc}",
            timestamp=ts,
            duration_seconds=duration,
        )


def connect_and_capture(target: Target, config: Config) -> SessionResult:
    """
    Execute an RDP session for a single target:
    1. Optional fast TCP port reachability pre-check
    2. Single xfreerdp connection (auth-only or full desktop + screenshot)
    3. Annotate and save the screenshot or error placeholder
    """
    start_time = time.time()
    ts = datetime.now()

    # --- Step 1: Fast TCP reachability pre-check ---
    if config.tcp_timeout > 0:
        reachable, tcp_status, tcp_msg = _check_tcp_reachable(
            target.ip, target.port, config.tcp_timeout
        )
        if not reachable:
            duration = time.time() - start_time
            status = tcp_status or Status.UNREACHABLE
            img = _maybe_error_image(target, status.value, config, ts)
            return SessionResult(
                target=target,
                status=status,
                screenshot_path=img,
                message=tcp_msg,
                timestamp=ts,
                duration_seconds=duration,
            )

    # --- Step 2: Auth-only fast path ---
    if config.auth_only:
        return _run_auth_only(target, config, ts, start_time)

    # --- Step 3: Single full connection + screenshot ---
    cmd, stdin_pw = _build_xfreerdp_cmd(target, config, auth_only=False)
    env = os.environ.copy()

    with tempfile.TemporaryDirectory(prefix="rdp_") as tmpdir:
        proc: subprocess.Popen[str] | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE if stdin_pw else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=env,
            )

            if stdin_pw and proc.stdin:
                try:
                    proc.stdin.write(stdin_pw)
                    proc.stdin.close()
                except BrokenPipeError:
                    pass

            # Poll until wait_before_screenshot elapses, failing fast if xfreerdp exits early
            deadline = time.monotonic() + config.wait_before_screenshot
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    stdout, stderr = proc.communicate(timeout=3)
                    duration = time.time() - start_time
                    status, msg = _classify_error(proc.returncode, f"{stdout}\n{stderr}")
                    if status == Status.SUCCESS:
                        status = Status.ERROR
                        msg = "Session exited unexpectedly before screenshot"
                    img = _maybe_error_image(target, status.value, config, ts)
                    return SessionResult(
                        target=target,
                        status=status,
                        screenshot_path=img,
                        message=msg,
                        timestamp=ts,
                        duration_seconds=duration,
                    )
                time.sleep(0.25)

            # Session is still alive — capture screenshot
            screenshot_file = _capture_display_screenshot(Path(tmpdir))

            # Terminate the RDP session cleanly
            proc.terminate()
            try:
                proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate(timeout=3)

            duration = time.time() - start_time

            if screenshot_file and screenshot_file.exists():
                annotated_path = annotate_screenshot(screenshot_file, target, config, ts)
                return SessionResult(
                    target=target,
                    status=Status.SUCCESS,
                    screenshot_path=str(annotated_path),
                    message="Connected and captured screenshot",
                    timestamp=ts,
                    duration_seconds=duration,
                )

            info_img = _maybe_error_image(
                target,
                "SUCCESS (no display — screenshot unavailable)",
                config,
                ts,
            )
            return SessionResult(
                target=target,
                status=Status.SUCCESS,
                screenshot_path=info_img,
                message="Auth succeeded; screenshot capture unavailable (headless)",
                timestamp=ts,
                duration_seconds=duration,
            )

        except subprocess.TimeoutExpired:
            if proc and proc.poll() is None:
                proc.kill()
                proc.communicate(timeout=3)
            duration = time.time() - start_time
            img = _maybe_error_image(target, "TIMEOUT", config, ts)
            return SessionResult(
                target=target,
                status=Status.TIMEOUT,
                screenshot_path=img,
                message="Full connection timed out",
                timestamp=ts,
                duration_seconds=duration,
            )
        except Exception as exc:
            if proc and proc.poll() is None:
                proc.kill()
            duration = time.time() - start_time
            img = _maybe_error_image(target, "CRASH", config, ts)
            return SessionResult(
                target=target,
                status=Status.CRASH,
                screenshot_path=img,
                message=f"Connection exception: {exc}",
                timestamp=ts,
                duration_seconds=duration,
            )
