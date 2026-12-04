"""Draw the README charts from results/raw and results/summary.json, in the explainer page's print style.
Text is converted to outlines with the page's fonts (docs/fonts), because GitHub shows README images under a
policy that blocks web fonts; no font data ends up in the SVGs. Needs fontTools with brotli (pip install fonttools brotli).
Run: python3 tools/charts.py   (writes results/charts/*.svg)
Each chart animates in once from a start state; with animation off or unsupported it shows the finished chart."""
import json, os
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from summarize import policy

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "results")
OUT = os.path.join(RES, "charts")
FONTS = os.path.join(HERE, "..", "docs", "fonts")
S = json.load(open(os.path.join(RES, "summary.json")))

# Inks from the hero print, as on the explainer page. Roles: Jev orange, Gemini teal, the combined policy navy.
PAPER, PAPER_HI, NAVY, INK2 = "#f8e8c6", "#fcf1da", "#154060", "#2f4b61"
ORANGE, ORANGE_INK, TEAL, TEAL_INK, TEAL40, RULE, BROWN = "#e0691a", "#ad4a0a", "#2a8494", "#1c6573", "#a9cfcf", "#e3cfa5", "#8a6a3a"
W = 960


class Face:
    """One font at one weight; turns a string into SVG path data (no kerning, which these labels don't need)."""
    def __init__(self, file, **axes):
        f = TTFont(os.path.join(FONTS, file))
        if axes:
            f = instantiateVariableFont(f, axes)
        self.gs, self.cmap, self.hmtx = f.getGlyphSet(), f.getBestCmap(), f["hmtx"]
        self.upm = f["head"].unitsPerEm

    def glyph(self, ch):
        assert ord(ch) in self.cmap, f"glyph missing for {ch!r}"
        return self.cmap[ord(ch)]

    def width(self, s, size):
        return sum(self.hmtx[self.glyph(c)][0] for c in s) * size / self.upm

    def d(self, s, x, y, size, anchor="start"):
        x -= {"start": 0, "middle": self.width(s, size) / 2, "end": self.width(s, size)}[anchor]
        pen, k = SVGPathPen(self.gs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip(".")), size / self.upm
        for c in s:
            g = self.glyph(c)
            self.gs[g].draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
            x += self.hmtx[g][0] * k
        return pen.getCommands()


DISPLAY = Face("bricolage-grotesque-latin.woff2", wght=800)
LABEL = Face("bricolage-grotesque-latin.woff2", wght=600)
SERIF = Face("source-serif-4-latin.woff2", wght=400)
MONO = Face("jetbrains-mono-500-latin.woff2")


def text(face, s, x, y, size, fill, anchor="start", cls="", style=""):
    c = f' class="{cls}"' if cls else ""
    st = f' style="{style}"' if style else ""
    return f'<path d="{face.d(s, x, y, size, anchor)}" fill="{fill}"{c}{st}/>'


def delay(sec):
    return f"animation-delay:{sec:.2f}s"


CSS = """
@media (prefers-reduced-motion: no-preference) {
  .gx { transform-box: fill-box; transform-origin: 0 50%; animation: gx 1.1s cubic-bezier(.16,1,.3,1) both }
  .gy { transform-box: fill-box; transform-origin: 50% 100%; animation: gy 1.1s cubic-bezier(.16,1,.3,1) both }
  .draw { stroke-dasharray: 1; animation: draw 2.2s cubic-bezier(.16,1,.3,1) both }
  .fade { animation: fade .6s cubic-bezier(.16,1,.3,1) both }
  .reg { animation: reg 1.4s cubic-bezier(.16,1,.3,1) .1s both }
}
@keyframes gx { from { transform: scaleX(0) } }
@keyframes gy { from { transform: scaleY(0) } }
@keyframes draw { from { stroke-dashoffset: 1 } }
@keyframes fade { from { opacity: 0 } }
@keyframes reg { from { transform: translate(-9px, 6px); opacity: 0 } 40% { opacity: .42 } }
"""


def chart(name, h, title, sub, body, desc):
    """A paper plate with the page's orange dot rule, print grain and a misregistered title."""
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" aria-labelledby="t d">
<title id="t">{title}</title>
<desc id="d">{desc}</desc>
<defs>
<filter id="grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" stitchTiles="stitch" seed="7"/><feColorMatrix values="0 0 0 0 .08  0 0 0 0 .25  0 0 0 0 .38  0 0 0 .09 0"/></filter>
<pattern id="dots" width="6" height="6" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="1.2" fill="{NAVY}" fill-opacity=".2"/></pattern>
<pattern id="rule" width="14" height="6" patternUnits="userSpaceOnUse"><circle cx="7" cy="3" r="2" fill="{ORANGE}"/></pattern>
<clipPath id="plate"><rect x="2" y="2" width="{W - 4}" height="{h - 4}" rx="18"/></clipPath>
<style>{CSS}</style>
</defs>
<g clip-path="url(#plate)">
<rect width="{W}" height="{h}" fill="{PAPER_HI}"/>
<rect width="{W}" height="{h}" filter="url(#grain)"/>
<rect x="0" y="0" width="{W}" height="6" fill="url(#rule)"/>
</g>
<rect x="2" y="2" width="{W - 4}" height="{h - 4}" rx="18" fill="none" stroke="{NAVY}" stroke-width="2.5"/>
{text(DISPLAY, title, 34, 62, 32, ORANGE, cls="reg", style="opacity:.42;transform:translate(-1.9px,1.4px)")}
{text(DISPLAY, title, 34, 62, 32, NAVY)}
{text(SERIF, sub, 34, 90, 17, INK2)}
{body}
</svg>
"""
    with open(os.path.join(OUT, name), "w") as f:
        f.write(svg)


def raw(name):
    return [json.loads(l) for l in open(os.path.join(RES, "raw", name + ".jsonl"))]


def gridline(x1, y1, x2, y2):
    return f'<path d="M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}" stroke="{RULE}" stroke-width="2" stroke-dasharray="1 6" stroke-linecap="round"/>'


# 1. Latency: share of the 912 clues answered within t seconds, for each model and the policy.
J = {r["i"]: r for r in raw("full-jev")}
G = {r["i"]: r for r in raw("full-google_gemini-3.1-flash-lite")}
_, pol = policy(J, G)
X0, X1, Y0, Y1 = 92, W - 48, 400, 128  # plot box: x 0..1 s, y 0..100%
px = lambda s: X0 + min(s, 1.0) * (X1 - X0)
py = lambda f: Y0 - f * (Y0 - Y1)
b = []
for k in range(6):
    s = k / 5
    b.append(gridline(px(s), Y1 - 6, px(s), Y0))
    b.append(text(MONO, f"{s:.1f} s", px(s), Y0 + 26, 14, INK2, "middle"))
for f in (0, .25, .5, .75, 1):
    b.append(gridline(X0, py(f), X1, py(f)))
    b.append(text(MONO, f"{f:.0%}", X0 - 12, py(f) + 5, 14, INK2, "end"))
b.append(f'<path d="M{X0} {Y0} H{X1}" stroke="{NAVY}" stroke-width="2.5"/>')
b.append(text(SERIF, "seconds per answer", (X0 + X1) / 2, Y0 + 52, 15, INK2, "middle"))
series = ((sorted(r["secs"] for r in G.values()), TEAL_INK, 3.5, .5),
          (sorted(r["secs"] for r in J.values()), ORANGE, 3.5, .2),
          (sorted(pol), NAVY, 5, .8))
for xs, color, width, d0 in series:
    pts = [f"M{px(0):.1f} {py(0):.1f}", f"H{px(xs[0]):.1f}"]
    for k, s in enumerate(xs):
        if s > 1.0:
            break
        pts.append(f"V{py((k + 1) / len(xs)):.1f}H{px(xs[k + 1] if k + 1 < len(xs) else s):.1f}")
    b.append(f'<path d="{"".join(pts)}" pathLength="1" class="draw" style="{delay(d0)}" fill="none" stroke="{color}" '
             f'stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>')
jp50, gp50 = S["full_912"]["jev"]["p50"], S["full_912"]["gemini"]["p50"]
b.append(text(LABEL, "Jev alone", px(.12), py(.89), 18, ORANGE_INK, cls="fade", style=delay(1.4)))
b.append(text(MONO, f"median {jp50:.3f} s", px(.12) + 92, py(.89), 14, ORANGE_INK, cls="fade", style=delay(1.4)))
b.append(text(LABEL, "Jev, then Gemini if unsure or slow", px(.56), py(.85), 18, NAVY, cls="fade", style=delay(1.8)))
b.append(text(MONO, f"median {S['policy_jev_then_gemini']['p50']:.3f} s, 97.0% right", px(.56), py(.85) + 22, 14, NAVY,
              cls="fade", style=delay(1.8)))
b.append(text(LABEL, "Gemini alone", px(gp50) + 18, py(.36), 18, TEAL_INK, cls="fade", style=delay(1.6)))
b.append(text(MONO, f"median {gp50:.3f} s", px(gp50) + 18, py(.36) + 22, 14, TEAL_INK, cls="fade", style=delay(1.6)))
chart("latency-cdf.svg", 480, "How long each answer takes", "All 912 clues, one API call at a time. Further left is faster.",
      "\n".join(b), "Share of clues answered within each time. Jev alone: median 0.062 s. Gemini alone: median 0.336 s. "
      "Jev, then Gemini when Jev is unsure or slow: median 0.064 s with a longer tail, 97.0% right.")

# 2. Bake-off: accuracy and median latency on the same 100 clues, as two panels with their own scales.
names = {"jev": "Jev", "google_gemini-3.1-flash-lite": "Gemini 3.1 Flash Lite", "anthropic_claude-haiku-5.5": "Claude Haiku 5.5",
         "mistralai_mistral-small-2603": "Mistral Small 2603", "openai_gpt-oss-120b": "gpt-oss-120b"}
bk = S["bakeoff_100"]
colors = {"jev": ORANGE, "google_gemini-3.1-flash-lite": TEAL}
LX, A0, A1, L0, L1, top = 34, 260, 560, 620, 890, 150
b = [text(LABEL, "accuracy", A0, top - 18, 16, INK2), text(LABEL, "median latency", L0, top - 18, 16, INK2)]
for x0, x1, ticks, fmt in ((A0, A1, (0, .5, 1), "{:.0%}"), (L0, L1, (0, .3, .6), "{:.1f} s")):
    for t in ticks:
        x = x0 + t / ticks[-1] * (x1 - x0)
        b.append(gridline(x, top - 4, x, top + 5 * 46 - 6))
        b.append(text(MONO, fmt.format(t), x, top + 5 * 46 + 18, 13, INK2, "middle"))
for k, m in enumerate(names):
    y = top + k * 46
    c = colors.get(m, TEAL40)
    b.append(text(LABEL, names[m], LX, y + 23, 17, NAVY))
    for x0, x1, v, vmax, label in ((A0, A1, bk[m]["accuracy"], 1.0, f"{bk[m]['accuracy']:.0%}"),
                                   (L0, L1, bk[m]["p50"], .6, f"{bk[m]['p50']:.3f} s")):
        w = (x1 - x0) * v / vmax
        b.append(f'<g class="gx" style="{delay(.15 + k * .08)}"><rect x="{x0}" y="{y + 4}" width="{w:.1f}" height="26" rx="6" '
                 f'fill="{c}" stroke="{NAVY}" stroke-width="2"/><rect x="{x0}" y="{y + 4}" width="{w:.1f}" height="26" rx="6" fill="url(#dots)"/></g>')
        b.append(text(MONO, label, x0 + w + 10, y + 23, 14, NAVY, cls="fade", style=delay(.9 + k * .08)))
chart("bakeoff.svg", 420, "Picking the backup", "The same 100 clues, one call at a time.", "\n".join(b),
      "Accuracy and median latency on 100 clues. Jev 97%, 0.062 s. Gemini 3.1 Flash Lite 97%, 0.388 s. Claude Haiku 5.5 92%, "
      "0.579 s. Mistral Small 2603 89%, 0.410 s. gpt-oss-120b 78%, 0.312 s.")

# 3. Calibration: Jev's accuracy by its own confidence, on both question sets.
sets = (("Open Trivia DB, 1,000 questions", S["opentdb_jev"]["confidence_buckets"], TEAL40),
        ("Jeopardy-style clues, 912", S["full_912"]["jev_confidence_buckets"], NAVY))
X0, X1, Y0, Y1 = 92, W - 40, 410, 150
slot = (X1 - X0) / len(sets[0][1])
b = []
for f in (0, .5, 1):
    b.append(gridline(X0, Y0 - f * (Y0 - Y1), X1, Y0 - f * (Y0 - Y1)))
    b.append(text(MONO, f"{f:.0%}", X0 - 12, Y0 - f * (Y0 - Y1) + 5, 14, INK2, "end"))
for k, (label, _, c) in enumerate(sets):  # legend
    lx = X1 - 560 + k * 300
    b.append(f'<rect x="{lx}" y="112" width="16" height="16" rx="4" fill="{c}" stroke="{NAVY}" stroke-width="2"/>')
    b.append(text(LABEL, label, lx + 24, 126, 15, NAVY))
for i in range(len(sets[0][1])):
    cx = X0 + slot * (i + .5)
    lo, hi = sets[0][1][i]["from"], sets[0][1][i]["to"]
    b.append(text(MONO, f"{lo:.1f}-{hi:.1f}", cx, Y0 + 26, 14, NAVY, "middle"))
    b.append(text(SERIF, f"n={sets[0][1][i]['n']} / {sets[1][1][i]['n']}", cx, Y0 + 46, 13, INK2, "middle"))
    for k, (_, buckets, c) in enumerate(sets):
        v = buckets[i]["accuracy"]
        bw, x = 38, cx + (k - 1) * 42 + 2
        hpx = v * (Y0 - Y1)
        hi_ = v >= .95 and k == 1
        b.append(f'<g class="gy" style="{delay(.15 + i * .09 + k * .05)}"><rect x="{x:.1f}" y="{Y0 - hpx:.1f}" width="{bw}" height="{hpx:.1f}" '
                 f'rx="6" fill="{ORANGE if hi_ else c}" stroke="{NAVY}" stroke-width="2"/><rect x="{x:.1f}" y="{Y0 - hpx:.1f}" '
                 f'width="{bw}" height="{hpx:.1f}" rx="6" fill="url(#dots)"/></g>')
        pct = f"{v * 100:.1f}%" if v >= .99 else f"{v:.0%}"
        b.append(text(MONO, pct, x + bw / 2, Y0 - hpx - 8, 11.5 if v >= .99 else 13, NAVY, "middle", cls="fade", style=delay(1 + i * .09)))
b.append(f'<path d="M{X0} {Y0} H{X1}" stroke="{NAVY}" stroke-width="3"/>')
b.append(text(SERIF, "Jev's own confidence", (X0 + X1) / 2, Y0 + 72, 15, INK2, "middle"))
chart("calibration.svg", 500, "When Jev says it's sure, it is", "Accuracy grouped by the confidence Jev reports with each pick.",
      "\n".join(b), "Jev's accuracy by its confidence. Open Trivia DB: 38%, 62%, 69%, 76%, 88%, 99%. Jeopardy-style clues: 48%, 67%, "
      "85%, 85%, 97%, 99.5%, from the lowest bucket (0-0.3) to the highest (0.9-1.0).")

# 4. Phone: median seconds per stage, run 1 against run 2, on one scale.
stages = (("cap_s", "screenshot", INK2), ("locate_s", "find boxes", TEAL_INK), ("ocr_s", "OCR", NAVY),
          ("answer_s", "answer", ORANGE_INK), ("tap_s", "tap", BROWN))
runs = (("Run 1", "tesseract CLI, boxes found on every screen", S["phone_run1"]),
        ("Run 2", "cached boxes, in-process tesseract, Gemini asked on every screen", S["phone_fast"]))
X0, X1, scale = 34, 760, 2.2
b = []
for r, (name, how, run) in enumerate(runs):
    y = 150 + r * 118
    b.append(text(LABEL, name, X0, y, 21, NAVY))
    b.append(text(SERIF, how, X0 + 70, y, 15, INK2))
    b.append(text(DISPLAY, f"{run['pipeline_s']['p50']:.2f} s", W - 34, y + 46, 40, ORANGE_INK, "end", cls="fade",
                  style=delay(1.2 + r * .3)))
    x, total = X0, sum(run["stages_p50"][k_] for k_, _, _ in stages) / scale * (X1 - X0)
    b.append(f'<clipPath id="bar{r}"><rect x="{X0}" y="{y + 14}" width="{total:.1f}" height="52" rx="10"/></clipPath><g clip-path="url(#bar{r})">')
    for k, (key, label, c) in enumerate(stages):
        w = run["stages_p50"][key] / scale * (X1 - X0)
        seg = (f'<g class="gx" style="{delay(.2 + r * .3 + k * .14)}"><rect x="{x:.1f}" y="{y + 14}" width="{w:.1f}" height="52" fill="{c}"/>')
        if w > 64:
            seg += text(MONO, label, x + w / 2, y + 45, 13, PAPER_HI, "middle")
        b.append(seg + "</g>")
        b.append(f'<path d="M{x + w:.1f} {y + 14} V{y + 66}" stroke="{PAPER_HI}" stroke-width="2"/>')
        x += w
    b.append("</g>")
    b.append(f'<rect x="{X0}" y="{y + 14}" width="{x - X0:.1f}" height="52" rx="10" fill="none" stroke="{NAVY}" stroke-width="2.5"/>')
lx = X0
for _, label, c in stages:  # legend
    b.append(f'<rect x="{lx}" y="392" width="16" height="16" rx="4" fill="{c}"/>')
    b.append(text(SERIF, label, lx + 24, 405, 15, NAVY))
    lx += 46 + SERIF.width(label, 15) + 16
b.append(text(SERIF, "Median of each stage over 912 screens, both bars on one scale; the big number is the whole pipeline's median.",
              X0, 440, 14, INK2))
chart("phone-stages.svg", 470, "Screenshot to tap on a phone", "Pixel 4a 5G running the whole loop in Termux.", "\n".join(b),
      "Median time per stage. Run 1: screenshot 0.35 s, find boxes 0.55 s, OCR 0.83 s, answer 0.24 s, tap 0.07 s; whole pipeline "
      "median 2.10 s. Run 2: screenshot 0.34 s, find boxes 0.015 s, OCR 0.20 s, answer 0.24 s, tap 0.07 s; median 0.91 s.")

# 5. Flow: the README's steps in the page's flow style, with questions travelling the two routes.
Y = 200
main = f"M94 {Y} H866"
slow = f"M94 {Y} H500 C500 {Y + 92} 540 {Y + 112} 620 {Y + 112} H760 C820 {Y + 112} 871 {Y + 80} 871 {Y + 44}"
b = [f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
     f'<path d="M0 0L10 5L0 10z" fill="{NAVY}"/></marker><path id="r1" d="{main}"/><path id="r2" d="{slow}"/></defs>',
     f'<path d="M160 {Y} H254" stroke="{NAVY}" stroke-width="3" marker-end="url(#ah)"/>',
     f'<path d="M400 {Y} H448" stroke="{NAVY}" stroke-width="3" marker-end="url(#ah)"/>',
     f'<path d="M546 {Y} H800" stroke="{NAVY}" stroke-width="3" marker-end="url(#ah)"/>',
     f'<path d="M500 {Y + 48} C500 {Y + 96} 540 {Y + 112} 614 {Y + 112}" stroke="{ORANGE}" stroke-width="3" stroke-dasharray="2 9" '
     f'stroke-linecap="round" fill="none" marker-end="url(#ah)"/>',
     f'<path d="M760 {Y + 112} C820 {Y + 112} 871 {Y + 80} 871 {Y + 50}" stroke="{ORANGE}" stroke-width="3" stroke-dasharray="2 9" '
     f'stroke-linecap="round" fill="none" marker-end="url(#ah)"/>',
     text(SERIF, "screenshot", 207, Y - 14, 14, NAVY, "middle"),
     text(SERIF, "confidence 0.8+ and under 0.5 s", 673, Y - 16, 15, NAVY, "middle"),
     text(SERIF, "unsure or slow", 604, Y + 142, 16, ORANGE_INK, "end"),
     f'<rect x="24" y="{Y - 42}" width="136" height="84" rx="14" fill="{PAPER_HI}" stroke="{NAVY}" stroke-width="3"/>',
     text(LABEL, "phone screen", 92, Y - 4, 18, NAVY, "middle"), text(MONO, "1080 x 2340", 92, Y + 20, 13, INK2, "middle"),
     f'<rect x="258" y="{Y - 42}" width="142" height="84" rx="14" fill="{PAPER_HI}" stroke="{NAVY}" stroke-width="3"/>',
     text(LABEL, "find boxes", 329, Y - 4, 18, NAVY, "middle"), text(MONO, "+ OCR", 329, Y + 20, 13, INK2, "middle"),
     f'<circle cx="500" cy="{Y}" r="46" fill="{ORANGE_INK}" stroke="{NAVY}" stroke-width="3"/>',
     text(DISPLAY, "Jev", 500, Y + 1, 22, PAPER_HI, "middle"), text(MONO, "~60 ms", 500, Y + 22, 12, PAPER_HI, "middle"),
     f'<rect x="620" y="{Y + 77}" width="140" height="70" rx="14" fill="{TEAL_INK}" stroke="{NAVY}" stroke-width="3"/>',
     text(DISPLAY, "Gemini", 690, Y + 109, 20, PAPER_HI, "middle"),
     text(MONO, "Flash Lite ~340 ms", 690, Y + 130, 11, PAPER_HI, "middle"),
     f'<rect x="806" y="{Y - 44}" width="130" height="88" rx="14" fill="{NAVY}"/>',
     text(DISPLAY, "tap answer", 871, Y + 1, 19, PAPER_HI, "middle"), text(MONO, "chosen box", 871, Y + 23, 12, PAPER_HI, "middle")]
# Questions travel the routes: four quick ones straight through, then one the long way round. No motion without SMIL.
cycle = 6.0
dots = []
for k, (route, start, dur) in enumerate((("r1", 0, 1.6), ("r1", 1.1, 1.6), ("r1", 2.2, 1.6), ("r2", 3.0, 2.6), ("r1", 4.3, 1.6))):
    end = (start + dur) / cycle
    dots.append(f'<circle r="8" fill="{ORANGE}" stroke="{NAVY}" stroke-width="2.5" opacity="0">'
             f'<animateMotion dur="{cycle}s" repeatCount="indefinite" keyPoints="0;0;1;1" keyTimes="0;{start / cycle:.3f};{end:.3f};1" '
             f'calcMode="spline" keySplines="0 0 1 1;.45 0 .25 1;0 0 1 1"><mpath href="#{route}"/></animateMotion>'
             f'<animate attributeName="opacity" dur="{cycle}s" repeatCount="indefinite" values="0;0;1;1;0;0" '
             f'keyTimes="0;{start / cycle:.3f};{start / cycle + .02:.3f};{end - .02:.3f};{end:.3f};1"/></circle>')
b[1:1] = dots  # drawn under the boxes, so a question slips into each step and out again
chart("flow.svg", 390, "Escalate the unsure ones, and the slow ones",
      "Jev answers first. Gemini takes the questions Jev is unsure of or slow on.", "\n".join(b),
      "Phone screen, screenshot, find boxes and OCR, then Jev (about 60 ms). If Jev's confidence is 0.8 or more and it answered "
      "in under 0.5 s, tap its answer; if it is unsure or slow, ask Gemini 3.1 Flash Lite (about 340 ms) and tap that answer.")
print("charts written to", OUT)
