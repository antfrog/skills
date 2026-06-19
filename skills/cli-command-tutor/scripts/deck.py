#!/usr/bin/env python3
"""deck.py — a tiny, git-friendly spaced-repetition engine for CLI command cards.

The deck is a single JSON file the user keeps in version control. This script does
the deterministic parts (scheduling, due-card selection, schema validation) so the
tutor never has to do date math in its head or risk corrupting the file.

Leitner boxes 1..5 with growing intervals. Correct answer -> move up one box.
Wrong answer -> drop back to box 1. "Due" = last_reviewed + interval(box).

Subcommands:
  init     <deck.json>                         create an empty deck
  validate <deck.json>                         check schema, print a summary
  due      <deck.json> [--tool T] [--limit N] [--today D] [--new-first]
                                               print due cards as JSON (oldest-due first)
  add      <deck.json> --tool T --prompt P --answer A [--note N] [--id ID] [--today D]
                                               add a card (new cards are due immediately)
  review   <deck.json> --id ID --result correct|wrong [--today D]
                                               record a review and reschedule the card
  stats    <deck.json> [--today D]             counts by box/tool and how many are due

All mutating commands rewrite the file in place, pretty-printed and stably sorted
so git diffs stay small and readable.
"""

import argparse
import datetime as dt
import hashlib
import json
import sys

# interval in days for each Leitner box (index 0 unused)
BOX_INTERVALS = {1: 1, 2: 3, 3: 7, 4: 16, 5: 35}
MAX_BOX = 5
SCHEMA_VERSION = 1


def today(args) -> dt.date:
    if getattr(args, "today", None):
        return dt.date.fromisoformat(args.today)
    return dt.date.today()


def load(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        sys.exit(f"deck not found: {path}  (run `init` first)")
    except json.JSONDecodeError as e:
        sys.exit(f"deck is not valid JSON: {e}")
    if not isinstance(data, dict) or "cards" not in data:
        sys.exit("deck is missing a top-level 'cards' list")
    return data


def save(path: str, data: dict) -> None:
    data["cards"].sort(key=lambda c: (c.get("tool", ""), c.get("id", "")))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def make_id(tool: str, prompt: str) -> str:
    h = hashlib.sha1(prompt.strip().encode("utf-8")).hexdigest()[:6]
    return f"{tool}-{h}"


def cmd_init(args):
    deck = {"version": SCHEMA_VERSION, "cards": []}
    save(args.deck, deck)
    print(f"initialized empty deck at {args.deck}")


def cmd_validate(args):
    deck = load(args.deck)
    ids = set()
    for i, c in enumerate(deck["cards"]):
        for field in ("id", "tool", "prompt", "answer", "box", "due"):
            if field not in c:
                sys.exit(f"card {i} missing required field '{field}'")
        if c["id"] in ids:
            sys.exit(f"duplicate card id: {c['id']}")
        ids.add(c["id"])
        if c["box"] not in BOX_INTERVALS:
            sys.exit(f"card {c['id']} has invalid box {c['box']}")
        dt.date.fromisoformat(c["due"])  # raises if malformed
    print(f"OK — {len(deck['cards'])} cards, schema v{deck.get('version')}")


def cmd_due(args):
    deck = load(args.deck)
    now = today(args)
    due = [
        c for c in deck["cards"]
        if dt.date.fromisoformat(c["due"]) <= now
        and (not args.tool or c.get("tool") == args.tool)
    ]
    # never-reviewed cards first if requested, else oldest due date first
    if args.new_first:
        due.sort(key=lambda c: (c.get("reviews", 0) != 0, c["due"]))
    else:
        due.sort(key=lambda c: c["due"])
    if args.limit:
        due = due[: args.limit]
    print(json.dumps(due, ensure_ascii=False, indent=2))


def cmd_add(args):
    deck = load(args.deck)
    now = today(args)
    card_id = args.id or make_id(args.tool, args.prompt)
    existing = {c["id"] for c in deck["cards"]}
    if card_id in existing:
        n = 2
        while f"{card_id}-{n}" in existing:
            n += 1
        card_id = f"{card_id}-{n}"
    card = {
        "id": card_id,
        "tool": args.tool,
        "prompt": args.prompt,
        "answer": args.answer,
        "note": args.note or "",
        "box": 1,
        "due": now.isoformat(),
        "created": now.isoformat(),
        "last_reviewed": None,
        "reviews": 0,
        "misses": 0,
    }
    deck["cards"].append(card)
    save(args.deck, deck)
    print(f"added card '{card_id}' ({args.tool}), due today")


def cmd_review(args):
    deck = load(args.deck)
    now = today(args)
    card = next((c for c in deck["cards"] if c["id"] == args.id), None)
    if card is None:
        sys.exit(f"no card with id '{args.id}'")
    if args.result == "correct":
        card["box"] = min(card["box"] + 1, MAX_BOX)
    else:
        card["box"] = 1
        card["misses"] = card.get("misses", 0) + 1
    card["reviews"] = card.get("reviews", 0) + 1
    card["last_reviewed"] = now.isoformat()
    card["due"] = (now + dt.timedelta(days=BOX_INTERVALS[card["box"]])).isoformat()
    save(args.deck, deck)
    print(f"{args.id}: {args.result} -> box {card['box']}, next due {card['due']}")


def cmd_stats(args):
    deck = load(args.deck)
    now = today(args)
    by_box, by_tool, due_count = {}, {}, 0
    for c in deck["cards"]:
        by_box[c["box"]] = by_box.get(c["box"], 0) + 1
        by_tool[c.get("tool", "?")] = by_tool.get(c.get("tool", "?"), 0) + 1
        if dt.date.fromisoformat(c["due"]) <= now:
            due_count += 1
    print(json.dumps({
        "total": len(deck["cards"]),
        "due_now": due_count,
        "by_box": dict(sorted(by_box.items())),
        "by_tool": dict(sorted(by_tool.items())),
    }, ensure_ascii=False, indent=2))


def build_parser():
    p = argparse.ArgumentParser(description="git-friendly spaced-repetition deck for CLI commands")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init"); s.add_argument("deck"); s.set_defaults(func=cmd_init)

    s = sub.add_parser("validate"); s.add_argument("deck"); s.set_defaults(func=cmd_validate)

    s = sub.add_parser("due")
    s.add_argument("deck")
    s.add_argument("--tool")
    s.add_argument("--limit", type=int)
    s.add_argument("--today")
    s.add_argument("--new-first", action="store_true")
    s.set_defaults(func=cmd_due)

    s = sub.add_parser("add")
    s.add_argument("deck")
    s.add_argument("--tool", required=True)
    s.add_argument("--prompt", required=True)
    s.add_argument("--answer", required=True)
    s.add_argument("--note")
    s.add_argument("--id")
    s.add_argument("--today")
    s.set_defaults(func=cmd_add)

    s = sub.add_parser("review")
    s.add_argument("deck")
    s.add_argument("--id", required=True)
    s.add_argument("--result", required=True, choices=["correct", "wrong"])
    s.add_argument("--today")
    s.set_defaults(func=cmd_review)

    s = sub.add_parser("stats")
    s.add_argument("deck")
    s.add_argument("--today")
    s.set_defaults(func=cmd_stats)
    return p


if __name__ == "__main__":
    args = build_parser().parse_args()
    args.func(args)
