"""Render each clue as a phone screen (1080x2340, a Pixel 4a 5G), OCR it locally with tesseract, then answer it with
the Jev + Gemini flow from trivia_flow.py. Rendering and OCR run locally with no API calls; only the answer step
calls Jev/OpenRouter (cents for ~900 clues).
Env: TRIVIA_QFILE, TRIVIA_OUT as in trivia_flow.py; ROBOTO_FONT (path to Roboto-Medium.ttf) if not at the Debian path.
Run with python3 -I from anywhere:
  screen_ocr.py render [N]           draw images (first N clues, default all) into $TRIVIA_OUT/images/
  screen_ocr.py ocr [WORKERS]        OCR every image (default 8 workers) -> $TRIVIA_OUT/ocr.jsonl
  screen_ocr.py flow [BACKUP]        answer the OCR text -> $TRIVIA_OUT/ocr-flow.jsonl + summary"""
import difflib, json, os, re, statistics, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont, ImageOps

QFILE = os.environ["TRIVIA_QFILE"]
OUT = os.environ.get("TRIVIA_OUT", "out")
IMG = f"{OUT}/images"
FONT = os.environ.get("ROBOTO_FONT", "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/Roboto-Medium.ttf")
W, H = 1080, 2340  # Pixel 4a 5G portrait
BG, Q_BG, Q_FG, A_BG, A_FG = "#0a1440", "#bfe3ff", "#000000", "#0b1e6b", "#bfe3ff"
# Fixed layout, shared by render and OCR (phone_loop.py finds the boxes from the screenshot instead).
Q_BOX = (60, 260, 1020, 1240)
A_BOXES = [(60, 1330 + k * 230, 1020, 1330 + k * 230 + 200) for k in range(4)]
QS = [json.loads(l) for l in open(QFILE) if l.strip()]


def wrap(draw, text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= width or not line:
            line = trial
        else:
            lines.append(line); line = word
    return lines + [line]


def draw_text(draw, box, text, fill, size, min_size=28):
    """Centre wrapped text in box, shrinking the font until it fits."""
    x0, y0, x1, y1 = box
    pad = 40
    while True:
        font = ImageFont.truetype(FONT, size)
        lines = wrap(draw, text, font, x1 - x0 - 2 * pad)
        lh = int(size * 1.25)
        if len(lines) * lh <= y1 - y0 - 2 * pad or size <= min_size:
            break
        size -= 4
    y = y0 + (y1 - y0 - len(lines) * lh) // 2
    for ln in lines:
        draw.text(((x0 + x1) / 2, y), ln, font=font, fill=fill, anchor="ma")
        y += lh


def render(i):
    q = QS[i]
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(Q_BOX, 32, fill=Q_BG)
    draw_text(d, Q_BOX, q["question"], Q_FG, 64)
    for box, choice in zip(A_BOXES, q["choices"]):
        d.rounded_rectangle(box, 28, fill=A_BG)
        draw_text(d, box, choice, A_FG, 56)
    img.save(f"{IMG}/{i:04d}.png")


def tesseract(img):
    buf = BytesIO(); img.save(buf, "PNG")
    r = subprocess.run(["tesseract", "stdin", "stdout", "--psm", "6", "-l", "eng"],
                       input=buf.getvalue(), capture_output=True, check=True,
                       env={**os.environ, "OMP_THREAD_LIMIT": "1"})  # one thread each; we parallelise per image
    return " ".join(r.stdout.decode().split())


def inset(b, m=36):  # skip the rounded corners, which tesseract reads as junk characters
    return (b[0] + m, b[1] + m // 2, b[2] - m, b[3] - m // 2)


def ocr(i):
    t0 = time.monotonic()
    img = Image.open(f"{IMG}/{i:04d}.png").convert("L")
    q_text = tesseract(img.crop(inset(Q_BOX)))
    choices = [tesseract(ImageOps.invert(img.crop(inset(b)))) for b in A_BOXES]  # light-on-dark -> dark-on-light
    return {"i": i, "secs": round(time.monotonic() - t0, 3), "question": q_text, "choices": choices}


def norm(s):
    return re.sub(r"\W+", " ", s).strip().lower()


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def pct(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * p))]


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "render":
        os.makedirs(IMG, exist_ok=True)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else len(QS)
        if not 0 < n <= len(QS):
            sys.exit(f"render: N must be 1..{len(QS)} (the questions file has {len(QS)})")
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(render, range(n)))
        print(f"rendered {n} images to {IMG}")
    elif cmd == "ocr":
        ids = sorted(int(f[:4]) for f in os.listdir(IMG) if f.endswith(".png"))
        t0 = time.monotonic()
        with ThreadPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 8) as ex:
            rows = list(ex.map(ocr, ids))
        wall = time.monotonic() - t0
        with open(f"{OUT}/ocr.jsonl", "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        qs = [sim(r["question"], QS[r["i"]]["question"]) for r in rows]
        cs = [sim(c, QS[r["i"]]["choices"][k]) for r in rows for k, c in enumerate(r["choices"])]
        t = [r["secs"] for r in rows]
        print(f"OCR {len(rows)} images in {wall:.1f}s wall; per image p50={statistics.median(t):.2f}s p90={pct(t,.9):.2f}s max={max(t):.2f}s")
        print(f"clue text similarity: mean={statistics.mean(qs):.3f} exact={sum(s == 1 for s in qs)}/{len(qs)} <0.9={sum(s < .9 for s in qs)}")
        print(f"choice text similarity: mean={statistics.mean(cs):.3f} exact={sum(s == 1 for s in cs)}/{len(cs)} <0.9={sum(s < .9 for s in cs)}")
    elif cmd == "flow":
        backup = sys.argv[2] if len(sys.argv) > 2 else "google/gemini-3.1-flash-lite"
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import trivia_flow as jf
        rows_in = [json.loads(l) for l in open(f"{OUT}/ocr.jsonl")]
        jf.jev(QS[0]); jf.openrouter(QS[0], backup)  # warm connections
        rows, src = [], {}
        with open(f"{OUT}/ocr-flow.jsonl", "w") as f:
            for n, r in enumerate(rows_in, 1):
                # Jev's choice criteria are a dict, so blank or duplicate OCR choices get a position suffix.
                choices = [c or f"(blank {k})" for k, c in enumerate(r["choices"])]
                choices = [c if choices.index(c) == k else f"{c} ({k})" for k, c in enumerate(choices)]
                t0 = time.monotonic()
                idx, s = jf.answer({"question": r["question"], "choices": choices}, backup)
                row = {"i": r["i"], "pick": idx, "source": s, "ok": idx == QS[r["i"]]["correct_index"],
                       "answer_secs": round(time.monotonic() - t0, 3), "ocr_secs": r["secs"]}
                row["total_secs"] = round(row["answer_secs"] + row["ocr_secs"], 3)
                rows.append(row); f.write(json.dumps(row) + "\n")
                src[s] = src.get(s, 0) + 1
                if n % 100 == 0: print(f"  {n}/{len(rows_in)}", flush=True)
        for key in ("answer_secs", "total_secs"):
            t = [r[key] for r in rows]
            print(f"{key:12} p50={statistics.median(t):.3f}s p90={pct(t,.9):.3f}s p99={pct(t,.99):.3f}s max={max(t):.3f}s")
        print(f"accuracy from OCR text: {sum(r['ok'] for r in rows)/len(rows):.3f} (n={len(rows)})  answered by: {src}")
