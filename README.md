# RDP Recognize — Modular RDP Health-Check & Screenshot Tool

A Termux-compatible, multithreaded RDP management tool that connects to target hosts, captures annotated screenshots, and logs structured session results.

## Features

- 📋 Parse target lists (`ip:port@username:password`)
- 🖥️ Automated RDP connections via `xfreerdp`
- 📸 Screenshot capture with IP/port/timestamp overlay
- 📂 Date-organized output (`./screenshots/YYYY-MM-DD/`)
- 📊 Structured JSON + text logging with status categories
- ⚡ Concurrent processing with configurable thread pool
- 🔒 Secure credential handling (no plaintext in process history)

## Installation (Termux)

```bash
pkg update && pkg install python pillow freerdp
pip install pillow
```

## Usage

```bash
# Basic usage
python3 main.py targets.txt

# Low-bandwidth mode (~20 KB/s or high-latency connections)
python3 main.py targets.txt --low-bandwidth

# Minimal bandwidth credential check only (no desktop session)
python3 main.py targets.txt --low-bandwidth --auth-only

# Resume an interrupted run
python3 main.py targets.txt --low-bandwidth --resume

# With custom options
python3 main.py targets.txt \
  --timeout 10 \
  --wait 5 \
  --workers 4 \
  --output ./screenshots

# Example targets.txt:
# 192.168.1.10:3389@admin:password123
# 10.0.0.5:3389@user:pass
```

## Status Categories

| Status | Description |
|--------|-------------|
| `SUCCESS` | Connected and captured screenshot |
| `AUTH_FAILED` | Incorrect username or password |
| `ACCOUNT_LOCKED` | User account locked or disabled |
| `TIMEOUT` | Connection timed out |
| `UNREACHABLE` | Host unreachable or port closed |
| `CRASH` | Unexpected runtime failure |
| `ERROR` | General error |

## Project Structure

```
rdp_recognize/
├── main.py              # Entry point & CLI
├── config.py            # Configuration dataclass
├── parser.py            # Target list file parser
├── connector.py         # RDP connection engine (xfreerdp wrapper)
├── screenshotter.py     # Screenshot capture & annotation
├── logger.py            # Structured logging (JSON + text)
├── runner.py            # Concurrent task orchestrator
├── models.py            # Data models (Target, SessionResult)
├── targets.txt          # Example target list
└── screenshots/         # Output directory (auto-created)
```
