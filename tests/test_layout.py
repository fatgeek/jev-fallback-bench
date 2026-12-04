"""Offline checks for issue #1: a frame with no layout gets one retry, is kept for inspection, and never spoils the
cached layout. Frames are drawn here; no phone or tesseract needed. Run: python3 -I tests/test_layout.py"""
import os, sys, tempfile
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["TRIVIA_OUT"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(ROOT, "src"))
import phone_loop as pl


def frame(answers=4):
    """A screen like screen_ocr.py draws: light-blue clue box, dark-blue answer boxes."""
    img = Image.new("RGBA", (1080, 2340), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 260, 1020, 1240), 40, fill=(0xbf, 0xe3, 0xff))
    for k in range(answers):
        d.rounded_rectangle((60, 1330 + k * 230, 1020, 1530 + k * 230), 40, fill=(0x0b, 0x1e, 0x6b))
    return img


BLACK, GOOD, PARTIAL = Image.new("RGBA", (1080, 2340), (0, 0, 0, 255)), frame(), frame(2)
queue = []
pl.screencap = lambda: (0.01, b"png")
pl.decode = lambda data: queue.pop(0)
pl.RETRY_S = 0

# A frame caught before the viewer drew: retried once, the second frame is used, the bad one is handed back.
queue[:] = [BLACK, GOOD]
m, img, boxes, err, bad = pl.grab_with_retry()
assert err is None and len(boxes[1]) == 4 and img is GOOD and bad is BLACK, (err, boxes)
assert m["retry"] and m["first_error"].startswith("layout not found"), m

# Both attempts bad: still an error, recorded as retried.
queue[:] = [BLACK, BLACK]
m, img, boxes, err, bad = pl.grab_with_retry()
assert err and m["retry"] and bad is BLACK, (err, m)

# A good frame needs no retry.
queue[:] = [GOOD]
m, img, boxes, err, bad = pl.grab_with_retry()
assert err is None and bad is None and "retry" not in m

# The cached layout survives a bad frame, so the next good frame takes the fast path (screen 835 after 834).
pl._boxes = None
good = pl.locate(GOOD)
assert pl.locate(BLACK) is None and pl._boxes is good
assert pl.locate(GOOD) is good

# A partial layout is never cached.
pl._boxes = None
assert len(pl.locate(PARTIAL)[1]) == 2 and pl._boxes is None
print("ok: missed layouts are retried, kept, and never cached")
