"""Build the PowerPoint backup of the pitch from the HTML deck, with the same beats and motion.

    python tools/pitch_pptx.py            # -> docs/pitch/Countersign-pitch.pptx

The deck (docs/pitch/deck.html) is served locally and opened in headless Chrome:
- every piece of slide text becomes a real, editable PowerPoint text box, at the position, size, spacing and colour
  it has in the HTML;
- the drawings (the robot hand, the phones, pen marks, bars, rules) become transparent picture layers;
- each element gets the beat, delay and eased entrance it has in the HTML. Things that leave on a later beat fade
  out. Slides change with Morph, so the hand glides from the cover into slide 2.

Install the fonts in docs/pitch/fonts first (Bricolage Deck Regular and Bold, Satoshi, Noto Sans Devanagari), or
PowerPoint swaps them for its own.
"""
import functools
import html
import http.server
import json
import re
import shutil
import socketserver
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

ROOT = Path(__file__).resolve().parents[1] / "docs" / "pitch"
OUT = ROOT / "Countersign-pitch.pptx"
CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
]
SCALE = 2                     # render scale for picture layers
EMU = 12192000 / 1920         # EMU per stage pixel
PT = 0.5                      # points per stage pixel (1920 px = 960 pt)
PAPER = (0xF2, 0xED, 0xE4)
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


# ---------------------------------------------------------------- rendering
def chrome() -> str:
    for c in CHROME_PATHS:
        if Path(c).exists() or shutil.which(c):
            return c
    raise SystemExit("Chrome or Edge is needed to render the slides")


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def manifest(base: str) -> list[dict]:
    dom = subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--window-size=1920,1080", "--virtual-time-budget=8000",
                          "--dump-dom", f"{base}/deck.html?pptx=manifest"], capture_output=True, text=True, encoding="utf-8").stdout
    m = re.search(r'<pre id="manifest">(.*?)</pre>', dom, re.S)
    if not m:
        raise SystemExit("could not read the slide manifest from deck.html")
    return json.loads(html.unescape(m.group(1)))


def render(base, slide, layer, out: Path, scale, state=None):
    url = f"{base}/deck.html?pptx=layer&slide={slide}&layer={layer}" + (f"&state={state}" if state else "")
    subprocess.run([chrome(), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--window-size=1920,1080",
                    f"--force-device-scale-factor={scale}", "--default-background-color=00000000",
                    "--run-all-compositor-stages-before-draw", "--virtual-time-budget=2500", f"--screenshot={out}", url],
                   capture_output=True)


def crop(path: Path, scale: int):
    """Crop a transparent render to its content: (path, x, y, w, h) in stage pixels, or None if it is empty."""
    im = Image.open(path).convert("RGBA")
    box = im.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox()
    if not box:
        return None
    pad = 2 * scale
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(im.width, box[2] + pad), min(im.height, box[3] + pad))
    im.crop(box).save(path, optimize=True)
    return path, box[0] / scale, box[1] / scale, (box[2] - box[0]) / scale, (box[3] - box[1]) / scale


# ---------------------------------------------------------------- animation XML (eased: decel / accel, never linear)
class Ids:
    def __init__(self):
        self.n = 2

    def __call__(self):
        self.n += 1
        return self.n


def _tgt(spid):
    return f'<p:tgtEl><p:spTgt spid="{spid}"/></p:tgtEl>'


def _set_vis(ids, spid, val="visible", delay=0):
    return (f'<p:set><p:cBhvr><p:cTn id="{ids()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="{delay}"/></p:stCondLst>'
            f'</p:cTn>{_tgt(spid)}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:to><p:strVal val="{val}"/></p:to></p:set>')


def _filter(ids, spid, flt, dur, trans="in", ease=(0, 100000)):
    return (f'<p:animEffect transition="{trans}" filter="{flt}"><p:cBhvr><p:cTn id="{ids()}" dur="{dur}" accel="{ease[0]}" '
            f'decel="{ease[1]}"/>{_tgt(spid)}</p:cBhvr></p:animEffect>')


def _anim(ids, spid, attr, keys, dur, ease=(0, 100000)):
    tavs = "".join(f'<p:tav tm="{int(t * 100000)}"><p:val><p:strVal val="{v}"/></p:val></p:tav>' for t, v in keys)
    return (f'<p:anim calcmode="lin" valueType="num"><p:cBhvr additive="base"><p:cTn id="{ids()}" dur="{dur}" fill="hold" '
            f'accel="{ease[0]}" decel="{ease[1]}"/>{_tgt(spid)}<p:attrNameLst><p:attrName>{attr}</p:attrName></p:attrNameLst>'
            f'</p:cBhvr><p:tavLst>{tavs}</p:tavLst></p:anim>')


INOUT = (50000, 50000)
EFFECTS = {   # name -> (presetID, behaviours)
    "in": (42, lambda i, s: _filter(i, s, "fade", 900) + _anim(i, s, "ppt_y", [(0, "#ppt_y+0.013"), (1, "#ppt_y")], 1100)),
    "in-x": (42, lambda i, s: _filter(i, s, "fade", 900) + _anim(i, s, "ppt_x", [(0, "#ppt_x-0.0094"), (1, "#ppt_x")], 1100)),
    "fade": (10, lambda i, s: _filter(i, s, "fade", 400)),
    "pen": (22, lambda i, s: _filter(i, s, "wipe(right)", 1100, ease=INOUT)),
    "rule": (22, lambda i, s: _filter(i, s, "wipe(right)", 1000)),
    "bar": (22, lambda i, s: _filter(i, s, "wipe(right)", 1300)),
    "sheet": (2, lambda i, s: _anim(i, s, "ppt_y", [(0, "#ppt_y+1"), (1, "#ppt_y")], 1050, INOUT)),
    "hand": (42, lambda i, s: _filter(i, s, "fade", 600) + _anim(i, s, "ppt_x", [(0, "#ppt_x+0.156"), (1, "#ppt_x")], 1700)
             + _anim(i, s, "ppt_y", [(0, "#ppt_y+0.7"), (1, "#ppt_y")], 1700)),
}


def entrance(ids, spid, fx, delay, node):
    preset, build = EFFECTS.get(fx, EFFECTS["in"])
    return (f'<p:par><p:cTn id="{ids()}" presetID="{preset}" presetClass="entr" presetSubtype="0" fill="hold" nodeType="{node}">'
            f'<p:stCondLst><p:cond delay="{int(delay)}"/></p:stCondLst><p:childTnLst>{_set_vis(ids, spid)}{build(ids, spid)}'
            f'</p:childTnLst></p:cTn></p:par>')


def exit_(ids, spid, delay, node, away=False):
    move = (_anim(ids, spid, "ppt_x", [(0, "#ppt_x"), (1, "#ppt_x+0.27")], 1000, (60000, 0))
            + _anim(ids, spid, "ppt_y", [(0, "#ppt_y"), (1, "#ppt_y+0.6")], 1000, (60000, 0))) if away else ""
    dur = 1000 if away else 450
    return (f'<p:par><p:cTn id="{ids()}" presetID="10" presetClass="exit" presetSubtype="0" fill="hold" nodeType="{node}">'
            f'<p:stCondLst><p:cond delay="{int(delay)}"/></p:stCondLst><p:childTnLst>'
            f'{_filter(ids, spid, "fade", dur, "out", INOUT)}{move}{_set_vis(ids, spid, "hidden", dur - 1)}</p:childTnLst></p:cTn></p:par>')


def timing_xml(beats):
    """beats[b] = [("in", spid, fx, delay) | ("out", spid, delay, away)]; beat 0 runs by itself, later beats on a click."""
    ids, groups = Ids(), []
    for b, items in enumerate(beats):
        if not items:
            continue
        items = sorted(items, key=lambda t: t[3] if t[0] == "in" else t[2])
        body = []
        for k, it in enumerate(items):
            node = ("afterEffect" if b == 0 else "clickEffect") if k == 0 else "withEffect"
            body.append(entrance(ids, it[1], it[2], it[3], node) if it[0] == "in" else exit_(ids, it[1], it[2], node, it[3]))
        start = '<p:cond delay="indefinite"/>' + ('<p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond>' if b == 0 else "")
        groups.append(f'<p:par><p:cTn id="{ids()}" fill="hold"><p:stCondLst>{start}</p:stCondLst><p:childTnLst>'
                      f'<p:par><p:cTn id="{ids()}" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst>'
                      f'<p:childTnLst>{"".join(body)}</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par>')
    if not groups:
        return None
    return (f'<p:timing xmlns:p="{P_NS}"><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
            f'<p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq">'
            f'<p:childTnLst>{"".join(groups)}</p:childTnLst></p:cTn>'
            f'<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
            f'<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
            f'</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')


TRANSITION = (
    '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
    '<mc:Choice xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main" Requires="p159">'
    f'<p:transition xmlns:p="{P_NS}" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" spd="slow" p14:dur="900">'
    '<p159:morph option="byObject"/></p:transition></mc:Choice>'
    f'<mc:Fallback><p:transition xmlns:p="{P_NS}" spd="med"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>')


# ---------------------------------------------------------------- text
def colour(css: str) -> RGBColor:
    """CSS rgb()/rgba() to a solid colour, flattened onto the paper."""
    v = [float(x) for x in re.findall(r"[\d.]+", css)]
    a = v[3] if len(v) > 3 else 1.0
    return RGBColor(*(round(a * c + (1 - a) * p) for c, p in zip(v[:3], PAPER)))


def font_for(run) -> tuple[str, bool]:
    fam, w = run["family"], run["weight"]
    if "Bricolage" in fam:
        return "Bricolage Deck", w >= 760
    if re.search("[\u0900-\u097f]", run["t"]) or "Devanagari" in fam:
        return "Noto Sans Devanagari", w >= 600
    if 500 <= w < 600:
        return "Satoshi Medium", False
    return "Satoshi", w >= 600


HIGHLIGHT = {"pink": "FF48B0", "violet": "C1B2D6"}


def add_text(slide, it, colour_override=None, dx=0.0, dy=0.0):
    w = it["w"] * 1.04 + 6
    box = slide.shapes.add_textbox(Emu(round((it["x"] + dx) * EMU)), Emu(round((it["y"] + dy) * EMU)),
                                   Emu(round(w * EMU)), Emu(round((it["h"] + it["lh"] * 0.2) * EMU)))
    tf = box.text_frame
    tf.word_wrap, tf.auto_size, tf.vertical_anchor = True, MSO_AUTO_SIZE.NONE, MSO_ANCHOR.TOP
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    p.alignment = {"center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(it["align"], PP_ALIGN.LEFT)
    p.line_spacing = Pt(it["lh"] * PT)
    for r in it["runs"]:
        if r.get("br"):
            p.add_line_break()
            continue
        run = p.add_run()
        run.text = r["t"]
        name, bold = font_for(r)
        f = run.font
        f.size, f.bold, f.name = Pt(r["size"] * PT), bold, name
        f.color.rgb = colour_override or colour(r["color"])
        rpr = run._r.get_or_add_rPr()
        if r["ls"]:
            rpr.set("spc", str(round(r["ls"] * PT * 100)))
        if r.get("hl") and not colour_override:
            hl = etree.SubElement(rpr, qn("a:highlight"))
            etree.SubElement(hl, qn("a:srgbClr")).set("val", HIGHLIGHT[r["hl"]])
            rpr.insert(list(rpr).index(rpr.find(qn("a:solidFill"))) + 1, hl)
        if name == "Noto Sans Devanagari":
            cs = etree.SubElement(rpr, qn("a:cs")); cs.set("typeface", name)
    return box


def add_pic(slide, item, name):
    path, x, y, w, h = item
    shp = slide.shapes.add_picture(str(path), Emu(round(x * EMU)), Emu(round(y * EMU)), Emu(round(w * EMU)), Emu(round(h * EMU)))
    shp.name = name
    return shp


# ---------------------------------------------------------------- build
def hand_steps(hand: dict):
    """{"0": "talk,caught@2300"} -> [(beat, name, delay), …]"""
    out = []
    for k, v in hand.items():
        for step in v.split(","):
            name, _, d = step.partition("@")
            out.append((int(k), name, int(d or 0)))
    return out


def main() -> None:
    srv, port = serve()
    base = f"http://127.0.0.1:{port}"
    tmp = Path(tempfile.mkdtemp(prefix="pitch_pptx_"))
    try:
        slides = manifest(base)
        jobs = []
        for s in slides:
            jobs += [(s["id"], "bg", 1, None), (s["id"], "base", SCALE, None)]
            for it in s["items"]:
                if it["kind"] != "g":
                    continue
                names = [n for _, n, _ in hand_steps(it["hand"])] if it.get("hand") else []
                if "caught" in names:
                    jobs += [(s["id"], str(it["i"]), SCALE, "talking"), (s["id"], str(it["i"]), SCALE, "caught")]
                elif "ring" in names:
                    jobs.append((s["id"], str(it["i"]), SCALE, "ringing"))
                elif names and names[0] in ("arrive", "talk"):
                    jobs.append((s["id"], str(it["i"]), SCALE, "talking"))
                else:
                    jobs.append((s["id"], str(it["i"]), SCALE, None))
        print(f"rendering {len(jobs)} picture layers…")

        def run(job):
            sid, layer, scale, state = job
            out = tmp / f"{sid}__{layer}__{state or 'x'}.png"
            render(base, sid, layer, out, scale, state)
            if layer == "bg":
                jpg = out.with_suffix(".jpg")
                Image.open(out).convert("RGB").save(jpg, quality=90)
                return job, (jpg, 0, 0, 1920, 1080)
            return job, crop(out, scale)

        with ThreadPoolExecutor(max_workers=8) as pool:
            done = dict(pool.map(run, jobs))

        prs = Presentation()
        prs.slide_width, prs.slide_height = Emu(12192000), Emu(6858000)
        blank = prs.slide_layouts[6]
        ink2 = RGBColor(*(round(.72 * c + .28 * p) for c, p in zip((0x22, 0x1C, 0x21), PAPER)))

        for si, s in enumerate(slides):
            sl = prs.slides.add_slide(blank)
            add_pic(sl, done[(s["id"], "bg", 1, None)], "!!bg")
            if not s["bare"]:
                for txt, x, align in (("Countersign", 96, "left"), (s["folio"], 1224, "right")):
                    head = {"x": x, "y": 40, "w": 600, "h": 20, "lh": 18, "align": align,
                            "runs": [{"t": txt, "family": "Satoshi", "weight": 600 if txt == "Countersign" else 450, "size": 18,
                                      "color": "rgb(0,0,0)", "ls": 0}]}
                    add_text(sl, head, colour_override=ink2).name = "head"
            b = done[(s["id"], "base", SCALE, None)]
            if b:
                add_pic(sl, b, "base")

            beats = [[] for _ in range(max(1, s["beats"]))]

            def place(shape_id, unit, fx):
                if unit["b"] >= 0:
                    beats[unit["b"]].append(("in", shape_id, fx, unit["d"]))
                if unit["exit"] is not None and unit["exit"] > max(unit["b"], -1) and unit["exit"] < len(beats):
                    beats[unit["exit"]].append(("out", shape_id, 0, False))

            for it in s["items"]:
                if it["kind"] == "t":
                    fx = it["fx"] or "in"
                    if it["print"]:   # two plates: violet first, then pink a little out of register
                        em = it["runs"][0]["size"]
                        v = add_text(sl, it, colour_override=RGBColor(0x76, 0x5B, 0xA7), dx=0.022 * em, dy=0.018 * em)
                        place(v.shape_id, it, "fade")
                        t = add_text(sl, it, colour_override=RGBColor(0xFF, 0x48, 0xB0))
                        place(t.shape_id, {**it, "d": it["d"] + 140}, "fade")
                    else:
                        place(add_text(sl, it).shape_id, it, fx)
                    continue

                steps = hand_steps(it["hand"]) if it.get("hand") else []
                names = [n for _, n, _ in steps]
                key = lambda st: done.get((s["id"], str(it["i"]), SCALE, st))
                if "caught" in names:          # the hand comes in talking, the screen floods, it lets go and leaves
                    talk, caught = key("talking"), key("caught")
                    beat, _, d = next(st for st in steps if st[1] == "caught")
                    a = add_pic(sl, talk, "hand talking")
                    c = add_pic(sl, caught, "hand caught")
                    beats[beat] += [("in", a.shape_id, "hand", 0), ("in", c.shape_id, "fade", d),
                                    ("out", a.shape_id, d + 400, False), ("out", c.shape_id, d + 1000, True)]
                elif names:
                    img = key("ringing") if "ring" in names else key("talking") if names[0] in ("arrive", "talk") else key(None)
                    if not img:
                        continue
                    pic = add_pic(sl, img, "!!hand" if s["id"] in ("s-cover", "s-problem") else "hand")
                    if names[0] == "arrive":
                        beats[steps[0][0]].append(("in", pic.shape_id, "hand", steps[0][2]))
                    elif it["b"] >= 0:
                        place(pic.shape_id, it, it["fx"] or "in")
                else:
                    img = key(None)
                    if not img:
                        continue
                    fx = it["fx"] or "in"
                    place(add_pic(sl, img, f"{fx} {it['i']}").shape_id, it, fx)

            if s["id"] == "s-video" and (ROOT / "demo_backup.mp4").exists():
                sl.shapes.add_movie(str(ROOT / "demo_backup.mp4"), Emu(round(820 * EMU)), Emu(round(230 * EMU)),
                                    Emu(round(310 * EMU)), Emu(round(660 * EMU)), mime_type="video/mp4")

            el = sl._element
            el.append(etree.fromstring(TRANSITION))
            t = timing_xml(beats)
            if t:
                el.append(etree.fromstring(t))
            if s["hidden"]:
                el.set("show", "0")
            sl.notes_slide.notes_text_frame.text = s["notes"]

        prs.save(OUT)
        print(f"{OUT.relative_to(ROOT.parents[1])}: {len(slides)} slides, {OUT.stat().st_size / 1e6:.1f} MB")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
