"""
Concurrent task orchestrator for RDP Recognize.

Manages a thread pool to process the target list in parallel.
"""

from __future__ import annotations

import signal
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from config import Config
from connector import connect_and_capture
from logger import SessionLogger
from models import SessionResult, Target


class Runner:
    """Orchestrates concurrent RDP sessions across a list of targets."""

    def __init__(self, targets: list[Target], config: Config, logger: SessionLogger):
        self.targets = targets
        self.config = config
        self.logger = logger
        self._shutdown = False

    def run(self) -> list[SessionResult]:
        """
        Process all targets concurrently and return results.
        Handles graceful shutdown on SIGINT/SIGTERM.
        """
        results: list[SessionResult] = []

        # Register signal handlers for graceful shutdown
        original_sigint = signal.getsignal(signal.SIGINT)
        original_sigterm = signal.getsignal(signal.SIGTERM)

        def _signal_handler(sig, frame):
            print("\n⚠️  Shutdown requested, finishing current tasks...", flush=True)
            self._shutdown = True

        signal.signal(signal.SIGINT, _signal_handler)
        signal.signal(signal.SIGTERM, _signal_handler)

        total = len(self.targets)
        print(
            f"\n🚀 Processing {total} target(s) with "
            f"{self.config.max_workers} worker(s)...\n",
            flush=True,
        )

        try:
            with ThreadPoolExecutor(max_workers=self.config.max_workers) as executor:
                # Submit all tasks
                future_to_target = {}
                for target in self.targets:
                    if self._shutdown:
                        break
                    future = executor.submit(
                        connect_and_capture, target, self.config
                    )
                    future_to_target[future] = target

                # Collect results as they complete
                completed = 0
                for future in as_completed(future_to_target):
                    if self._shutdown:
                        # Cancel remaining futures
                        for f in future_to_target:
                            f.cancel()
                        break

                    target = future_to_target[future]
                    completed += 1

                    try:
                        result = future.result()
                    except Exception as exc:
                        from models import Status

                        result = SessionResult(
                            target=target,
                            status=Status.CRASH,
                            message=f"Unhandled exception: {exc}",
                        )

                    results.append(result)
                    # Clear any previous progress line before logging result
                    if sys.stdout.isatty():
                        sys.stdout.write("\r\033[K")
                    self.logger.log(result)

                    if completed % 5 == 0:
                        self.logger.save(quiet=True)

                    # Fixed-width progress indicator (25 chars)
                    bar_width = 25
                    filled = int(bar_width * completed / total) if total else bar_width
                    bar = f"{'█' * filled}{'░' * (bar_width - filled)}"
                    pct = (completed / total * 100) if total else 100
                    sys.stdout.write(
                        f"\r  Progress: [{completed}/{total}] {bar} {pct:.0f}%"
                    )
                    sys.stdout.flush()

        finally:
            # Restore original signal handlers
            signal.signal(signal.SIGINT, original_sigint)
            signal.signal(signal.SIGTERM, original_sigterm)

        print()  # Newline after progress bar
        return results
