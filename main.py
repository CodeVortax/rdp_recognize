#!/usr/bin/env python3
"""
RDP Recognize — Modular RDP Health-Check & Screenshot Tool

Usage:
    python3 main.py <targets_file> [options]

Examples:
    python3 main.py targets.txt
    python3 main.py targets.txt --timeout 15 --wait 8 --workers 6
    python3 main.py targets.txt --output /sdcard/rdp_screenshots
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from config import Config
from logger import SessionLogger
from models import Status
from parser import parse_targets
from runner import Runner


def _check_dependencies(config: Config) -> bool:
    """Verify that xfreerdp is available."""
    if not shutil.which(config.xfreerdp_bin):
        print(
            f"❌ Error: '{config.xfreerdp_bin}' not found in PATH.\n"
            f"   Install it with: pkg install freerdp",
            file=sys.stderr,
        )
        return False
    return True


def _build_argparser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rdp_recognize",
        description="Modular RDP health-check & screenshot tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Target file format (one per line):
  ip:port@username:password
  ip:port@rdp_nameuser

Lines starting with '#' are treated as comments.

Status categories:
  SUCCESS        Connected and captured screenshot
  AUTH_FAILED    Incorrect username or password
  ACCOUNT_LOCKED User account locked or disabled
  TIMEOUT        Connection timed out
  UNREACHABLE    Host unreachable or port closed
  CRASH          Unexpected runtime failure
  ERROR          General error
        """,
    )

    parser.add_argument(
        "targets",
        help="Path to target list file",
    )
    parser.add_argument(
        "-t", "--timeout",
        type=int,
        default=None,
        metavar="SEC",
        help="Connection timeout in seconds (default: 10, or 25 in --low-bandwidth)",
    )
    parser.add_argument(
        "-w", "--wait",
        type=int,
        default=None,
        metavar="SEC",
        help="Seconds to wait before screenshot (default: 5, or 12 in --low-bandwidth)",
    )
    parser.add_argument(
        "-j", "--workers",
        type=int,
        default=None,
        metavar="N",
        help="Max concurrent workers (default: 4, or 1 in --low-bandwidth)",
    )
    parser.add_argument(
        "-o", "--output",
        type=str,
        default="./screenshots",
        metavar="DIR",
        help="Output directory for screenshots (default: ./screenshots)",
    )
    parser.add_argument(
        "-l", "--log",
        type=str,
        default="session_log.json",
        metavar="FILE",
        help="Log file path (default: session_log.json)",
    )
    parser.add_argument(
        "--xfreerdp",
        type=str,
        default="xfreerdp",
        metavar="BIN",
        help="Path to xfreerdp binary (default: xfreerdp)",
    )
    parser.add_argument(
        "--resolution",
        type=str,
        default=None,
        metavar="WxH",
        help="RDP session resolution (default: 1280x720, or 800x600 in --low-bandwidth)",
    )
    parser.add_argument(
        "--low-bandwidth", "--20kb", "--slow",
        action="store_true",
        dest="low_bandwidth",
        help="Optimize for ~20 KB/s or high-latency connections (1 worker, modem profile, 16bpp, 800x600, longer timeouts)",
    )
    parser.add_argument(
        "--tcp-timeout",
        type=float,
        default=None,
        metavar="SEC",
        help="Fast TCP port pre-check timeout in seconds; 0 disables (default: 4.0, or 5.0 in --low-bandwidth)",
    )
    parser.add_argument(
        "--bpp",
        type=int,
        choices=[8, 15, 16, 24, 32],
        default=None,
        help="Color depth in bits per pixel (default: 32, or 16 in --low-bandwidth)",
    )
    parser.add_argument(
        "--network",
        type=str,
        choices=["auto", "modem", "broadband", "wan", "lan"],
        default=None,
        help="FreeRDP /network profile (default: auto, or modem in --low-bandwidth)",
    )
    parser.add_argument(
        "--auth-only",
        action="store_true",
        help="Only test authentication without opening desktop session (minimal bandwidth)",
    )
    parser.add_argument(
        "--no-error-images",
        action="store_true",
        help="Skip generating PNG placeholder images for failed targets",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Skip targets already present in the log file",
    )

    return parser


def _build_config(args: argparse.Namespace) -> Config:
    """Resolve CLI arguments and low-bandwidth defaults into a Config."""
    low = args.low_bandwidth
    resolution = args.resolution or ("800x600" if low else "1280x720")
    w, h = resolution.lower().split("x")
    screen_w, screen_h = int(w), int(h)

    return Config(
        targets_file=args.targets,
        connection_timeout=args.timeout if args.timeout is not None else (25 if low else 10),
        wait_before_screenshot=args.wait if args.wait is not None else (12 if low else 5),
        max_workers=args.workers if args.workers is not None else (1 if low else 4),
        tcp_timeout=args.tcp_timeout if args.tcp_timeout is not None else (5.0 if low else 4.0),
        output_dir=args.output,
        log_file=args.log,
        xfreerdp_bin=args.xfreerdp,
        screen_width=screen_w,
        screen_height=screen_h,
        bpp=args.bpp if args.bpp is not None else (16 if low else 32),
        network_type=args.network if args.network is not None else ("modem" if low else "auto"),
        low_bandwidth=low,
        auth_only=args.auth_only,
        no_error_images=args.no_error_images,
        resume=args.resume,
    )


def main() -> int:
    parser = _build_argparser()
    args = parser.parse_args()

    try:
        config = _build_config(args)
    except ValueError:
        print(f"❌ Invalid resolution format: {args.resolution}", file=sys.stderr)
        return 1

    # Check dependencies
    if not _check_dependencies(config):
        return 1

    # Parse targets
    print(f"📂 Loading targets from: {args.targets}")
    try:
        targets = parse_targets(args.targets)
    except FileNotFoundError as e:
        print(f"❌ {e}", file=sys.stderr)
        return 1

    if not targets:
        print("⚠️  No valid targets found in file.", file=sys.stderr)
        return 1

    print(f"✅ Loaded {len(targets)} target(s)")

    # Initialize logger (loads prior results if --resume is set)
    logger = SessionLogger(config.log_file, resume=config.resume)
    if config.resume:
        before = len(targets)
        targets = [
            t for t in targets
            if not logger.is_completed(t.ip, t.port, t.username)
        ]
        skipped = before - len(targets)
        if skipped:
            print(f"⏭️  Resuming: skipped {skipped} already-processed target(s)")
        if not targets:
            print("✅ All targets already processed.")
            logger.print_summary()
            return 0

    # Banner
    now = datetime.now()
    mode_parts = []
    if config.low_bandwidth:
        mode_parts.append("LOW-BANDWIDTH")
    if config.auth_only:
        mode_parts.append("AUTH-ONLY")
    mode_str = f" [{' | '.join(mode_parts)}]" if mode_parts else ""

    print(f"\n{'═' * 60}")
    print(f"  🖥️  RDP Recognize — Health Check Tool{mode_str}")
    print(f"  📅 {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  ⏱️  Timeout: {config.connection_timeout}s | Wait: {config.wait_before_screenshot}s | TCP: {config.tcp_timeout}s")
    print(f"  🎨 {config.screen_width}x{config.screen_height} @ {config.bpp}bpp | Network: {config.network_type}")
    print(f"  👷 Workers: {config.max_workers} | Targets: {len(targets)}")
    print(f"  📁 Output: {Path(config.output_dir).resolve()}")
    print(f"{'═' * 60}")

    # Run
    start = time.time()
    runner = Runner(targets, config, logger)
    results = runner.run()

    elapsed = time.time() - start

    # Summary
    logger.print_summary()
    logger.save()

    # Final stats
    success = sum(1 for r in results if r.status == Status.SUCCESS)
    total = len(results)
    pct = (success / total * 100) if total else 0.0
    print(f"⏱️  Total time: {elapsed:.1f}s")
    print(f"✅ Success rate: {success}/{total} ({pct:.0f}%)\n")

    # Return non-zero if any failures
    return 0 if success == total else 1


if __name__ == "__main__":
    sys.exit(main())
