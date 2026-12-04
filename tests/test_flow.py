"""Offline checks for the answer flow (no API calls, no keys). Run: python3 -I tests/test_flow.py
Covers issues #2 (stalled Jev starving the backup), #3 (bad responses escaping answer()), #4 (letter parsing)
and #12 (a deadline shorter than the hedge)."""
import json, os, sys, tempfile, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("TRIVIA_QFILE", os.path.join(ROOT, "data", "sample-questions.jsonl"))
os.environ["TRIVIA_OUT"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.join(ROOT, "src"))
import jev_client, trivia_flow as jf

Q = jf.QS[0]
real_jev, real_or, real_ask = jf.jev, jf.openrouter, jf.jev_ask
jf._or_key = jev_client._key = "offline-test"  # never read a real key file


class FakeConn:
    """Stands in for the keep-alive HTTPSConnection: returns one canned 200 body."""
    timeout, sock = None, None
    def __init__(self, body): self.body = body
    def request(self, *a, **k): pass
    def getresponse(self):
        body = self.body
        return type("R", (), {"status": 200, "read": lambda self: body})()


def or_reply(content):
    jf._local.or_conn = FakeConn(json.dumps({"choices": [{"message": {"content": content}}]}).encode())
    return real_or(Q, "test/model")


def restore():
    jf.jev, jf.openrouter, jf.jev_ask = real_jev, real_or, real_ask


# #4: only a bare answer letter counts; prose is unparsed, not a letter found inside a word.
for text, want in [("B", 1), (" c ", 2), ("(D)", 3), ("A.", 0), ("**B**", 1),
                   ("I don't know", None), ("The answer is B", None), ("", None)]:
    got = or_reply(text)
    assert got[0] == want, (text, got)
    assert (got[3] is None) == (want is not None), (text, got)

# #3: malformed JSON in an HTTP 200 becomes a failure tuple / error dict, not an exception.
jf._local.or_conn = FakeConn(b'{"choices": [')
assert real_or(Q, "test/model")[0] is None
jev_client._local.conn = FakeConn(b'{"answers":')
assert jev_client.call("/systemone", {"x": 1})["http_error"] == "bad json"

# #3: Jev picks a choice that wasn't offered -> healthy backup is used.
jf.jev_ask = lambda *a, **k: {"answers": {"a": {"choice": "not one of the offered choices", "confidence": 0.9}}}
jf.openrouter = lambda q, m, timeout=10: (2, None, 0, None)
assert jf.answer(Q, "b", deadline=1) == (2, "backup")

# #3: Jev fails normally and the backup raises (truncated 200) -> a guess, not an exception.
jf.jev_ask = lambda *a, **k: {"http_error": 503, "body": ""}
def boom(*a, **k): raise json.JSONDecodeError("truncated", "", 0)
jf.openrouter = boom
idx, src = jf.answer(Q, "b", deadline=0.5)
assert src == "guess" and 0 <= idx < len(Q["choices"]), (idx, src)

# #3: both adapters raise -> still a valid guess.
jf.jev = boom
idx, src = jf.answer(Q, "b", deadline=0.5)
assert src == "guess" and 0 <= idx < len(Q["choices"]), (idx, src)
restore()

# #2: more stalled Jev calls than Jev workers; the backup must keep answering every time.
stall, started = threading.Event(), []
jf.jev = lambda q, timeout=60: (started.append(1), stall.wait(), (None, 0.0, "stalled"))[2]
jf.openrouter = lambda q, m, timeout=10: (1, None, 0, None)
try:
    sources = [jf.answer(Q, "b", hedge=.002, deadline=.025)[1] for _ in range(10)]
    assert sources == ["backup"] * 10, sources
finally:
    stall.set()
# Jev calls still queued when their question was answered were cancelled, so releasing the stall runs none of them.
jf.JEV_POOL.submit(lambda: None).result(timeout=5)
assert len(started) == 8, len(started)
restore()

# #12: a deadline shorter than the default hedge still reaches a healthy backup, within the deadline.
import time
jf.jev = lambda q, timeout=60: (time.sleep(.2), (None, 0.0, "timeout"))[1]
jf.openrouter = lambda q, m, timeout=10: (1, None, 0, None)
t0 = time.monotonic()
res = jf.answer(Q, "b", deadline=.025)  # default hedge=0.5
took = time.monotonic() - t0
assert res == (1, "backup") and took < .025, (res, took)
restore()

print("ok: answer flow offline checks passed")
