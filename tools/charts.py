"""Draw the README charts from results/raw and results/summary.json. Needs matplotlib.
Run: python3 tools/charts.py   (writes results/charts/*.svg)"""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from summarize import policy

HERE = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(HERE, "..", "results")
OUT = os.path.join(RES, "charts")
S = json.load(open(os.path.join(RES, "summary.json")))
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"  # categorical slots 1-3 (validated together, light surface)
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 11, "text.color": TEXT, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
                     "ytick.color": TEXT2, "axes.edgecolor": GRID, "axes.spines.top": False,
                     "axes.spines.right": False, "svg.fonttype": "none"})


def raw(name):
    return [json.loads(l) for l in open(os.path.join(RES, "raw", name + ".jsonl"))]


def grid(ax, axis="y"):
    ax.grid(axis=axis, color=GRID, lw=1); ax.set_axisbelow(True)


def save(fig, name):
    fig.tight_layout(); fig.savefig(os.path.join(OUT, name), facecolor="white"); plt.close(fig)


# 1. Latency CDF on all 912 clues: Jev alone, Gemini alone, and the Jev-then-Gemini policy (re-derived via summarize.policy)
J = {r["i"]: r for r in raw("full-jev")}
G = {r["i"]: r for r in raw("full-google_gemini-3.1-flash-lite")}
_, pol = policy(J, G)
fig, ax = plt.subplots(figsize=(8, 4.2))
for xs, color, label in ((sorted(r["secs"] for r in J.values()), BLUE, "Jev alone"),
                         (sorted(pol), AQUA, "Jev, then Gemini if unsure or slow"),
                         (sorted(r["secs"] for r in G.values()), ORANGE, "Gemini 3.1 Flash Lite alone")):
    ys = [(k + 1) / len(xs) for k in range(len(xs))]
    ax.step(xs, ys, where="post", color=color, lw=2, label=label)
ax.set_xlim(0, 1.0); ax.set_ylim(0, 1.01)
ax.set_xlabel("seconds per answer (API round trip)"); ax.set_ylabel("share of clues answered")
ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
ax.legend(frameon=False, loc="lower right"); grid(ax, "both")
ax.set_title("Latency on 912 clues", loc="left", fontsize=13)
save(fig, "latency-cdf.svg")

# 2. Bake-off: accuracy and median latency as two panels (different scales, never one dual axis)
names = {"jev": "Jev", "google_gemini-3.1-flash-lite": "Gemini 3.1 Flash Lite", "anthropic_claude-haiku-5.5": "Claude Haiku 5.5",
         "mistralai_mistral-small-2603": "Mistral Small 2603", "openai_gpt-oss-120b": "gpt-oss-120b"}
b = S["bakeoff_100"]; order = list(names)[::-1]
fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
y = range(len(order))
a1.barh(y, [b[m]["accuracy"] * 100 for m in order], color=BLUE, height=0.6)
a2.barh(y, [b[m]["p50"] for m in order], color=BLUE, height=0.6)
for k, m in enumerate(order):
    a1.text(b[m]["accuracy"] * 100 + 1, k, f"{b[m]['accuracy']:.0%}", va="center", color=TEXT)
    a2.text(b[m]["p50"] + 0.01, k, f"{b[m]['p50']:.3f} s", va="center", color=TEXT)
a1.set_yticks(list(y), [names[m] for m in order]); a1.set_xlim(0, 112); a1.set_xlabel("accuracy, %")
a2.set_xlim(0, 0.72); a2.set_xlabel("median latency, s")
for a in (a1, a2): grid(a, "x")
fig.suptitle("Same 100 clues, one call at a time", x=0.02, ha="left", fontsize=13)
save(fig, "bakeoff.svg")

# 3. Calibration: accuracy by Jev confidence bucket, both question sets
fig, ax = plt.subplots(figsize=(8, 3.8))
sets = (("Open Trivia DB (1,000)", S["opentdb_jev"]["confidence_buckets"], BLUE),
        ("Jeopardy-style clues (912)", S["full_912"]["jev_confidence_buckets"], ORANGE))
w = 0.38
for k, (label, bk, color) in enumerate(sets):
    xs = [n + (k - 0.5) * (w + 0.02) for n in range(len(bk))]
    ax.bar(xs, [x["accuracy"] * 100 for x in bk], width=w, color=color, label=label)
    for x, v in zip(xs, bk):
        ax.text(x, v["accuracy"] * 100 + 1.5, f"n={v['n']}", ha="center", fontsize=8, color=TEXT2)
ax.set_xticks(range(len(sets[0][1])), [f"{x['from']:.1f}–{x['to']:.1f}" for x in sets[0][1]])
ax.set_xlabel("Jev's own confidence"); ax.set_ylabel("accuracy, %"); ax.set_ylim(0, 108)
ax.legend(frameon=False, loc="upper left"); grid(ax)
ax.set_title("Jev's confidence tracks its accuracy", loc="left", fontsize=13)
save(fig, "calibration.svg")

# 4. Phone loop: median time per stage, run 1 vs the run with all speed-ups (both 912 screens)
labels = {"cap_s": "screenshot", "locate_s": "find boxes", "ocr_s": "OCR", "answer_s": "answer (Jev/Gemini)", "tap_s": "tap"}
ks = list(labels)[::-1]
runs = [("run 1: tesseract CLI, find boxes every time", S["phone_run1"], BLUE)]
if "phone_fast" in S:
    runs.append(("with speed-ups: cached boxes, in-process tesseract", S["phone_fast"], ORANGE))
fig, ax = plt.subplots(figsize=(8, 3.8))
h = 0.38
for k, (label, run, color) in enumerate(runs):
    ys = [n + (0.5 - k) * (h + 0.02) for n in range(len(ks))]
    vals = [run["stages_p50"][s_] for s_ in ks]
    ax.barh(ys, vals, height=h, color=color, label=f"{label} (p50 {run['pipeline_s']['p50']:.2f} s)")
    for y, v in zip(ys, vals):
        ax.text(v + 0.01, y, f"{v:.2f} s", va="center", fontsize=9, color=TEXT)
ax.set_yticks(range(len(ks)), [labels[k] for k in ks]); ax.set_xlim(0, 1.0); ax.set_xlabel("median seconds per stage")
ax.legend(frameon=False, loc="lower right", fontsize=9); grid(ax, "x")
ax.set_title("On the phone: where screenshot-to-tap time goes", loc="left", fontsize=13)
save(fig, "phone-stages.svg")
print("charts written to", OUT)
