"""Recompute every headline number from results/raw/*.jsonl -> results/summary.json. Stdlib only, no API calls.
Run: python3 -I tools/summarize.py [RAW_DIR] [OUT_JSON]"""
import json, os, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "results", "raw")
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, "..", "results", "summary.json")
GEM = "google_gemini-3.1-flash-lite"


def load(name):
    return [json.loads(l) for l in open(os.path.join(RAW, name + ".jsonl"))]


def pct(xs, p):  # same nearest-rank rule as the run scripts
    xs = sorted(xs); return xs[min(len(xs) - 1, int(len(xs) * p))]


def lat(xs):
    return {"p50": round(statistics.median(xs), 3), "p90": round(pct(xs, .9), 3),
            "p99": round(pct(xs, .99), 3), "max": round(max(xs), 3)}


def acc(rows):
    return round(sum(r["ok"] for r in rows) / len(rows), 3)


def policy(J, B, hedge=0.5, conf=0.8):
    """Replay 'Jev first; ask the backup if Jev is under `conf` or slower than `hedge`' (trivia_flow.simulate)."""
    rows, escalated = [], 0
    for i in sorted(set(J) & set(B)):
        j, b = J[i], B[i]
        if j["secs"] <= hedge and j["pick"] is not None and j["confidence"] >= conf:
            rows.append((j["ok"], j["secs"])); continue
        escalated += 1
        if j["secs"] > hedge:  # backup starts at hedge, first valid answer wins
            c = ([(j["secs"], j)] if j["pick"] is not None else []) + ([(hedge + b["secs"], b)] if b["pick"] is not None else [])
            t, w = min(c, key=lambda x: x[0]) if c else (max(j["secs"], hedge + b["secs"]), j)
            rows.append((w["ok"], t))
        else:  # fast but unsure: ask backup after Jev, keep Jev's pick if backup fails
            w = b if b["pick"] is not None else j
            rows.append((w["ok"], j["secs"] + b["secs"]))
    t = [s for _, s in rows]
    return {"accuracy": round(sum(o for o, _ in rows) / len(rows), 3), "escalated_share": round(escalated / len(rows), 3),
            **lat(t)}, t


def parallel(J, B, conf=0.8):
    rows = []
    for i in sorted(set(J) & set(B)):
        j, b = J[i], B[i]
        if j["pick"] is not None and j["confidence"] >= conf:
            rows.append((j["ok"], j["secs"]))
        else:
            w = b if b["pick"] is not None else j
            rows.append((w["ok"], max(j["secs"], b["secs"]) if b["pick"] is not None else j["secs"]))
    return {"accuracy": round(sum(o for o, _ in rows) / len(rows), 3), **lat([s for _, s in rows])}


def buckets(rows, edges=(0, .3, .5, .7, .8, .9, 1.01)):
    out = []
    for lo, hi in zip(edges, edges[1:]):
        s = [r for r in rows if r.get("confidence") is not None and lo <= r["confidence"] < hi]
        out.append({"from": lo, "to": min(hi, 1.0), "n": len(s), "accuracy": acc(s) if s else None})
    return out


def main():
    S = {}
    o = load("opentdb-jev")
    S["opentdb_jev"] = {"n": len(o), "accuracy": acc(o), "errors": sum(1 for r in o if r["error"]), **lat([r["secs"] for r in o]),
                        "confidence_buckets": buckets(o)}

    bake = {}
    for m in ["jev", "anthropic_claude-haiku-5.5", GEM, "mistralai_mistral-small-2603", "openai_gpt-oss-120b"]:
        r = load("bakeoff-" + m)
        bake[m] = {"n": len(r), "accuracy": acc(r), "unparsed_or_error": sum(1 for x in r if x["error"]), **lat([x["secs"] for x in r])}
    S["bakeoff_100"] = bake

    J = {r["i"]: r for r in load("full-jev")}
    B = {r["i"]: r for r in load("full-" + GEM)}
    ids = sorted(set(J) & set(B))
    jev_wrong = [i for i in ids if not J[i]["ok"]]
    low = [i for i in ids if J[i]["confidence"] < 0.8]
    S["full_912"] = {
        "jev": {"n": len(J), "accuracy": acc(J.values()), **lat([r["secs"] for r in J.values()])},
        "gemini": {"n": len(B), "accuracy": acc(B.values()), **lat([r["secs"] for r in B.values()])},
        "jev_misses": len(jev_wrong), "gemini_right_on_jev_misses": sum(B[i]["ok"] for i in jev_wrong),
        "jev_conf_below_0.8": {"n": len(low), "jev_accuracy": acc([J[i] for i in low]), "gemini_accuracy": acc([B[i] for i in low])},
        "jev_confidence_buckets": buckets(list(J.values())),
    }
    S["policy_jev_then_gemini"], _ = policy(J, B)
    S["policy_jev_then_gemini"]["rule"] = "Jev first; ask Gemini if Jev confidence < 0.8 or Jev slower than 0.5 s"
    S["policy_parallel_both"] = parallel(J, B)

    ot = [r["secs"] for r in load("ocr-timing")]
    of = load("ocr-flow")
    S["ocr_desktop"] = {"n": len(ot), "ocr_secs": lat(ot), "accuracy_from_ocr_text": acc(of),
                        "answered_by": {s: sum(r["source"] == s for r in of) for s in sorted({r["source"] for r in of})},
                        "answer_secs": lat([r["answer_secs"] for r in of]), "total_secs": lat([r["total_secs"] for r in of])}

    ph = load("phone-sim-full")
    done = [r for r in ph if "ok" in r]
    miss = [r for r in done if not r["ok"]]
    S["phone_run1"] = {
        "images": len(ph), "completed": len(done), "accuracy": acc(done),
        "stages_p50": {k: round(statistics.median(r[k] for r in done), 3) for k in ("cap_s", "locate_s", "ocr_s", "answer_s", "tap_s")},
        "pipeline_s": lat([r["pipeline_s"] for r in done]),
        "ocr_clue_exact": sum(r["ocr_sim_clue"] == 1 for r in done), "ocr_choices_exact_all4": sum(r["ocr_sim_choices"] == 1 for r in done),
        "misses": len(miss), "misses_with_imperfect_ocr": sum(r["ocr_sim_clue"] < 1 or r["ocr_sim_choices"] < 1 for r in miss),
        "answered_by": {s: {"n": sum(r["source"] == s for r in done), "accuracy": acc([r for r in done if r["source"] == s])}
                        for s in sorted({r["source"] for r in done})},
    }
    fast = os.path.join(RAW, "phone-sim-fast.jsonl")
    if os.path.exists(fast):
        allf = [json.loads(l) for l in open(fast)]
        f = [r for r in allf if "ok" in r]
        S["phone_fast"] = {"images": len(allf), "completed": len(f), "errors": [r.get("error") for r in allf if "ok" not in r], "accuracy": acc(f), "pipeline_s": lat([r["pipeline_s"] for r in f]),
                           "stages_p50": {k: round(statistics.median(r[k] for r in f), 3) for k in ("cap_s", "locate_s", "ocr_s", "answer_s", "tap_s")}}

    json.dump(S, open(OUT, "w"), indent=1)
    print(json.dumps(S, indent=1))


if __name__ == "__main__":
    main()
