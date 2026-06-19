# Deck format & scheduling reference

You normally interact with the deck through `scripts/deck.py`, not by editing JSON
by hand. This file documents the format so you can reason about edge cases.

## File schema

```json
{
  "version": 1,
  "cards": [
    {
      "id": "kubectl-eeecc4",          // "<tool>-<6charhash>"; stable per prompt
      "tool": "kubectl",               // grouping/filtering key
      "prompt": "회상을 유도하는 질문",   // what the user is asked during a quiz
      "answer": "정답 명령어",            // revealed after they attempt recall
      "note": "한 줄 멘탈모델/주의점",     // optional; shown with the answer
      "box": 1,                        // Leitner box, 1..5
      "due": "2026-06-19",             // ISO date; card is reviewable when due <= today
      "created": "2026-06-19",
      "last_reviewed": null,           // ISO date or null if never reviewed
      "reviews": 0,                    // total times reviewed
      "misses": 0                      // total wrong answers (weak-spot signal)
    }
  ]
}
```

Cards are stored sorted by `(tool, id)` so git diffs are stable and readable.

## Scheduling (Leitner)

| box | interval (days) |
|-----|-----------------|
| 1   | 1               |
| 2   | 3               |
| 3   | 7               |
| 4   | 16              |
| 5   | 35              |

- **Correct** → `box = min(box+1, 5)`, `due = today + interval(new box)`.
- **Wrong** → `box = 1`, `due = today + 1`, `misses += 1`.
- **New card** → `box = 1`, `due = today` (reviewable immediately).

A card is "due" when `due <= today`. `deck.py due` returns due cards oldest-first;
`--new-first` floats never-reviewed cards (`reviews == 0`) to the top.

## Design intent

The format is deliberately boring and flat: one card = one object, dates as plain
ISO strings, no nested scheduling state. That keeps it diffable in a PR, portable
across machines, and easy to eyeball. `misses` is the cheap signal for "what does
this engineer keep getting wrong" — high-miss cards are the ones worth a better
mental model, not just another repetition.
