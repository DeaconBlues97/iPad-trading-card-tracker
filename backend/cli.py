#!/usr/bin/env python3
"""Command-line test harness for the card tracker backend.

Examples:
    python cli.py ingest-mtg
    python cli.py ingest-pokemon
    python cli.py match --game mtg --set-code lea --number 232 --name "Black Lotus"
    python cli.py search --game pokemon "charizard"
    python cli.py identify photos/IMG_0001.jpg photos/IMG_0002.jpg
"""
import argparse
import json
import sys


def cmd_ingest_mtg(args):
    from app.carddb import scryfall
    scryfall.ingest()


def cmd_ingest_pokemon(args):
    from app.carddb import pokemon
    pokemon.ingest()


def cmd_match(args):
    from app.carddb import matcher
    results = matcher.match(
        game=args.game,
        name=args.name,
        set_code=args.set_code,
        collector_number=args.number,
    )
    print(json.dumps(results, indent=2))


def cmd_search(args):
    from app.carddb import matcher
    print(json.dumps(matcher.search(args.game, args.query), indent=2))


def cmd_identify(args):
    from app.identify import pipeline
    for path in args.photos:
        print(f"=== {path} ===", file=sys.stderr)
        result = pipeline.identify_photo(path, game_hint=args.game)
        print(json.dumps(result, indent=2))


def main():
    p = argparse.ArgumentParser(description="Card tracker CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ingest-mtg", help="Download + cache Scryfall bulk data").set_defaults(
        func=cmd_ingest_mtg
    )
    sub.add_parser("ingest-pokemon", help="Download + cache Pokemon TCG card list").set_defaults(
        func=cmd_ingest_pokemon
    )

    m = sub.add_parser("match", help="Match fields against the local catalog")
    m.add_argument("--game", required=True, choices=["mtg", "pokemon"])
    m.add_argument("--name")
    m.add_argument("--set-code")
    m.add_argument("--number")
    m.set_defaults(func=cmd_match)

    s = sub.add_parser("search", help="Name search against the local catalog")
    s.add_argument("--game", required=True, choices=["mtg", "pokemon"])
    s.add_argument("query")
    s.set_defaults(func=cmd_search)

    i = sub.add_parser("identify", help="Run the full photo identification pipeline")
    i.add_argument("photos", nargs="+")
    i.add_argument("--game", choices=["mtg", "pokemon"], help="Optional game hint")
    i.set_defaults(func=cmd_identify)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
