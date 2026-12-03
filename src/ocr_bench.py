"""Where does OCR time go? Times tesseract variants on the first N rendered clue images.
Run: python3 -I ocrbench.py IMAGE_DIR [N]   (works on a PC or in Termux; needs TRIVIA_QFILE for reference text)"""
import io, os, statistics, subprocess, sys, time
from PIL import Image, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from screen_ocr import Q_BOX, A_BOXES, QS, sim, inset

d, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20
tessdata = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split('"')[1]
print("eng.traineddata", os.path.getsize(os.path.join(tessdata, "eng.traineddata")) // 1000, "kB in", tessdata)


def tess(img, *extra):
    buf = io.BytesIO(); img.save(buf, "PNG")
    t = time.monotonic()
    r = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", *extra], input=buf.getvalue(), capture_output=True,
                       env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    return time.monotonic() - t, " ".join(r.stdout.decode().split())


tiny = Image.new("L", (40, 40), 255)
variants = {
    "startup only (blank 40px)": lambda g, i: tess(tiny, "--psm", "6"),
    "clue full-res psm6": lambda g, i: tess(g.crop(inset(Q_BOX)), "--psm", "6"),
    "clue half-res psm6": lambda g, i: tess(g.crop(inset(Q_BOX)).reduce(2), "--psm", "6"),
    "clue half-res binarised": lambda g, i: tess(g.crop(inset(Q_BOX)).reduce(2).point(lambda p: 255 if p > 128 else 0), "--psm", "6"),
    "answer full-res psm6": lambda g, i: tess(ImageOps.invert(g.crop(inset(A_BOXES[0]))), "--psm", "6"),
    "answer half-res psm7": lambda g, i: tess(ImageOps.invert(g.crop(inset(A_BOXES[0]))).reduce(2), "--psm", "7"),
}
res = {k: [] for k in variants}
for i in range(n):
    g = Image.open(f"{d}/{i:04d}.png").convert("L")
    for k, f in variants.items():
        secs, text = f(g, i)
        ref = QS[i]["question"] if k.startswith("clue") else QS[i]["choices"][0] if k.startswith("answer") else ""
        res[k].append((secs, sim(text, ref) if ref else 1.0))
for k, v in res.items():
    print(f"{k:28} p50={statistics.median(s for s, _ in v):.3f}s  text match={statistics.mean(m for _, m in v):.3f}")
