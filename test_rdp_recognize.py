"""Unit tests for RDP Recognize."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import Config
from connector import (
    _build_xfreerdp_cmd,
    _check_tcp_reachable,
    _classify_error,
    connect_and_capture,
)
from logger import SessionLogger
from main import _build_argparser, _build_config
from models import SessionResult, Status, Target
from parser import parse_targets
from screenshotter import _safe_filename_part, create_error_image


class TestParser(unittest.TestCase):
    def test_supported_formats(self) -> None:
        content = "\n".join([
            "# comment",
            "192.168.1.10:3389@admin:pass123",
            "10.0.0.5:3389@DOMAIN\\user;secret",
            "10.0.0.6:3389 | user2:pw2",
            "10.0.0.7:3389@rdp_nameuser",
        ])
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
            tf.write(content)
            path = tf.name
        try:
            targets = parse_targets(path)
            self.assertEqual(len(targets), 4)
            self.assertEqual(targets[0].password, "pass123")
            self.assertEqual(targets[1].username, "DOMAIN\\user")
            self.assertEqual(targets[1].password, "secret")
            self.assertEqual(targets[2].username, "user2")
            self.assertIsNone(targets[3].password)
        finally:
            Path(path).unlink(missing_ok=True)


class TestConfigAndCLI(unittest.TestCase):
    def test_low_bandwidth_defaults(self) -> None:
        parser = _build_argparser()
        args = parser.parse_args(["targets.txt", "--20kb"])
        cfg = _build_config(args)
        self.assertTrue(cfg.low_bandwidth)
        self.assertEqual(cfg.max_workers, 1)
        self.assertEqual(cfg.connection_timeout, 25)
        self.assertEqual(cfg.wait_before_screenshot, 12)
        self.assertEqual(cfg.screen_width, 800)
        self.assertEqual(cfg.screen_height, 600)
        self.assertEqual(cfg.bpp, 16)
        self.assertEqual(cfg.network_type, "modem")
        self.assertEqual(cfg.tcp_timeout, 5.0)

    def test_low_bandwidth_explicit_overrides(self) -> None:
        parser = _build_argparser()
        args = parser.parse_args([
            "targets.txt", "--low-bandwidth", "-j", "2", "--bpp", "8", "--resolution", "640x480"
        ])
        cfg = _build_config(args)
        self.assertTrue(cfg.low_bandwidth)
        self.assertEqual(cfg.max_workers, 2)
        self.assertEqual(cfg.bpp, 8)
        self.assertEqual(cfg.screen_width, 640)
        self.assertEqual(cfg.screen_height, 480)


class TestConnector(unittest.TestCase):
    def test_build_cmd_low_bandwidth_uses_stdin_and_modem_flags(self) -> None:
        target = Target(ip="1.2.3.4", port=3389, username="CORP\\alice", password="secret")
        cfg = Config(low_bandwidth=True, network_type="modem", bpp=16, screen_width=800, screen_height=600)
        cmd, stdin_pw = _build_xfreerdp_cmd(target, cfg, auth_only=False)

        self.assertEqual(stdin_pw, "secret\n")
        self.assertIn("/from-stdin:force", cmd)
        self.assertNotIn("/p:secret", cmd)
        self.assertIn("/d:CORP", cmd)
        self.assertIn("/u:alice", cmd)
        self.assertIn("/network:modem", cmd)
        self.assertIn("/bpp:16", cmd)
        self.assertIn("-wallpaper", cmd)
        self.assertIn("-themes", cmd)
        self.assertIn("-fonts", cmd)
        self.assertIn("/compression-level:2", cmd)
        self.assertIn("/audio-mode:none", cmd)

    def test_tcp_precheck_refused_fast_fail(self) -> None:
        # Port 59999 on localhost should refuse immediately
        reachable, status, msg = _check_tcp_reachable("127.0.0.1", 59999, timeout=1.0)
        self.assertFalse(reachable)
        self.assertEqual(status, Status.UNREACHABLE)
        self.assertIn("refused", msg.lower())

    def test_connect_and_capture_skips_xfreerdp_when_tcp_unreachable(self) -> None:
        target = Target(ip="127.0.0.1", port=59999, username="admin", password="pw")
        cfg = Config(tcp_timeout=1.0, no_error_images=True)
        with patch("connector.subprocess.Popen") as mock_popen:
            result = connect_and_capture(target, cfg)
            mock_popen.assert_not_called()
        self.assertEqual(result.status, Status.UNREACHABLE)
        self.assertIsNone(result.screenshot_path)

    def test_classify_error_patterns(self) -> None:
        status, _ = _classify_error(132, "ERRCONNECT_LOGON_FAILURE")
        self.assertEqual(status, Status.AUTH_FAILED)
        status, _ = _classify_error(141, "Connection refused")
        self.assertEqual(status, Status.UNREACHABLE)


class TestScreenshotterAndLogger(unittest.TestCase):
    def test_safe_filename_and_error_image(self) -> None:
        self.assertEqual(_safe_filename_part("DOM\\User"), "DOM_User")
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Config(output_dir=tmpdir, screen_width=320, screen_height=240)
            target = Target(ip="10.0.0.1", port=3389, username="DOM\\User")
            img_path = create_error_image(target, "UNREACHABLE", cfg)
            self.assertTrue(img_path.exists())
            self.assertNotIn("\\", img_path.name)

    def test_logger_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = Path(tmpdir) / "log.json"
            logger1 = SessionLogger(str(log_path))
            t1 = Target(ip="1.1.1.1", port=3389, username="admin")
            logger1.log(SessionResult(target=t1, status=Status.SUCCESS, message="OK"))
            logger1.save(quiet=True)

            logger2 = SessionLogger(str(log_path), resume=True)
            self.assertTrue(logger2.is_completed("1.1.1.1", 3389, "admin"))
            self.assertFalse(logger2.is_completed("2.2.2.2", 3389, "admin"))
            data = json.loads(log_path.read_text())
            self.assertEqual(data["total"], 1)


if __name__ == "__main__":
    unittest.main()
