"""Run Open Trivia DB multiple choice questions through Jev.
Get questions: https://opentdb.com/api.php?amount=50&type=multiple (save the JSON; repeat with a session token for more).
Run: JEV_KEY_FILE=... python3 -I opentdb_run.py questions.json [workers]  (writes <input>.results.jsonl)"""
import collections, html, json, os, random, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(__file__))  # -I drops the script dir
from jev_client import ask

qs = json.load(open(sys.argv[1]))["results"]
workers = int(sys.argv[2]) if len(sys.argv) > 2 else 1
rng = random.Random(42)  # fixed shuffle so the correct option's position varies but the run repeats
jobs = []
for q in qs:
    right = html.unescape(q["correct_answer"])
    opts = [right] + [html.unescape(x) for x in q["incorrect_answers"]]
    rng.shuffle(opts)
    jobs.append((q, right, opts))


def run(i):
    q, right, opts = jobs[i]
    for attempt in range(6):
        t0 = time.monotonic()
        r = ask({"question": html.unescape(q["question"])}, {"a": {
            "type": "choice", "instructions": "Pick the correct answer to `question`.",
            "criteria": {o: None for o in opts}}})
        secs = time.monotonic() - t0
        if r.get("http_error") in (429, 529, 500, 502, 503, 504, "network"):
            time.sleep(2 ** attempt); continue  # rate limited / overloaded: back off and retry
        break
    a = r.get("answers", {}).get("a")
    return {"i": i + 1, "q": html.unescape(q["question"]), "category": html.unescape(q["category"]),
            "difficulty": q["difficulty"], "answer": right, "secs": round(secs, 3),
            "tokens": r.get("usage", {}).get("input_tokens", 0),
            "choice": a and a["choice"], "confidence": a and a["confidence"],
            "ok": bool(a) and a["choice"] == right, "error": None if a else r}


out_path = sys.argv[1].removesuffix(".json") + ".results.jsonl"
start = time.monotonic()
rows = []
with ThreadPoolExecutor(workers) as ex, open(out_path, "w") as out:
    for n, row in enumerate(ex.map(run, range(len(jobs))), 1):
        rows.append(row); out.write(json.dumps(row) + "\n"); out.flush()
        if n % 50 == 0 or row["error"]:
            el = time.monotonic() - start
            print(f"{n}/{len(jobs)} done, {el:.0f}s elapsed, ~{el / n * (len(jobs) - n):.0f}s left, "
                  f"{sum(r['ok'] for r in rows)} right" + (f"  ERROR q{row['i']}: {row['error']}" if row["error"] else ""),
                  flush=True)
wall = time.monotonic() - start

done = [r for r in rows if not r["error"]]
pct = lambda s: f"{sum(r['ok'] for r in s)}/{len(s)} = {100 * sum(r['ok'] for r in s) / len(s):.1f}%"
lat = sorted(r["secs"] for r in done)
print(f"\nRight: {pct(done)}  (errors: {len(rows) - len(done)})")
print(f"Wall time {wall:.1f}s with {workers} parallel; per-call latency median {lat[len(lat) // 2]:.2f}s, "
      f"p95 {lat[int(len(lat) * .95)]:.2f}s, sum {sum(lat):.0f}s; input tokens {sum(r['tokens'] for r in rows)}")
for d in ("easy", "medium", "hard"):
    s = [r for r in done if r["difficulty"] == d]
    if s: print(f"  {d:6} {pct(s)}")
for lo, hi in ((0.9, 1.01), (0.6, 0.9), (0, 0.6)):
    s = [r for r in done if lo <= r["confidence"] < hi]
    if s: print(f"  confidence {lo:.1f}-{min(hi, 1):.1f}: {pct(s)}")
by_cat = collections.defaultdict(list)
for r in done: by_cat[r["category"]].append(r)
for c, s in sorted(by_cat.items(), key=lambda kv: -len(kv[1])):
    print(f"  {c[:40]:40} {pct(s)}")
