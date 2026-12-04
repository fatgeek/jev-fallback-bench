<p align="center">
  <img src="assets/banner.jpg" alt="A greyhound sprints with an A-B-C-D answer card past a stopwatch while an owl on a stack of books waits to catch any card it drops. Title: Fast first. Smart second." width="100%">
</p>

# A fast trivia answerer with a smarter backup

<p align="center">
  <b>97.0%</b> correct &nbsp;·&nbsp; <b>64 ms</b> median answer &nbsp;·&nbsp; <b>0.91 s</b> from screenshot to tap on a mid-range phone &nbsp;·&nbsp; <b>under $0.10</b> of backup-model calls
</p>

| | Jev™ alone | Gemini alone | **Jev, then Gemini if unsure** |
|---|:-:|:-:|:-:|
| accuracy (912 clues) | 93.2% | 96.6% | **97.0%** |
| median latency | 0.062 s | 0.336 s | **0.064 s** |
| share of calls to the slow model | 0% | 100% | **~23%** |

```mermaid
flowchart LR
    S([phone screen]) -->|screenshot| O[find boxes + OCR]
    O --> J{{"Jev<br/>~60 ms"}}
    J -->|"confidence ≥ 0.8<br/>and under 0.5 s"| T([tap answer])
    J -->|"unsure or slow"| G{{"Gemini 3.1 Flash Lite<br/>~340 ms"}}
    G --> T
```

How fast and how accurate can a multiple-choice answerer be if it asks a very fast, cheap model first and
only falls back to a slower, smarter one when it has to? This repo measures that for
Jev™ (TypeSafe™'s `systemone` API at `api.typesafe.ai`) as the fast model and several OpenRouter models as
the backup. It then moves the same flow from clean text to text read off rendered phone screens, and finally
onto a phone, as a latency study of an on-device screen-read → LLM → tap loop.

All numbers below were measured in late November and early December 2026. They are recomputed from the
per-question result files in [`results/raw/`](results/raw) by [`tools/summarize.py`](tools/summarize.py)
into [`results/summary.json`](results/summary.json), except where a line says *reported*.

## Short version

- **Jev is fast and its confidence means something.** Median 0.06–0.10 s per question. When it says ≥ 0.9
  confidence it is right 99% of the time; below 0.3 it is right only 38–48% of the time on four choices.
- **Escalating the unsure ones fixes most of its misses.** Jev alone: 93.2% on 912 Jeopardy-style clues.
  Jev first, Gemini 3.1 Flash Lite when Jev is under 0.8 confidence or slower than 0.5 s: **97.0%**, with a
  median of 0.064 s and about 23% of questions going to the backup.
- **The backup also covers outages.** With 15% of Jev calls deliberately broken (half of them hanging 3 s),
  the flow answered 200/200, 98% correctly, never slower than 0.98 s (*reported*).
- **Reading the text off a screen costs time and a little accuracy.** Tesseract OCR on rendered screens:
  96.7% accuracy against 97.0% on clean text, and 1.3 s per screen.
- **On a mid-range phone (Pixel 4a 5G) the whole loop ran at 2.1 s median**, screenshot to tap, at 96.4%
  accuracy over 912 screens with no failures. Cached box positions and in-process tesseract with the small
  model brought that to **0.91 s median** (p90 1.36 s) on a second full run, at 97.0% accuracy.
- **Cost:** under $0.10 of OpenRouter calls for the whole experiment (*reported*).

## The question sets

1. **Open Trivia DB**, 1,000 mixed 4-choice questions (public, CC BY-SA 4.0). Used for the first Jev run.
2. **912 Jeopardy-style clues**, four-choice trivia clues written as statements ("this city…"), harder than
   Open Trivia DB because many lean on wordplay. The set is not published; see [`data/SCHEMA.md`](data/SCHEMA.md)
   for the format and [`data/sample-questions.jsonl`](data/sample-questions.jsonl) (8 questions written for this
   repo) to run the code. Result files refer to questions only by index.

The prompts in [`src/trivia_flow.py`](src/trivia_flow.py) say "Jeopardy! clue" because that is the wording
the runs used; it describes the clues' style.

## Setup

- **Jev:** one `choice` question per clue, the four options as criteria. Jev returns a pick and a 0–1
  confidence.
- **Backups via OpenRouter:** `max_tokens` 4 (64 for models that must reason first), temperature 0,
  `provider.sort=latency`, reply with a single letter. Gemini needs `reasoning.effort=minimal`; with `none` it
  returned empty text.
- Calls are sequential on warm keep-alive connections from a home broadband connection, so the latencies
  are round trips a single real-time client would see.

## Results

### 1. Jev on Open Trivia DB (1,000 questions)

84.2% correct, median 0.097 s, p90 0.122 s, no errors.

![Accuracy by Jev confidence](results/charts/calibration.svg)

| Jev confidence | Open Trivia DB | Jeopardy-style clues |
|---|---|---|
| 0.0–0.3 | 38% (n=113) | 48% (n=42) |
| 0.3–0.5 | 62% (n=100) | 67% (n=58) |
| 0.5–0.7 | 69% (n=101) | 85% (n=66) |
| 0.7–0.8 | 76% (n=42) | 85% (n=40) |
| 0.8–0.9 | 88% (n=42) | 97% (n=71) |
| 0.9–1.0 | 99.3% (n=602) | 99.5% (n=635) |

### 2. Choosing a backup: the same 100 clues

![Bake-off](results/charts/bakeoff.svg)

| model | accuracy | p50 | p90 | notes |
|---|---|---|---|---|
| Jev | 97% | 0.062 s | 0.078 s | |
| google/gemini-3.1-flash-lite | 97% | 0.388 s | 0.520 s | needs `reasoning.effort=minimal` |
| anthropic/claude-haiku-5.5 | 92% | 0.579 s | 0.818 s | |
| mistralai/mistral-small-2603 | 89% | 0.410 s | 0.713 s | one 1.7 s outlier |
| openai/gpt-oss-120b | 78% | 0.312 s | 0.523 s | 19 replies with no letter in 64 tokens |

Gemini 3.1 Flash Lite was picked as the backup: as accurate as Jev on this sample and the fastest of the
accurate ones.

### 3. All 912 clues, and the escalation policy

| | accuracy | p50 | p90 | max |
|---|---|---|---|---|
| Jev alone | 93.2% | 0.062 s | 0.077 s | 0.223 s |
| Gemini alone | 96.6% | 0.336 s | 0.440 s | 1.14 s |
| **Jev, then Gemini if conf < 0.8 or > 0.5 s** | **97.0%** | **0.064 s** | 0.412 s | 0.959 s |
| Ask both every time, trust Jev if conf ≥ 0.8 | 97.0% | 0.064 s | 0.347 s | 0.900 s |

Gemini was right on 49 of Jev's 62 misses. On the 206 clues where Jev's confidence was under 0.8, Jev was
right 72% of the time and Gemini 89%. Asking both every time trims the slow tail but doubles the calls.
The policy rows are a replay of the two recorded runs (`trivia_flow.py simulate`), not a separate live run.

![Latency CDF](results/charts/latency-cdf.svg)

**Fault injection** (*reported*, `trivia_flow.py live`): 200 clues through the real `answer()` flow with 15% of
Jev calls broken, half failing at once and half hanging 3 s. 200/200 answered, 98% correct, max 0.98 s.

### 4. From clean text to OCR'd screens

Each clue was drawn as a 1080×2340 phone screen (Roboto Medium, a clue box and four answer boxes; see
[`src/screen_ocr.py`](src/screen_ocr.py)) and read back with the tesseract CLI on a desktop PC.

- Text: 876/912 clues and 3,601/3,648 choices came back exact (*reported*). Errors are mostly `I` read as `|`
  or `l`; one-letter answers failed.
- Accuracy answering from the OCR text: 96.7% (clean text: 97.0%).
- OCR time: median 1.35 s per screen (five tesseract launches, 8 screens processed in parallel on the PC),
  so OCR, not the models, dominated latency.

### 5. On the phone

A Pixel 4a 5G (Snapdragon 765G) ran the whole loop inside Termux ([`src/phone_loop.py`](src/phone_loop.py),
[`src/termux_setup.sh`](src/termux_setup.sh)): open the rendered screen in an image viewer, take a screenshot
through the phone's own wireless debugging, find the boxes by colour, OCR them, answer, and tap the chosen box.

**Run 1, 912 screens:** 96.4% correct, no failures. Screenshot to tap: median 2.10 s, p90 2.57 s, max 3.18 s.
Jev answered 698 at 99.0%; Gemini took 211, the hard ones, at 87.7%; 3 more were late Jev answers after the
hedge (all right). Of the 33 misses, 5 had some OCR error, and the same policy on clean text got all 5 right, so
OCR cost up to 5 answers (the clean-text replay missed 27).

![Phone stages](results/charts/phone-stages.svg)

**Tap latency** (*reported*, `phone_loop.py tapbench`, on-device clock): `input tap` returns after the touch
has been handled, median 48 ms, max 76 ms; the input dispatcher logged the touch 4–39 ms after sending.

**Run 2, 912 screens, with speed-ups:**

Run 2's changes (as described by the run's author; the result files hold only timings):

| change | stage median, run 1 | run 2 |
|---|---|---|
| reuse box positions while a few edge pixels still match | find boxes 0.55 s | 0.015 s |
| libtesseract in-process via ctypes, 4 MB "fast" English model, 5 crops in parallel | OCR 0.83 s | 0.20 s |
| **whole pipeline, screenshot to tap** | **2.10 s** (p90 2.57) | **0.91 s** (p90 1.36, max 2.61) |

Run 2 answered 911 of 912 at 97.0%; one screen failed with "layout not found" (the box finder saw no answer
boxes; the cause was not investigated). Jev answered 682 at 99.3%, Gemini
225 at 90.7%, and 4 were late Jev answers (3 right). The screenshot (0.34 s, a 10 MB raw frame) and the answer (0.24 s) are now most of what is left.

*Reported:* on the phone, tesseract CLI startup alone took 0.26 s with the 23 MB standard model. Asking Gemini
at the same time as Jev ("eager" backup) cut 10 slow clues from 2.95 s to 1.82 s in a desktop test.

## Lessons

- A fast model with calibrated confidence is worth more than a slightly more accurate slow one: the
  confidence tells you which 20% of questions to spend the slow model on.
- Put a time limit on the fast path, not just a confidence limit. A hedge at 0.5 s turns outages and DNS
  stalls into a 1 s answer instead of a hang.
- Check the backup's output format. gpt-oss-120b was fast but often spent its tokens reasoning and returned no
  letter; Gemini returned nothing with reasoning set to `none`.
- In a screen loop, the model is the cheap part. Process start-up (tesseract, adb) and full-frame image work
  cost more than the API calls; keep things loaded and crop early.

## Reproduce

Python 3.11+, Pillow, tesseract 5 for the OCR parts, and matplotlib only for the charts.

```sh
export TRIVIA_QFILE=$PWD/data/sample-questions.jsonl TRIVIA_OUT=$PWD/out
export JEV_KEY_FILE=~/keys/jev OPENROUTER_ENV=~/keys/openrouter.env   # files you create; never commit them

# offline, no keys needed
python3 -I tools/summarize.py                                  # results/summary.json from results/raw
TRIVIA_OUT=results/raw python3 -I src/trivia_flow.py simulate google/gemini-3.1-flash-lite
python3 -I src/screen_ocr.py render && python3 -I src/screen_ocr.py ocr
python3 -I src/ocr_bench.py out/images 8                   # where tesseract time goes
python3 tools/charts.py

# paid API calls (a few cents)
python3 -I src/opentdb_run.py questions.json         # Open Trivia DB JSON, see the script's docstring
python3 -I src/trivia_flow.py bakeoff 100
python3 -I src/trivia_flow.py full jev
python3 -I src/trivia_flow.py full google/gemini-3.1-flash-lite
python3 -I src/trivia_flow.py live google/gemini-3.1-flash-lite 0.15
python3 -I src/screen_ocr.py flow
# phone: see src/termux_setup.sh, then python3 -I src/phone_loop.py sim
```

`bakeoff` and `full` overwrite their files in `$TRIVIA_OUT`. Result fields: `i` question index, `secs`
latency, `pick` chosen index, `ok` correct, `confidence` (Jev), `provider`/`reasoning_tokens` (OpenRouter),
`source` which model answered in the flow, and `*_s` per-stage seconds in the phone run. In
`opentdb-jev.jsonl`, `i` is 1-based.

## Licence

MIT ([`LICENSE`](LICENSE)), © 2026 fatgeek: code, results, charts and this write-up.

The banner illustration was AI-generated with GPT Image 2.6 (via kie.ai) on 2026-12-03; the title text was set in Roboto afterwards.

## Trademarks

Jev™ and TypeSafe™ are trademarks of TypeSafe AI. Gemini and Pixel are trademarks of Google LLC; Claude
of Anthropic; OpenRouter, Mistral, gpt-oss and OpenAI of their respective owners; Jeopardy! is a registered
trademark of Jeopardy Productions, Inc. All other names are the property of their respective owners and are
used here only to identify the products tested. This is an independent benchmark, not affiliated with,
sponsored by or endorsed by any of these companies.
