"""Build the single-file pitch deck: docs/pitch/deck.html -> docs/pitch/Countersign-pitch.html.

Fonts and hand.js are inlined so the deck runs with no network. The Devanagari font is cut down to the
characters the deck uses. The backup video (demo_backup.mp4) stays a separate file next to the HTML.

    python tools/pitch_build.py
"""
import base64
import io
import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1] / "docs" / "pitch"
SRC, OUT = ROOT / "deck.html", ROOT / "Countersign-pitch.html"
MIME = {".woff2": "font/woff2", ".otf": "font/otf", ".ttf": "font/ttf"}


def devanagari_subset(path: Path, html: str) -> bytes:
    chars = {c for c in html if "ऀ" <= c <= "ॿ"} | set("।॥ ")
    font = TTFont(path)
    opts = subset.Options()
    opts.layout_features = ["*"]
    sub = subset.Subsetter(opts)
    sub.populate(text="".join(sorted(chars)))
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


def main() -> None:
    html = SRC.read_text(encoding="utf-8")

    def inline(m: re.Match) -> str:
        name = m.group(1)
        path = ROOT / "fonts" / name
        if name.startswith("NotoSansDevanagari"):
            data, mime, fmt = devanagari_subset(path, html), "font/ttf", "truetype"
        else:
            data, mime = path.read_bytes(), MIME[path.suffix]
            fmt = {"font/woff2": "woff2", "font/otf": "opentype", "font/ttf": "truetype"}[mime]
        return f'url("data:{mime};base64,{base64.b64encode(data).decode()}") format("{fmt}")'

    out = re.sub(r'url\("fonts/([^"]+)"\) format\("[^"]+"\)', inline, html)
    hand = (ROOT / "hand.js").read_text(encoding="utf-8")
    out = out.replace('<script src="hand.js"></script>', "<script>\n" + hand + "\n</script>")
    assert 'url("fonts/' not in out and 'src="hand.js"' not in out, "something was not inlined"
    OUT.write_text(out, encoding="utf-8")
    print(f"{OUT.relative_to(ROOT.parents[1])}: {OUT.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
