"""Latency study of an on-device screen-read -> LLM -> tap loop. Shows each rendered clue image on an Android phone,
screenshots it over adb, finds the boxes by colour, OCRs locally, answers with Jev + Gemini (trivia_flow.answer),
taps the chosen box. Times every stage.
Env: ADB_CMD (default "adb"; e.g. "adb -s 127.0.0.1:<port>" inside Termux, or "adb -s <serial>" from a PC),
     PHONE_IMG_DIR (where screen_ocr.py's images were copied on the phone, default /storage/emulated/0/trivia-sim),
     TRIVIA_RAW=1 (raw screencap frames; only sensible over localhost), TRIVIA_EAGER=0 (don't ask the backup eagerly),
     TESSDATA_DIR (dir with eng.traineddata), LIBTESS (libtesseract path), plus TRIVIA_QFILE/TRIVIA_OUT and API keys.
Images are opened in the Material Files image viewer (open source, on F-Droid); set VIEWER_ACTIVITY to use another.
Run with python3 -I:
  phone_loop.py view N             open image N on the phone and save a screenshot (setup check)
  phone_loop.py sim [N]            run the pipeline on the first N images (default all)
  phone_loop.py tapbench [TAPS]    how long a tap takes to register on the phone, per tap method"""
import ctypes, io, json, os, re, socket, statistics, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
OUT = os.environ.get("TRIVIA_OUT", "out")
ADB = os.environ.get("ADB_CMD", "adb").split()
PHONE_IMG_DIR = os.environ.get("PHONE_IMG_DIR", "/storage/emulated/0/trivia-sim")
RAW = os.environ.get("TRIVIA_RAW") == "1"  # raw frames skip the phone's PNG encode; only sensible over localhost
VIEWER = os.environ.get("VIEWER_ACTIVITY", "me.zhanghai.android.files/me.zhanghai.android.files.viewer.image.ImageViewerActivity")
BACKUP = "google/gemini-3.1-flash-lite"
EAGER = os.environ.get("TRIVIA_EAGER", "1") == "1"  # ask Gemini alongside Jev every clue


def adb(*args, timeout=30, binary=False):
    r = subprocess.run(ADB + list(args), capture_output=True, timeout=timeout)
    return r.stdout if binary else r.stdout.decode(errors="replace")


def show(i):
    """Open image i in the viewer. -> seconds for am start -W to return (app reports the frame drawn)."""
    t0 = time.monotonic()
    out = adb("shell", "am", "start", "-W", "-a", "android.intent.action.VIEW", "-t", "image/png",
              "-d", f"file://{PHONE_IMG_DIR}/{i:04d}.png", "-n", VIEWER, "--activity-clear-task")
    return time.monotonic() - t0, out


def screencap():
    """-> (seconds, bytes). Bytes are PNG, or with TRIVIA_RAW=1 the raw RGBA frame with screencap's header."""
    t0 = time.monotonic()
    data = adb("exec-out", "screencap", *([] if RAW else ["-p"]), binary=True)
    return time.monotonic() - t0, data


def decode(data):
    if not RAW:
        img = Image.open(io.BytesIO(data)); img.load(); return img
    w, h = int.from_bytes(data[0:4], "little"), int.from_bytes(data[4:8], "little")
    hdr = len(data) - w * h * 4  # 12 bytes on old Android, 16 once a colour-space field was added
    assert hdr in (12, 16), f"unexpected raw screencap header size {hdr}"
    return Image.frombuffer("RGBA", (w, h), data[hdr:], "raw", "RGBA", 0, 1)


def runs(mask):
    """[(start, end)] of consecutive True entries (end exclusive)."""
    out, start = [], None
    for k, v in enumerate(mask + [False]):
        if v and start is None: start = k
        if not v and start is not None: out.append((start, k)); start = None
    return out


def near(px, rgb, tol=40):
    return abs(px[0] - rgb[0]) + abs(px[1] - rgb[1]) + abs(px[2] - rgb[2]) < tol


def find_boxes(img):
    """Locate the light-blue clue box and dark-blue answer boxes by colour, wherever the viewer drew them.
    -> (clue_box, [answer boxes]) in screenshot pixels, or None if the layout isn't found."""
    small = img.convert("RGB").resize((img.width // 4, img.height // 4), Image.NEAREST)
    px, w, h = small.load(), small.width, small.height
    q_rows = [sum(near(px[x, y], (0xbf, 0xe3, 0xff)) for x in range(w)) > w * 0.5 for y in range(h)]
    a_rows = [sum(near(px[x, y], (0x0b, 0x1e, 0x6b), 30) for x in range(w)) > w * 0.3 for y in range(h)]
    q, a = runs(q_rows), [r for r in runs(a_rows) if r[1] - r[0] >= 8]
    if not q or len(a) < 2:
        return None
    qy = (q[0][0], q[-1][1])  # text lines split the box into bands; the clue box spans all of them
    # mostly-light-blue columns, so lines of text can't split the box's width
    cols = [sum(near(px[x, y], (0xbf, 0xe3, 0xff)) for y in range(*qy)) > (qy[1] - qy[0]) * 0.5 for x in range(w)]
    qx = max(runs(cols), key=lambda r: r[1] - r[0])
    S = 4
    m = 9  # inset (in small px) past the rounded corners
    clue = (qx[0] * S + m * S, qy[0] * S + m * S // 2, qx[1] * S - m * S, qy[1] * S - m * S // 2)
    answers = [(qx[0] * S + m * S, y0 * S + 4, qx[1] * S - m * S, y1 * S - 4) for y0, y1 in a if y0 > qy[1]]
    return clue, answers


os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # before libtesseract loads; we parallelise across crops instead
TESSDATA = os.environ.get("TESSDATA_DIR")  # dir holding eng.traineddata; the 4 MB "fast" model loads and runs quicker
_tls = threading.local()


_LIB_LOCK = threading.Lock()


def _lib():
    """libtesseract with its pointer types set, or None to use the CLI. The OCR workers call this at the same
    time on the first screen, so the library is configured under a lock and published only when complete:
    a worker calling TessBaseAPICreate before its restype is c_void_p would get a truncated pointer."""
    global _LIB
    with _LIB_LOCK:
        if "_LIB" not in globals():
            lib = None
            for name in (os.environ.get("LIBTESS"), "libtesseract.so", "libtesseract.so.5"):
                if not name:
                    continue
                try:
                    lib = ctypes.CDLL(name)
                    break
                except OSError:
                    continue
            if lib:
                lib.TessBaseAPICreate.restype = ctypes.c_void_p
                lib.TessBaseAPIInit3.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
                lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
                lib.TessBaseAPISetImage.argtypes = [ctypes.c_void_p, ctypes.c_char_p] + [ctypes.c_int] * 4
                lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
                lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
                lib.TessDeleteText.argtypes = [ctypes.c_void_p]
            _LIB = lib  # publish only once fully configured
    return _LIB


def tesseract(img, psm):
    """OCR a PIL image. Uses libtesseract in-process (one model load per thread, kept), else the CLI."""
    lib = _lib()
    if not lib:
        buf = io.BytesIO(); img.save(buf, "PNG")
        cmd = ["tesseract", "stdin", "stdout", "--psm", str(psm), "-l", "eng"]
        if TESSDATA: cmd[1:1] = ["--tessdata-dir", TESSDATA]
        r = subprocess.run(cmd, input=buf.getvalue(), capture_output=True, check=True)
        return " ".join(r.stdout.decode().split())
    h = getattr(_tls, "h", None)
    if h is None:
        h = _tls.h = lib.TessBaseAPICreate()
        if lib.TessBaseAPIInit3(h, TESSDATA.encode() if TESSDATA else None, b"eng") != 0:
            raise RuntimeError("tesseract init failed")
    g = img.convert("L")
    lib.TessBaseAPISetPageSegMode(h, psm)
    lib.TessBaseAPISetImage(h, g.tobytes(), g.width, g.height, 1, g.width)
    p = lib.TessBaseAPIGetUTF8Text(h)
    text = ctypes.string_at(p).decode(errors="replace"); lib.TessDeleteText(p)
    return " ".join(text.split())


OCR_POOL = ThreadPoolExecutor(5)


def ocr(img, clue, answers):
    jobs = [OCR_POOL.submit(tesseract, img.crop(clue), 6)]  # crop before greyscale: no full-frame convert
    jobs += [OCR_POOL.submit(tesseract, ImageOps.invert(img.crop(b).convert("L")), 6) for b in answers]
    texts = [j.result() for j in jobs]
    return texts[0], texts[1:]


_boxes = None


def locate(img):
    """find_boxes, but reuse the last layout when a few edge pixels still match it (the layout is fixed)."""
    global _boxes
    if _boxes:
        clue, answers = _boxes
        px = img.getpixel
        ok = all(near(px((x, clue[1]))[:3], (0xbf, 0xe3, 0xff)) for x in (clue[0], (clue[0] + clue[2]) // 2, clue[2]))
        ok = ok and all(near(px((x, b[1]))[:3], (0x0b, 0x1e, 0x6b), 30) for b in answers for x in (b[0], b[2]))
        if ok:
            return _boxes
    found = find_boxes(img)
    if found and len(found[1]) == 4:
        _boxes = found  # only a complete layout is reused, and a bad frame never clears the good one (issue #1)
    return found


RETRY_S = 0.15  # wait before the one retry when a frame shows no layout


def grab():
    """Screenshot and find the boxes. -> (timings, image, boxes, error or None)."""
    m = {}
    m["cap_s"], data = screencap()
    m["cap_bytes"] = len(data)
    t = time.monotonic()
    try:
        img = decode(data)
        boxes, err = locate(img), None
    except Exception as e:
        img, boxes, err = None, None, f"decode: {e}"
    m["locate_s"] = time.monotonic() - t
    if not err and (not boxes or len(boxes[1]) != 4):
        err = f"layout not found ({0 if not boxes else len(boxes[1])} answer boxes)"
    return m, img, boxes, err


def grab_with_retry():
    """grab(), and once more after RETRY_S if the layout wasn't found: the viewer can still be drawing (issue #1).
    -> (row fields, image, boxes, error or None, the failed first frame or None). cap_s and locate_s are the last
    attempt's; a retry adds retry=True, first_error, first_cap_s and first_locate_s."""
    m, img, boxes, err = grab()
    if not err:
        return m, img, boxes, None, None
    first = {"retry": True, "first_error": err, "first_cap_s": m["cap_s"], "first_locate_s": m["locate_s"]}
    bad = img
    time.sleep(RETRY_S)
    m, img, boxes, err = grab()
    return {**m, **first}, img, boxes, err, bad


def tap(x, y):
    t0 = time.monotonic()
    adb("shell", "input", "tap", str(int(x)), str(int(y)))
    return time.monotonic() - t0


def pct(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * p))]


def stats(name, xs):
    print(f"{name:20} p50={statistics.median(xs):.3f}s p90={pct(xs,.9):.3f}s p99={pct(xs,.99):.3f}s "
          f"max={max(xs):.3f}s mean={statistics.mean(xs):.3f}s")


def sim(n):
    import trivia_flow as jf
    from screen_ocr import QS, sim as textsim
    if not 0 < n <= len(QS):  # check before any paid call or phone work
        sys.exit(f"sim: N must be 1..{len(QS)} (the questions file has {len(QS)})")
    jf.jev(QS[0]); jf.openrouter(QS[0], BACKUP)  # warm both connections
    rows = []
    path = f"{OUT}/phone-sim.jsonl"
    with open(path, "w") as f:
        for i in range(n):
            r = {"i": i, "eager": EAGER}  # eager = Gemini asked on every clue, not only unsure/slow ones
            t_all = time.monotonic()
            r["show_s"], _ = show(i)
            time.sleep(0.3)  # viewer fade-in; excluded from the pipeline time below
            t_pipe = time.monotonic()  # pipeline time includes any retry
            m, img, boxes, err, bad = grab_with_retry()
            r.update(m)
            def keep_bad():  # the frame that had no layout, for looking at later; saved outside the timed part
                if bad is not None:
                    bad.convert("RGB").save(f"{OUT}/layout-miss-{i:04d}.png")
            if err:
                r["error"] = err
                rows.append(r); f.write(json.dumps(r) + "\n"); keep_bad(); continue
            clue_box, ans_boxes = boxes
            t = time.monotonic()
            q_text, choices = ocr(img, clue_box, ans_boxes)
            r["ocr_s"] = time.monotonic() - t
            r["ocr_sim_clue"] = round(textsim(q_text, QS[i]["question"]), 3)
            r["ocr_sim_choices"] = round(statistics.mean(textsim(c, QS[i]["choices"][k]) for k, c in enumerate(choices)), 3)
            choices = [c or f"(blank {k})" for k, c in enumerate(choices)]
            choices = [c if choices.index(c) == k else f"{c} ({k})" for k, c in enumerate(choices)]
            t = time.monotonic()
            idx, r["source"] = jf.answer({"question": q_text, "choices": choices}, BACKUP, eager=EAGER)
            r["answer_s"] = time.monotonic() - t
            r["ok"] = idx == QS[i]["correct_index"]
            b = ans_boxes[idx]
            r["tap_s"] = tap((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            r["pipeline_s"] = time.monotonic() - t_pipe  # screenshot -> tap command returned
            r["loop_s"] = time.monotonic() - t_all
            rows.append({k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()})
            f.write(json.dumps(rows[-1]) + "\n")
            keep_bad()
            if (i + 1) % 25 == 0:
                done = [x for x in rows if "ok" in x]
                print(f"  {i+1}/{n} acc={sum(x['ok'] for x in done)/max(1,len(done)):.3f} "
                      f"pipeline p50={statistics.median(x['pipeline_s'] for x in done):.2f}s", flush=True)
    done = [x for x in rows if "ok" in x]
    print(f"\n{len(done)}/{len(rows)} images got through; failures: "
          f"{[(x['i'], x['error']) for x in rows if 'ok' not in x][:10]}")
    print(f"accuracy {sum(x['ok'] for x in done)/len(done):.3f}; answered by "
          f"{ {s: sum(x['source'] == s for x in done) for s in {x['source'] for x in done}} }")
    print(f"OCR clue similarity mean {statistics.mean(x['ocr_sim_clue'] for x in done):.3f}, "
          f"exact {sum(x['ocr_sim_clue'] == 1 for x in done)}/{len(done)}; choices mean "
          f"{statistics.mean(x['ocr_sim_choices'] for x in done):.3f}")
    print(f"screenshot size p50 {statistics.median(x['cap_bytes'] for x in done)/1e3:.0f} kB")
    for k in ("show_s", "cap_s", "locate_s", "ocr_s", "answer_s", "tap_s", "pipeline_s", "loop_s"):
        stats(k, [x[k] for x in done])


def device_offset():
    """device clock - host clock (seconds), from the lowest-round-trip of 15 samples."""
    best = None
    for _ in range(15):
        t0 = time.time(); d = float(adb("shell", "date", "+%s.%N").strip()); t1 = time.time()
        if best is None or t1 - t0 < best[0]:
            best = (t1 - t0, d - (t0 + t1) / 2)
    return best[1], best[0]


def tapbench(taps):
    """Send taps three ways and read when the phone's Pointer location overlay logged each touch down."""
    old = adb("shell", "settings", "get", "system", "pointer_location").strip()
    adb("shell", "settings", "put", "system", "pointer_location", "1")
    offset, rtt = device_offset()
    print(f"clock offset {offset:+.3f}s (best adb round trip {rtt*1000:.0f} ms, so ±{rtt*500:.0f} ms)")
    adb("shell", "logcat", "-c")
    sent = []  # (method, host_time_sent, command_return_secs)
    x, y = 540, 2000
    for k in range(taps):
        t = time.time(); tap(x, y); sent.append(("adb shell input tap", t, time.time() - t)); time.sleep(1.2)
    sh = subprocess.Popen(ADB + ["shell"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True)
    time.sleep(1)
    for k in range(taps):
        t = time.time(); sh.stdin.write(f"input tap {x} {y}\n"); sh.stdin.flush(); sent.append(("persistent shell", t, 0.0)); time.sleep(1.2)
    sh.stdin.close(); sh.wait()
    # monkey's network mode keeps one process alive and injects with no per-tap JVM start
    subprocess.run(ADB + ["forward", "tcp:31080", "tcp:1080"], check=True)
    mk = subprocess.Popen(ADB + ["shell", "monkey", "--port", "1080"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(3)
    try:  # monkey's port can drop the connection; keep the other methods' results if it does
        s = socket.create_connection(("127.0.0.1", 31080), timeout=5); fh = s.makefile("rw")
        for k in range(taps):
            t = time.time(); fh.write(f"tap {x} {y}\n"); fh.flush(); fh.readline(); sent.append(("monkey --port", t, time.time() - t)); time.sleep(1.2)
        fh.write("quit\n"); fh.flush(); s.close()
    except OSError as e:
        print(f"monkey --port failed: {e!r}")
    mk.terminate()
    adb("shell", "pkill", "-f", "com.android.commands.monkey")
    subprocess.run(ADB + ["forward", "--remove", "tcp:31080"])
    time.sleep(1)
    log = adb("shell", "logcat", "-d", "-v", "epoch", "-s", "Pointer:I")
    adb("shell", "settings", "put", "system", "pointer_location", old if old in ("0", "1") else "0")
    downs = [float(m.group(1)) - offset for m in re.finditer(r"^\s*(\d+\.\d+).*Touch down", log, re.M)]
    print(f"{len(downs)} touch-downs logged for {len(sent)} taps sent")
    by = {}
    for method, t, ret in sent:
        hit = next((d for d in downs if t - 0.05 <= d < t + 1.1), None)  # each tap gets its own 1.2 s window
        by.setdefault(method, []).append((None if hit is None else hit - t, ret))
    for method, xs in by.items():
        lat = [a for a, _ in xs if a is not None]
        ret = [b for _, b in xs]
        miss = sum(a is None for a, _ in xs)
        if lat:
            print(f"{method:22} registered p50={statistics.median(lat)*1000:.0f} ms p90={pct(lat,.9)*1000:.0f} ms "
                  f"max={max(lat)*1000:.0f} ms  command returned p50={statistics.median(ret)*1000:.0f} ms  missed={miss}")
        else:
            print(f"{method:22} no touches logged (missed={miss})")
    json.dump({"offset": offset, "rtt": rtt, "sent": sent, "downs": downs}, open(f"{OUT}/tapbench.json", "w"))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "view":
        i = int(sys.argv[2]); print(show(i)[1]); time.sleep(1)
        secs, png = screencap(); img = decode(png); img.convert("RGB").save(f"{OUT}/phone-view-{i:04d}.png")
        print(f"screencap {secs:.2f}s {len(png)} bytes {img.size}; boxes {find_boxes(img)}")
    elif cmd == "sim":
        from screen_ocr import QS
        sim(int(sys.argv[2]) if len(sys.argv) > 2 else len(QS))
    elif cmd == "tapbench":
        tapbench(int(sys.argv[2]) if len(sys.argv) > 2 else 20)
