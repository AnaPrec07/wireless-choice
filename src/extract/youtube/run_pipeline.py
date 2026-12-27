"""
CLI entry point for the YouTube headphone review pipeline.

Usage examples:

    # Full run, all models, Claude parsing
    python -m src.extract.youtube.run_pipeline

    # Heuristic parser only (no Anthropic key needed)
    python -m src.extract.youtube.run_pipeline --no-claude

    # Only Sony models, last 6 months, max 10 videos each
    python -m src.extract.youtube.run_pipeline \
        --brands Sony \
        --published-after 2024-01-01 \
        --max-videos 10

    # Preview the saved chunks ready for vector store
    python -m src.extract.youtube.run_pipeline --show-chunks
"""

import argparse
import json
import logging
import sys
from datetime import datetime, timezone

from .models import HEADPHONE_CATALOG
from .pipeline import run, load_all_records, load_text_chunks_for_vector_store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(message)s",
    datefmt="%H:%M:%S",
)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="YouTube headphone review pipeline")
    p.add_argument(
        "--brands",
        nargs="+",
        metavar="BRAND",
        help="Only process these brands (e.g. --brands Sony Bose Apple). Defaults to all.",
    )
    p.add_argument(
        "--models",
        nargs="+",
        metavar="MODEL",
        help="Only process these model names (e.g. --models 'WH-1000XM5'). Defaults to all.",
    )
    p.add_argument(
        "--max-videos",
        type=int,
        default=20,
        metavar="N",
        help="Max YouTube videos to fetch per model (default: 20).",
    )
    p.add_argument(
        "--published-after",
        metavar="DATE",
        help="Only include videos published after this date (YYYY-MM-DD).",
    )
    p.add_argument(
        "--no-claude",
        action="store_true",
        help="Use heuristic parser instead of Claude (no API key needed).",
    )
    p.add_argument(
        "--delay",
        type=float,
        default=1.0,
        metavar="SECONDS",
        help="Delay between API calls (default: 1.0s).",
    )
    p.add_argument(
        "--show-chunks",
        action="store_true",
        help="Print a sample of saved vector store chunks and exit.",
    )
    p.add_argument(
        "--show-records",
        action="store_true",
        help="Print all saved records as pretty JSON and exit.",
    )
    return p.parse_args()


def _build_catalog(brands: list[str] | None, models: list[str] | None) -> list[dict]:
    catalog = HEADPHONE_CATALOG
    if brands:
        brands_lower = {b.lower() for b in brands}
        catalog = [e for e in catalog if e["brand"].lower() in brands_lower]
    if models:
        models_lower = {m.lower() for m in models}
        catalog = [e for e in catalog if e["model"].lower() in models_lower]
    if not catalog:
        print("ERROR: No catalog entries match the specified --brands/--models filters.", file=sys.stderr)
        sys.exit(1)
    return catalog


def _to_rfc3339(date_str: str) -> str:
    """Convert YYYY-MM-DD to RFC 3339 UTC timestamp expected by YouTube API."""
    return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc).isoformat()


def main() -> None:
    args = _parse_args()

    if args.show_chunks:
        chunks = load_text_chunks_for_vector_store()
        print(f"Total chunks: {len(chunks)}")
        for chunk in chunks[:3]:
            print(json.dumps(chunk, indent=2, ensure_ascii=False))
        return

    if args.show_records:
        records = load_all_records()
        print(f"Total records: {len(records)}")
        print(json.dumps(records, indent=2, ensure_ascii=False, default=str))
        return

    catalog = _build_catalog(args.brands, args.models)
    published_after = _to_rfc3339(args.published_after) if args.published_after else None

    new_records = run(
        catalog=catalog,
        max_videos_per_model=args.max_videos,
        use_claude=not args.no_claude,
        published_after=published_after,
        delay_between_requests=args.delay,
    )

    print(f"\nDone. {len(new_records)} new records added.")
    if new_records:
        print("Sample record (review attributes):")
        sample = new_records[0]
        print(json.dumps({
            "brand": sample["brand"],
            "model": sample["model"],
            "title": sample["title"],
            "url": sample["url"],
            "view_count": sample["view_count"],
            "transcript_available": sample["transcript_available"],
            "review_attributes": sample["review_attributes"],
            "text_chunks_count": len(sample["text_chunks"]),
        }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
