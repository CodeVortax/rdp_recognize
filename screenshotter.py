"""
Screenshot capture and annotation module.

Uses Pillow to overlay IP, port, and timestamp onto captured screenshots.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from config import Config
from models import Target


def _safe_filename_part(value: str) -> str:
    """Sanitize a string for safe use in a filename."""
    return value.replace("\\", "_").replace("/", "_").replace(":", "_")


def _load_font(config: Config) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Load a TrueType font, falling back to default if unavailable."""
    # Try common Termux / Linux font paths
    font_candidates = [
        config.font_path,
        "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSansMono.ttf",
        "/data/data/com.termux/files/usr/share/fonts/TTF/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
        "/system/fonts/DroidSansMono.ttf",
        "/system/fonts/Roboto-Regular.ttf",
    ]
    for fp in font_candidates:
        if fp and Path(fp).is_file():
            try:
                return ImageFont.truetype(fp, config.font_size)
            except Exception:
                continue
    # Ultimate fallback
    return ImageFont.load_default()


def annotate_screenshot(
    image_path: str | Path,
    target: Target,
    config: Config,
    timestamp: datetime | None = None,
) -> Path:
    """
    Open a screenshot image, overlay target info and timestamp,
    and save it into the date-organized output directory.

    Returns the path to the saved annotated image.
    """
    timestamp = timestamp or datetime.now()
    image_path = Path(image_path)

    img = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = _load_font(config)

    # Build overlay text
    lines = [
        f"IP: {target.ip}  Port: {target.port}",
        f"User: {target.username}",
        f"Date: {timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    text = "\n".join(lines)

    # Calculate text bounding box
    bbox = draw.multiline_textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    # Semi-transparent background rectangle (top-left corner)
    padding = 10
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.rectangle(
        [
            (padding - 4, padding - 4),
            (padding + text_w + 8, padding + text_h + 8),
        ],
        fill=(0, 0, 0, 160),
    )
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    # Redraw text on composited image
    draw = ImageDraw.Draw(img)
    draw.multiline_text(
        (padding, padding),
        text,
        fill=(0, 255, 0),
        font=font,
    )

    # Save
    out_dir = config.get_output_dir()
    safe_user = _safe_filename_part(target.username)
    out_name = (
        f"{target.ip}_{target.port}_{safe_user}_"
        f"{timestamp.strftime('%H%M%S')}.png"
    )
    out_path = out_dir / out_name
    img.save(str(out_path), "PNG")

    return out_path


def create_error_image(
    target: Target,
    status_text: str,
    config: Config,
    timestamp: datetime | None = None,
) -> Path:
    """
    Create a placeholder image for failed connections,
    showing the error status overlaid.
    """
    timestamp = timestamp or datetime.now()

    img = Image.new("RGB", (config.screen_width, config.screen_height), (30, 30, 30))
    draw = ImageDraw.Draw(img)
    font = _load_font(config)

    lines = [
        f"RDP Connection Failed",
        f"",
        f"IP: {target.ip}  Port: {target.port}",
        f"User: {target.username}",
        f"Status: {status_text}",
        f"Date: {timestamp.strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    text = "\n".join(lines)

    # Center text
    bbox = draw.multiline_textbbox((0, 0), text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]
    x = (config.screen_width - text_w) // 2
    y = (config.screen_height - text_h) // 2

    draw.multiline_text((x, y), text, fill=(255, 60, 60), font=font, align="center")

    out_dir = config.get_output_dir()
    safe_user = _safe_filename_part(target.username)
    out_name = (
        f"{target.ip}_{target.port}_{safe_user}_"
        f"{timestamp.strftime('%H%M%S')}_ERROR.png"
    )
    out_path = out_dir / out_name
    img.save(str(out_path), "PNG")

    return out_path
