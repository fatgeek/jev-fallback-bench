"""Write docs/data.js for the explainer page: per-question numbers only (no question text)."""
import json, pathlib

R = pathlib.Path(__file__).resolve().parent.parent / "results" / "raw"
load = lambda n: {r["i"]: r for r in map(json.loads, open(R / n))}
J, B = load("full-jev.jsonl"), load("full-google_gemini-3.1-flash-lite.jsonl")
# per question: [jev secs, jev answered, jev ok, jev confidence, backup secs, backup answered, backup ok]
rows = [[J[i]["secs"], int(J[i]["pick"] is not None), int(J[i]["ok"]), J[i]["confidence"] or 0,
         B[i]["secs"], int(B[i]["pick"] is not None), int(B[i]["ok"])] for i in sorted(set(J) & set(B))]
out = pathlib.Path(__file__).resolve().parent.parent / "docs" / "data.js"
out.write_text("window.RUNS=" + json.dumps(rows, separators=(",", ":")) + ";\n")
print(len(rows), "rows ->", out)
