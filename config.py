"""
Configuration dataclass for RDP Recognize.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    """Global configuration for the RDP tool."""
    # Path to the target list file
    targets_file: str = "targets.txt"

    # Connection timeout in seconds
    connection_timeout: int = 10

    # Seconds to wait after connection before screenshot
    wait_before_screenshot: int = 5

    # Maximum concurrent workers
    max_workers: int = 4

    # Fast TCP port reachability pre-check timeout in seconds (0 = disabled)
    tcp_timeout: float = 4.0

    # Output base directory for screenshots
    output_dir: str = "./screenshots"

    # Log file path
    log_file: str = "session_log.json"

    # xfreerdp binary path (auto-detected)
    xfreerdp_bin: str = "xfreerdp"

    # Screen resolution for RDP session
    screen_width: int = 1280
    screen_height: int = 720

    # Color depth (bits per pixel: 8, 15, 16, 24, 32)
    bpp: int = 32

    # FreeRDP /network profile (auto, modem, broadband, wan, lan)
    network_type: str = "auto"

    # Enable low-bandwidth optimizations (for ~20 KB/s or high-latency links)
    low_bandwidth: bool = False

    # Only test authentication without opening desktop session
    auth_only: bool = False

    # Skip creating PNG placeholder images for failed connections
    no_error_images: bool = False

    # Resume from existing log file by skipping already-processed targets
    resume: bool = False

    # Font path for Pillow text overlay (Termux-compatible)
    font_path: str | None = None
    font_size: int = 20

    def get_output_dir(self) -> Path:
        """Return date-stamped output directory."""
        from datetime import date
        p = Path(self.output_dir) / date.today().isoformat()
        p.mkdir(parents=True, exist_ok=True)
        return p
