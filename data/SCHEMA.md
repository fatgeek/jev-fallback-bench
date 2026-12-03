# Question file schema

One JSON object per line (`.jsonl`):

| field | type | meaning |
|---|---|---|
| `question` | string | the clue or question text, sent as-is |
| `choices` | array of 4 strings | the options, in display order; must be distinct |
| `correct_index` | int 0-3 | index of the right answer in `choices` |

Extra fields are ignored. `sample-questions.jsonl` holds 8 questions written for this repo so the code runs
without the private set. Results files refer to questions only by their line index `i` (0-based).

## The set used for the results

912 Jeopardy-style four-choice trivia clues, in the schema above. The set is not published; the sample file
shows the format.

Any 4-choice set in this schema works; the Open Trivia DB (CC BY-SA 4.0) is a free source.
