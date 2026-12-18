"""WCAG 2.x contrast ratio between two sRGB colours."""


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #rrggbb, got {hex_color!r}")
    r, g, b = (int(value[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(foreground: str, background: str) -> float:
    """1.0 (no contrast) .. 21.0 (black on white). Symmetric in its arguments."""
    a, b = relative_luminance(foreground), relative_luminance(background)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def best_text_on(background: str) -> str:
    """White or near-black, whichever reads better on `background` (button labels)."""
    dark, white = "#0b0b0f", "#ffffff"
    return white if contrast_ratio(white, background) >= contrast_ratio(dark, background) else dark
