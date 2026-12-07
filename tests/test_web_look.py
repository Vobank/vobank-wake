"""The phone page's look: readable text (WCAG AA) in light and dark, the same palette as the autopilot phone app."""
import re
import unittest
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "vobank_wake" / "web" / "style.css").read_text(encoding="utf-8")


def lum(hexcol: str) -> float:
    h = hexcol.lstrip("#")

    def ch(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(int(h[i:i + 2], 16) / 255) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def themes():
    split = CSS.index("@media (prefers-color-scheme: dark)")
    for name, block in (("light", CSS[:split]), ("dark", CSS[split:])):
        yield name, dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})\b", block))


class WebLook(unittest.TestCase):
    def test_text_holds_aa_on_page_and_card(self):
        for name, v in themes():
            for fg in ("fg", "muted", "ok", "bad"):
                for bg in ("bg", "card"):
                    self.assertGreaterEqual(ratio(v[fg], v[bg]), 4.5, f"{name}: --{fg} on --{bg}")
            self.assertGreaterEqual(ratio(v["accent-text"], v["accent"]), 4.5, f"{name}: button text")

    def test_warm_palette_and_serif_heading(self):
        light, dark = (v for _, v in themes())
        self.assertEqual((light["bg"], light["accent"]), ("#faf9f5", "#a14526"))   # the autopilot phone app's
        self.assertEqual((dark["bg"], dark["accent"]), ("#1f1e1d", "#eca58c"))
        self.assertRegex(CSS, r"h1 \{[^}]*font-family: var\(--serif\)")
        self.assertIn("color-scheme: light dark", CSS)


if __name__ == "__main__":
    unittest.main()
