"""Trivia answering flow: Jev first, OpenRouter backup when Jev is slow, failing or unsure.
Env: TRIVIA_QFILE (questions .jsonl, see data/SCHEMA.md), TRIVIA_OUT (results dir),
     JEV_KEY_FILE (file holding the Jev key), OPENROUTER_ENV (file with a line OPENROUTER_API_KEY=...).
Run with python3 -I from anywhere:
  trivia_flow.py bakeoff [N]        Jev + each backup candidate on N sampled clues (default 100)
  trivia_flow.py full MODEL         one model on all clues (MODEL = jev or an OpenRouter id)
  trivia_flow.py simulate BACKUP    replay policies from the recorded full runs (no API calls)
  trivia_flow.py live BACKUP [P]    real answer() flow with a fraction P of Jev calls broken (default 0.15)
Calls run one at a time on warm keep-alive connections, so latencies are what a real-time loop would see.
bakeoff/full overwrite their output files in TRIVIA_OUT."""
import http.client, json, os, random, re, statistics, sys, threading, time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script dir
from jev_client import ask as jev_ask

QFILE = os.environ["TRIVIA_QFILE"]
OUT = os.environ.get("TRIVIA_OUT", "out")
CANDIDATES = ["anthropic/claude-haiku-5.5", "google/gemini-3.1-flash-lite",
              "openai/gpt-oss-120b", "mistralai/mistral-small-2603"]
os.makedirs(OUT, exist_ok=True)
# Categories in the file don't match their clues (shuffled), so only clue + choices are sent.
QS = [json.loads(l) for l in open(QFILE) if l.strip()]

_local = threading.local()
_or_key = None


def or_key():
    global _or_key
    if _or_key is None:  # loaded on first call, so offline commands work without a key
        _or_key = next(l.split("=", 1)[1].strip().strip('"\'') for l in open(os.environ["OPENROUTER_ENV"])
                       if l.startswith("OPENROUTER_API_KEY="))
    return _or_key


def jev(q, timeout=60):
    """-> (index or None, confidence, error). Confidence is Jev's own 0-1 score. Never raises on a bad response."""
    r = jev_ask({"clue": q["question"]}, {"a": {
        "type": "choice", "instructions": "`clue` is a Jeopardy! clue. Pick the response it describes.",
        "criteria": {c: None for c in q["choices"]}}}, timeout=timeout)
    try:
        a = r["answers"]["a"]
        return q["choices"].index(a["choice"]), float(a["confidence"]), None
    except (TypeError, KeyError, ValueError):  # error reply, wrong shape, or a choice that wasn't offered
        return None, 0.0, str(r)[:200]


LETTER = re.compile(r"[\s*(]*([ABCD])[\s*).:]*")  # one answer letter, optionally like "(B)", "B.", "**B**"


def openrouter(q, model, timeout=10):
    """-> (index or None, provider, reasoning_tokens, error). Never raises on a bad response."""
    body = {"model": model, "max_tokens": 4, "temperature": 0,
            "reasoning": {"effort": "minimal" if ("gpt-oss" in model or "gemini" in model) else "none", "exclude": True},
            "provider": {"sort": "latency"},
            "messages": [{"role": "user", "content": "Jeopardy! clue: " + q["question"] + "\n" +
                          "\n".join(f"{L}) {c}" for L, c in zip("ABCD", q["choices"])) +
                          "\nReply with only the letter of the correct response."}]}
    if "gpt-oss" in model or "gemini" in model:
        body["max_tokens"] = 64  # it must emit some reasoning before the letter
    try:
        conn = getattr(_local, "or_conn", None) or http.client.HTTPSConnection("openrouter.ai", timeout=timeout)
        _local.or_conn = conn
        conn.timeout = timeout  # the connection is reused, so apply this call's timeout to it
        if conn.sock: conn.sock.settimeout(timeout)
        conn.request("POST", "/api/v1/chat/completions", json.dumps(body),
                     {"Authorization": f"Bearer {or_key()}", "Content-Type": "application/json"})
        resp = conn.getresponse(); data = resp.read()
    except (OSError, http.client.HTTPException) as e:
        if getattr(_local, "or_conn", None): _local.or_conn.close(); _local.or_conn = None
        return None, None, 0, f"network: {e}"
    if resp.status != 200:
        return None, None, 0, f"http {resp.status}: {data[:200]!r}"
    try:
        r = json.loads(data)
        text = (r["choices"][0]["message"].get("content") or "").strip().upper()
        rt = ((r.get("usage") or {}).get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:  # truncated or odd-shaped 200
        return None, None, 0, f"bad response: {e!r} {data[:200]!r}"
    m = LETTER.fullmatch(text)  # the whole reply must be the letter: "I DON'T KNOW" is not D
    idx = "ABCD".index(m.group(1)) if m else None
    if idx is not None and idx >= len(q["choices"]):
        idx = None
    return idx, r.get("provider"), rt, None if idx is not None else f"unparsed: {text!r}"


def record(model, q, i):
    t0 = time.monotonic()
    if model == "jev":
        idx, conf, err = jev(q); extra = {"confidence": conf}
    else:
        idx, prov, rt, err = openrouter(q, model); extra = {"provider": prov, "reasoning_tokens": rt}
    return {"i": i, "secs": round(time.monotonic() - t0, 3), "pick": idx, "ok": idx == q["correct_index"],
            "error": err, **extra}


def run(model, idxs, tag):
    path = f"{OUT}/{tag}-{model.replace('/', '_')}.jsonl"
    record(model, QS[0], -1)  # warm the connection; not counted
    rows = []
    with open(path, "w") as f:
        for n, i in enumerate(idxs, 1):
            row = record(model, QS[i], i); rows.append(row); f.write(json.dumps(row) + "\n")
            if n % 100 == 0: print(f"  {model}: {n}/{len(idxs)}", flush=True)
    summarize(model, rows)
    return rows


def pct(xs, p):
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * p))]


def summarize(name, rows, secs_key="secs"):
    t = [r[secs_key] for r in rows]
    errs = sum(1 for r in rows if r.get("error"))
    extra = ""
    if "reasoning_tokens" in rows[0]:
        extra = f" reasoning_tok={sum(r['reasoning_tokens'] for r in rows)} providers={sorted({str(r['provider']) for r in rows})}"
    print(f"{name:34} n={len(rows)} acc={sum(r['ok'] for r in rows)/len(rows):.3f} "
          f"p50={statistics.median(t):.3f}s p90={pct(t,.9):.3f}s p99={pct(t,.99):.3f}s max={max(t):.3f}s errors={errs}{extra}")


def load(model, tag="full"):
    return {r["i"]: r for r in map(json.loads, open(f"{OUT}/{tag}-{model.replace('/', '_')}.jsonl"))}


def simulate(backup):
    J, B = load("jev"), load(backup)
    ids = sorted(set(J) & set(B))
    wrong = [i for i in ids if not J[i]["ok"]]
    print(f"Jev wrong on {len(wrong)}; backup right on {sum(B[i]['ok'] for i in wrong)} of those")
    for c in (0.5, 0.7, 0.8, 0.9, 0.95):
        low = [i for i in ids if J[i]["confidence"] < c]
        print(f"  Jev conf<{c}: {len(low):3} clues, Jev acc there {sum(J[i]['ok'] for i in low)/max(1,len(low)):.2f}, "
              f"backup acc there {sum(B[i]['ok'] for i in low)/max(1,len(low)):.2f}")
    print("Policies (latency = what the caller would wait):")
    summarize("jev only", [J[i] for i in ids])
    summarize("backup only", [B[i] for i in ids])
    for hedge in (0.3, 0.5):
        for c in (0.7, 0.8, 0.9):
            rows = []
            for i in ids:
                j, b = J[i], B[i]
                if j["secs"] <= hedge and j["pick"] is not None and j["confidence"] >= c:
                    rows.append({"ok": j["ok"], "secs": j["secs"]})
                elif j["secs"] > hedge:  # slow Jev: backup starts at hedge, first valid answer wins
                    cands = [(j["secs"], j)] if j["pick"] is not None else []
                    cands += [(hedge + b["secs"], b)] if b["pick"] is not None else []
                    t, w = min(cands, key=lambda x: x[0]) if cands else (max(j["secs"], hedge + b["secs"]), j)
                    rows.append({"ok": w["ok"], "secs": t})
                else:  # Jev fast but unsure or failed: ask backup, keep Jev's pick if backup fails
                    w = b if b["pick"] is not None else j
                    rows.append({"ok": w["ok"], "secs": j["secs"] + b["secs"]})
            summarize(f"hedge {hedge}s, escalate conf<{c}", rows)
    # parallel: fire both at once; take Jev if confident, else wait for backup
    rows = []
    for i in ids:
        j, b = J[i], B[i]
        if j["pick"] is not None and j["confidence"] >= 0.8:
            rows.append({"ok": j["ok"], "secs": j["secs"]})
        else:
            w = b if b["pick"] is not None else j
            rows.append({"ok": w["ok"], "secs": max(j["secs"], b["secs"]) if b["pick"] is not None else j["secs"]})
    summarize("parallel both, trust Jev conf>=0.8", rows)


# Separate pools: Jev calls stuck on a dead connection can fill JEV_POOL but never delay the backup.
JEV_POOL, BACKUP_POOL = ThreadPoolExecutor(8), ThreadPoolExecutor(8)


def _pick(fut, timeout=None):
    """A future's chosen index, or None if the call failed or raised. Raises only FutTimeout."""
    try:
        return fut.result(timeout=timeout)[0]
    except FutTimeout:
        raise
    except Exception:  # a crashed adapter counts as a failed call, so the other model still gets its chance
        return None


def answer(q, backup, hedge=0.5, conf_min=0.8, deadline=8.0, break_jev=False, eager=False):
    """The production answering flow. -> (index, source). Never raises; always returns a pick.
    hedge is capped at half the deadline, so the backup always gets at least half the budget.
    eager=True asks the backup at the same time as Jev, so an unsure Jev costs no extra round trip,
    but it also means one backup call per question instead of only for the unsure or slow ones."""
    def j():
        if break_jev:  # injected fault: hang then fail, like the DNS outages seen during testing
            time.sleep(random.choice([0.0, 3.0])); return None, 0.0, "injected"
        return jev(q, timeout=deadline)
    hedge = min(hedge, deadline / 2)  # a hedge longer than the deadline would leave the backup no time at all
    t0 = time.monotonic()
    fj = JEV_POOL.submit(j)
    fb = BACKUP_POOL.submit(openrouter, q, backup, deadline) if eager else None
    try:
        try:
            r = fj.result(timeout=hedge)
            idx, conf = r[0], float(r[1])
        except Exception:  # slow (FutTimeout) or broken Jev: go to the backup
            idx, conf = None, 0.0
        if idx is not None and conf >= conf_min:
            return idx, "jev"
        fb = fb or BACKUP_POOL.submit(openrouter, q, backup, deadline)
        while time.monotonic() - t0 < deadline:
            if fb.done() and _pick(fb) is not None:
                return _pick(fb), "backup"
            if idx is None and fj.done() and _pick(fj) is not None:
                return _pick(fj), "jev-late"
            if fb.done() and fj.done():
                break
            time.sleep(0.01)
        if idx is not None:
            return idx, "jev-unsure"
        return random.randrange(len(q["choices"])), "guess"  # everything failed: a guess still beats no answer
    finally:
        # Drop calls still queued for this question; a running call stops at its socket timeout (<= deadline).
        fj.cancel()
        if fb: fb.cancel()


def live(backup, p_break):
    rng = random.Random(7)
    openrouter(QS[0], backup); jev(QS[0])  # warm both connections
    rows, sources = [], {}
    idxs = random.Random(1).sample(range(len(QS)), min(200, len(QS)))
    for i in idxs:
        brk = rng.random() < p_break
        t0 = time.monotonic()
        idx, src = answer(QS[i], backup, break_jev=brk)
        rows.append({"ok": idx == QS[i]["correct_index"], "secs": time.monotonic() - t0})
        sources[src] = sources.get(src, 0) + 1
    summarize(f"live flow, {p_break:.0%} Jev broken", rows)
    print("answered by:", sources)


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "bakeoff":
        idxs = random.Random(1).sample(range(len(QS)), min(len(QS), int(sys.argv[2]) if len(sys.argv) > 2 else 100))
        for m in ["jev"] + CANDIDATES:
            run(m, idxs, "bakeoff")
    elif cmd == "full":
        run(sys.argv[2], range(len(QS)), "full")
    elif cmd == "simulate":
        simulate(sys.argv[2])
    elif cmd == "live":
        live(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.15)
