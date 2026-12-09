"""Check the pitch deck for the things that make a deck look machine-made.

    python tools/pitch_lint.py        # exits 1 and lists every problem

Copy (on-screen text and speaker notes): the AI-sounding words from video/tools/vo.py, em dashes, and slogan
tricolons (three very short sentences in a row). CSS: gradient text, glass, glow shadows, linear or overshooting
easing, and the fonts we dropped.
"""
import ast
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "docs" / "pitch" / "deck.html"
HAND = ROOT / "docs" / "pitch" / "hand.js"


def banned_words() -> list[str]:
    tree = ast.parse((ROOT / "video" / "tools" / "vo.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "BANNED" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("BANNED not found in video/tools/vo.py")


def copy_of(page: str) -> list[tuple[str, str]]:
    """(slide id, text) for every slide's visible words and notes."""
    out = []
    for sid, body in re.findall(r'<section class="slide[^"]*" id="([^"]+)"(.*?)</section>', page, re.S):
        body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S)
        body = re.sub(r"<[^>]+>", " ", body)
        out.append((sid, re.sub(r"\s+", " ", html.unescape(body)).strip()))
    return out


def main() -> None:
    page = DECK.read_text(encoding="utf-8")
    css = "\n".join(re.findall(r"<style>(.*?)</style>", page, re.S)) + "\n" + HAND.read_text(encoding="utf-8")
    problems = []

    words = banned_words()
    for sid, text in copy_of(page):
        low = text.lower()
        problems += [f"{sid}: AI-sounding word \"{w}\"" for w in words if re.search(rf"\b{re.escape(w)}", low)]
        if "—" in text:
            problems.append(f"{sid}: em dash")
        for a, b, c in zip(*(re.split(r"(?<=[.!?])\s+", text)[i:] for i in range(3))):
            if all(0 < len(s.split()) <= 3 for s in (a, b, c)):
                problems.append(f"{sid}: slogan tricolon \"{a} {b} {c}\"")

    checks = [
        (r"background-clip\s*:\s*text", "gradient text"),
        (r"backdrop-filter", "glass (backdrop-filter)"),
        (r"box-shadow\s*:[^;]*\d+px\s+\d+px\s+[1-9]\d*px", "blurred box-shadow (glow)"),
        (r"(?<!type=\")\blinear\b(?!-gradient)", "linear easing"),
        (r"\b(Inter|Clash Display|Clash Outline)\b", "a dropped font"),
    ]
    problems += [f"css: {name}" for pat, name in checks if re.search(pat, css)]
    for m in re.finditer(r"cubic-bezier\(([^)]*)\)", css):
        x1, y1, x2, y2 = (float(v) for v in m.group(1).split(","))
        if not (0 <= y1 <= 1 and 0 <= y2 <= 1):
            problems.append(f"css: overshooting easing {m.group(0)}")

    if problems:
        print("\n".join(sorted(set(problems))))
        sys.exit(1)
    print("pitch lint: clean")


if __name__ == "__main__":
    main()
