<p align="center">
  <img src="assets/banner.jpg" alt="A greyhound sprints with an A-B-C-D answer card past a stopwatch while an owl on a stack of books waits to catch any card it drops. Title: Fast first. Smart second." width="100%">
</p>

<h1 align="center">A fast trivia answerer with a smarter backup</h1>

<p align="center">
  <b>97.0%</b> correct &nbsp;·&nbsp; <b>64 ms</b> median answer &nbsp;·&nbsp; <b>0.91 s</b> from screenshot to tap on a mid-range phone &nbsp;·&nbsp; <b>under $0.10</b> of backup-model calls
</p>

## Why I tried this

I started looking at model routing for an agentic operating system I’m thinking about building.
An agent might pick a tool, check the result and then pick another tool. Half a second doesn’t sound
like much until I have to wait for it at every step.

I wanted to know whether I could let a fast model make most of those calls and still catch its mistakes.
Trivia gave me a simple way to test the idea. Each clue had four choices and a known answer, so I could
measure exactly how much time a second opinion cost and whether it helped.

I called a backup when Jev™ was unsure of its answer or took too long to reply. I later expanded
that experiment to six models and 30 pairings in
[Model Cascade Bench](https://github.com/fatgeek/model-cascade-bench).

## What I found

<div align="center">

| | Jev™ alone | Gemini alone | **Jev, then Gemini if unsure** |
|---|:-:|:-:|:-:|
| accuracy (912 clues) | 93.2% | 96.6% | **97.0%** |
| median latency | 0.062 s | 0.336 s | **0.064 s** |
| share of questions sent to the slow model | 0% | 100% | **~23%** |

</div>

<p align="center">
  <img src="results/charts/flow.svg" alt="Phone screen, screenshot, find boxes and OCR, then Jev (about 60 ms). If Jev's confidence is at least 0.8 and it answered in under 0.5 s, tap its answer; if it is unsure or slow, ask Gemini 3.1 Flash Lite (about 340 ms) and tap that answer." width="820">
</p>

I used Jev™ (TypeSafe™'s `systemone` API at `api.typesafe.ai`) and tested backups on OpenRouter.
The table shows a replay of recorded answers on clean text. I also measured how long the whole process
took on a phone, from capturing the screen and reading the text to tapping an answer.

I ran these tests in late November and early December 2026. Unless I mark a figure as *reported*,
[`tools/summarize.py`](tools/summarize.py) computes it from the per-question files in
[`results/raw/`](results/raw) and writes it to [`results/summary.json`](results/summary.json).

## Short version

- Jev answers in a median of 0.06 to 0.10 s per question, and its confidence is calibrated. At 0.9 or
  above it is right 99% of the time; below 0.3 it is right 38% to 48% of the time on four choices.
- Sending the unsure questions to a backup fixes most of Jev's misses. Jev alone gets 93.2% of 912
  Jeopardy-style clues. Asking Gemini 3.1 Flash Lite whenever Jev is under 0.8 confidence or slower than 0.5 s
  gets 97.0%, at a median of 0.064 s, with about 23% of questions going to the backup.
- The backup also covers outages. With 15% of Jev calls broken on purpose (half of them hanging for 3 s),
  the flow answered 200 of 200, 98% correctly, and never took longer than 0.98 s (*reported*).
- Reading the text off a screen costs time and a little accuracy. Tesseract OCR on rendered screens takes
  1.3 s per screen, and accuracy drops from 97.0% on clean text to 96.7%.
- On a Pixel 4a 5G the whole loop, screenshot to tap, ran at a 2.1 s median and 96.4% accuracy over 912
  screens with no failures. Caching the box positions and running tesseract in-process with the small model
  brought a second full run to a 0.91 s median (p90 1.36 s) at 97.0%. That run asked Gemini at the same time
  as Jev on every screen ("eager" backup), so it made a Gemini call per question, not the ~23% above.
- The OpenRouter calls for the whole experiment cost under $0.10 (*reported*).

## The question sets

1. **Open Trivia DB**, 1,000 mixed 4-choice questions (public, CC BY-SA 4.0). I used these questions for my first Jev run.
2. **912 Jeopardy-style clues**, four-choice trivia clues written as statements ("this city…"), harder than
   Open Trivia DB because many lean on wordplay. The set is not published; see [`data/SCHEMA.md`](data/SCHEMA.md)
   for the format and [`data/sample-questions.jsonl`](data/sample-questions.jsonl) (8 questions written for this
   repo) to run the code. Result files refer to questions only by index.

The prompts in [`src/trivia_flow.py`](src/trivia_flow.py) call each question a "Jeopardy! clue" to describe
its style; the runs used that wording.

## Setup

Jev gets one `choice` question per clue, with the four options as criteria, and returns a pick and a
confidence from 0 to 1.

The OpenRouter backups get `max_tokens` 4 (64 for models that must reason first), temperature 0 and
`provider.sort=latency`, and must reply with a single letter. Gemini needs `reasoning.effort=minimal`; with
`none` it returned empty text.

I scored the original runs with a looser parser that took the first letter from A to D anywhere in
the reply. It would have counted "I don't know" as D. I didn’t save the replies, so I can’t check how
often that happened. The code now accepts only a bare letter (`B`, `(B)`, `B.`) and treats
anything else as unparsed.

For the individual model tests, I made one call at a time over my home broadband connection. I kept the
connections open between calls and measured the round trip from my client.

## Results

### 1. Jev on Open Trivia DB (1,000 questions)

84.2% correct, median 0.097 s, p90 0.122 s, no errors.

![Accuracy by Jev confidence](results/charts/calibration.svg)

<div align="center">

| Jev confidence | Open Trivia DB | Jeopardy-style clues |
|---|---|---|
| 0.0–0.3 | 38% (n=113) | 48% (n=42) |
| 0.3–0.5 | 62% (n=100) | 67% (n=58) |
| 0.5–0.7 | 69% (n=101) | 85% (n=66) |
| 0.7–0.8 | 76% (n=42) | 85% (n=40) |
| 0.8–0.9 | 88% (n=42) | 97% (n=71) |
| 0.9–1.0 | 99.3% (n=602) | 99.5% (n=635) |

</div>

### 2. Choosing a backup: the same 100 clues

![Bake-off](results/charts/bakeoff.svg)

<div align="center">

| model | accuracy | p50 | p90 | notes |
|---|---|---|---|---|
| Jev | 97% | 0.062 s | 0.078 s | |
| google/gemini-3.1-flash-lite | 97% | 0.388 s | 0.520 s | needs `reasoning.effort=minimal` |
| anthropic/claude-haiku-5.5 | 92% | 0.579 s | 0.818 s | |
| mistralai/mistral-small-2603 | 89% | 0.410 s | 0.713 s | one 1.7 s outlier |
| openai/gpt-oss-120b | 78% | 0.312 s | 0.523 s | 19 replies with no letter in 64 tokens |

</div>

I picked Gemini 3.1 Flash Lite as the backup. It matched Jev's accuracy on this sample and was the fastest
of the accurate models.

### 3. All 912 clues, and the escalation policy

<div align="center">

| | accuracy | p50 | p90 | max |
|---|---|---|---|---|
| Jev alone | 93.2% | 0.062 s | 0.077 s | 0.223 s |
| Gemini alone | 96.6% | 0.336 s | 0.440 s | 1.14 s |
| **Jev, then Gemini if conf < 0.8 or > 0.5 s** | **97.0%** | **0.064 s** | 0.412 s | 0.959 s |
| Ask both every time, trust Jev if conf ≥ 0.8 | 97.0% | 0.064 s | 0.347 s | 0.900 s |

</div>

Gemini was right on 49 of Jev's 62 misses. On the 206 clues where Jev's confidence was under 0.8, Jev was
right 72% of the time and Gemini 89%. Asking both every time trims the slow tail but doubles the calls.
I calculated the two policy rows by replaying the recorded runs (`trivia_flow.py simulate`).

![Latency CDF](results/charts/latency-cdf.svg)

**Fault injection** (*reported*, `trivia_flow.py live`). I ran 200 clues through the real `answer()` flow and
made 15% of Jev calls fail. Half failed at once and half hung for 3 s. The system answered 200/200,
got 98% right and took at most 0.98 s.

### 4. From clean text to OCR'd screens

I drew each clue as a 1080×2340 phone screen with Roboto Medium, a clue box and four answer boxes
(see [`src/screen_ocr.py`](src/screen_ocr.py)). I then read it back with the tesseract CLI on a desktop PC.

- Text: 876/912 clues and 3,601/3,648 choices came back exact (*reported*). Errors are mostly `I` read as `|`
  or `l`; one-letter answers failed.
- Accuracy answering from the OCR text: 96.7% (clean text: 97.0%).
- OCR time: median 1.35 s per screen (five tesseract launches, 8 screens processed in parallel on the PC),
  several times longer than the model calls.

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

I recorded the changes for run 2 in my notes. The result files hold only timings.

<div align="center">

| change | stage median, run 1 | run 2 |
|---|---|---|
| reuse box positions while a few edge pixels still match | find boxes 0.55 s | 0.015 s |
| libtesseract in-process via ctypes, 4 MB "fast" English model, 5 crops in parallel | OCR 0.83 s | 0.20 s |
| ask Gemini alongside Jev on every screen ("eager"), not only when Jev is unsure or slow | answer 0.24 s | 0.24 s |
| **whole pipeline, screenshot to tap** | **2.10 s** (p90 2.57) | **0.91 s** (p90 1.36, max 2.61) |

</div>

Run 2 answered 911 of 912 at 97.0%. One screen failed with "layout not found" because the box finder saw no
answer boxes ([issue #1](https://github.com/fatgeek/jev-fallback-bench/issues/1)). The same screen parsed fine in
run 1, so the frame was probably grabbed before the viewer drew it. `phone_loop.py` now retries such a frame once
after 150 ms (rows record `retry` and `first_error`), saves the missed frame as `layout-miss-NNNN.png`, and no longer
drops the cached layout, which in run 2 forced a full scan on the next screen too. A later check on the phone, with
no model calls, found that the viewer's open animation runs about 0.3 s past `am start -W`: frames grabbed at once
had no layout, frames grabbed 0.5 s later all did, and the retry recovered every early frame. The cached-layout check
rejected the mid-animation frames. I still don’t know why run 2 missed only one screen in 912. Jev answered 682 at 99.3%,
Gemini 225 at 90.7%, and 4 were late Jev answers (3 right). Most of the remaining time goes to the screenshot
(0.34 s, a 10 MB raw frame) and the answer (0.24 s).

*Reported:* on the phone, tesseract CLI startup alone took 0.26 s with the 23 MB standard model. Asking Gemini
at the same time as Jev ("eager" backup) cut 10 slow clues from 2.95 s to 1.82 s in a desktop test.

**Selective versus eager.** The ~23% figure is the clean-text policy replay: Gemini is asked only when Jev is
under 0.8 confidence or slower than 0.5 s. Phone run 1 was selective. Phone run 2 was eager: one Gemini call
for every screen (912), with Gemini's answer used on 225. In the results, `source` says which model's answer
was used, not how many calls were made. `src/termux_setup.sh` sets `TRIVIA_EAGER=1` to match run 2; set it
to `0` for selective calls. New phone runs record the setting in each row's `eager` field.

## Lessons

- Jev’s confidence score helped me decide which questions were worth sending to Gemini. I could use Jev
  alone on most clues and let Gemini catch many of the mistakes on the rest.
- Give the fast path a time limit as well as a confidence limit. With a 0.5 s hedge, an outage or a DNS
  stall costs about 1 s instead of hanging the loop.
- Check what the backup sends back. gpt-oss-120b was fast but often spent its tokens reasoning and returned
  no letter; Gemini returned nothing with reasoning set to `none`.
- In a screen loop the model is the cheap part. Process start-up (tesseract, adb) and full-frame image work
  cost more than the API calls, so keep things loaded and crop early.

## Reproduce

Python 3.11+, Pillow, tesseract 5 for the OCR parts, and fontTools with brotli (`fonttools[woff]`) only for the charts.

```sh
export TRIVIA_QFILE=$PWD/data/sample-questions.jsonl TRIVIA_OUT=$PWD/out
export JEV_KEY_FILE=~/keys/jev OPENROUTER_ENV=~/keys/openrouter.env   # files you create; never commit them

# offline, no keys needed
python3 -I tests/test_flow.py                                  # answer-flow fault checks (stubbed models)
python3 -I tests/test_ocr_lib.py                               # OCR workers vs. libtesseract set-up (faked library)
python3 -I tests/test_layout.py                                # missed-layout retry and layout cache (drawn frames)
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

The web fonts in [`docs/fonts/`](docs/fonts) are not covered by the MIT licence. They are under the SIL Open
Font License 1.1; the notices and licence text are beside them (see [`docs/fonts/README.md`](docs/fonts/README.md)).

The banner illustration was AI-generated with GPT Image 2.6 (via kie.ai) on 2026-12-03; the title text was set in Roboto afterwards.

## Trademarks

Jev™ and TypeSafe™ are trademarks of TypeSafe AI. Gemini and Pixel are trademarks of Google LLC; Claude
of Anthropic; OpenRouter, Mistral, gpt-oss and OpenAI of their respective owners; Jeopardy! is a registered
trademark of Jeopardy Productions, Inc. All other names are the property of their respective owners and are
used here only to identify the products tested. This is an independent benchmark, not affiliated with,
sponsored by or endorsed by any of these companies.
