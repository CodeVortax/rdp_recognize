# Changelog

All notable changes to **RDP Recognize** are documented in this file.

## 2026-11-30 – Enhanced low‑bandwidth support
- Added new configuration fields in `config.py`:
  - `tcp_timeout`, `bpp`, `network_type`, `low_bandwidth`, `auth_only`, `no_error_images`, `resume`.
- Implemented fast TCP pre‑check to quickly skip unreachable hosts.
- Integrated `/from-stdin:force` handling to avoid password leakage.
- New low‑bandwidth optimizations in `connector.py`:
  - Auto‑apply `/network:modem`, reduced color depth, disable wallpaper/themes/fonts, lower compression level, mute audio.
  - Optional **auth‑only** mode for credential validation without a full desktop session.
  - Conditional generation of placeholder error images.
- Updated `logger.py` to support resume functionality, tracking processed targets.
- Extended CLI in `main.py` with flags:
  - `--low-bandwidth` / `--20kb` / `--slow`
  - `--tcp-timeout`, `--bpp`, `--network`, `--auth-only`, `--no-error-images`, `--resume`.
  - Defaults adapt when low‑bandwidth mode is active.
- Refactored `runner.py` progress display and auto‑save every 5 targets.
- Added safe filename handling for usernames with backslashes.
- Updated README with usage examples for low‑bandwidth and resume.
- Added comprehensive unit tests covering new features (`test_rdp_recognize.py`).
- Minor code clean‑ups and doc‑strings.

## Future work (optional)
- Add adaptive bandwidth detection based on measured RTT.
- Provide a Docker image for easier deployment on non‑Termux systems.
- Integrate optional SMB file share export for collected screenshots.
