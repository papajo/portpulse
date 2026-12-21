# Event extractor eval set

`articles.jsonl`: 30 hand-written articles. **All are fictional.** Places are real,
but every event, date and quote is made up for testing. URLs point to example.com.

- 23 articles expect one or more events (24 events in total); 7 expect none
  (good news, history, talks with no action, a strike that is already over).
- Each expected event has `type`, `place_code`, `start` (date), `severity` (1-5) and
  `also_ok` (other types that are fair answers, e.g. a grounding can be `accident` or `closure`).

Run it (needs `NEBIUS_API_KEY` in `.env`; 30 short calls, well under $0.01):

```bash
uv run portpulse eval                      # extract with Nemotron, save predictions, print scores
uv run portpulse eval --predictions eval/out/predictions.jsonl   # re-score saved output, no API calls
```

Scores: precision / recall / F1 on (place, type) matches, plus how often severity is
within 1 and the start date within 2 days for matched events.
