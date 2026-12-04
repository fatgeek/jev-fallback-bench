"""Offline check for issue #11: OCR workers must never see libtesseract before its pointer types are set.
No phone, no tesseract install needed (the library is faked). Run: python3 -I tests/test_ocr_lib.py"""
import ctypes, os, sys, tempfile, threading, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["TRIVIA_OUT"] = tempfile.mkdtemp()
os.environ["LIBTESS"] = "fake-libtesseract.so"
sys.path.insert(0, os.path.join(ROOT, "src"))
import phone_loop as pl

FUNCS = ["TessBaseAPICreate", "TessBaseAPIInit3", "TessBaseAPISetPageSegMode", "TessBaseAPISetImage",
         "TessBaseAPIGetUTF8Text", "TessDeleteText"]
loading, release = threading.Event(), threading.Event()


class FakeLib:
    """Pauses at the first prototype assignment (after the library loaded, before any restype is set)."""
    def __init__(self):
        self.paused, self.funcs = False, {f: types.SimpleNamespace(restype=ctypes.c_int, argtypes=None) for f in FUNCS}

    def __getattr__(self, name):
        if name not in FUNCS:
            raise AttributeError(name)
        if not self.paused:
            self.paused = True; loading.set(); release.wait(5)
        return self.funcs[name]


fake = FakeLib()
pl.ctypes.CDLL = lambda name: fake
got = {}


def worker(key):  # an OCR worker: get the library, note the return type it would call TessBaseAPICreate with
    lib = pl._lib(); got[key] = lib.TessBaseAPICreate.restype


first = threading.Thread(target=worker, args=("first",))
first.start(); assert loading.wait(5)
second = threading.Thread(target=worker, args=("second",))
second.start(); second.join(0.2)
assert second.is_alive(), f"a worker got the library mid-configuration (restype {got.get('second')})"
release.set(); first.join(5); second.join(5)
assert got == {"first": ctypes.c_void_p, "second": ctypes.c_void_p}, got
print("ok: libtesseract is configured before any OCR worker can use it")
