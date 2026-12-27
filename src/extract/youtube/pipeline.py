"""
YouTube headphone review data extraction pipeline.

Incremental by design: already-processed video IDs are tracked in a manifest
file so re-runs only process new videos. Output is written as newline-delimited
JSON (one record per line) which is easy to append to and load into BigQuery or
a vector store.

Output files (under src/data/youtube/):
    reviews.ndjson         — all processed records (append-only)
    manifest.json          — set of already-processed video IDs

Record schema (one per video):
    brand, model,
    video_id, title, channel, url,
    view_count, like_count, comment_count, duration_iso, publish_date, fetched_at,
    transcript_available,
    review_attributes: { sound_quality, comfort, battery_life, build_quality,
                         price_value, pros, cons, overall_sentiment, sentiment_score, parser }
    text_chunks: [ { chunk_id, text, metadata: { video_id, brand, model,
                                                  chunk_index, total_chunks } } ]
"""

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from .models import HEADPHONE_CATALOG
from .youtube_client import YouTubeClient
from .transcript_fetcher import get_transcript, chunk_transcript
from .review_parser import parse_review

logger = logging.getLogger(__name__)

_DATA_DIR = Path(__file__).resolve().parents[3] / "src" / "data" / "youtube"
_REVIEWS_FILE = _DATA_DIR / "reviews.ndjson"
_MANIFEST_FILE = _DATA_DIR / "manifest.json"


# ---------------------------------------------------------------------------
# Manifest helpers (tracks which video IDs have been processed)
# ---------------------------------------------------------------------------

def _load_manifest() -> set[str]:
    if _MANIFEST_FILE.exists():
        return set(json.loads(_MANIFEST_FILE.read_text()))
    return set()


def _save_manifest(processed: set[str]) -> None:
    _MANIFEST_FILE.write_text(json.dumps(sorted(processed), indent=2))


# ---------------------------------------------------------------------------
# Record builder
# ---------------------------------------------------------------------------

def _build_record(
    video: dict,
    brand: str,
    model: str,
    transcript: str | None,
    use_claude: bool,
) -> dict:
    chunks: list[dict] = []
    review_attributes: dict = {}

    if transcript:
        review_attributes = parse_review(transcript, brand, model, use_claude=use_claude)
        chunks = chunk_transcript(
            transcript,
            video_id=video["video_id"],
            brand=brand,
            model=model,
        )
    else:
        review_attributes = {
            "sound_quality": None,
            "comfort": None,
            "battery_life": None,
            "build_quality": None,
            "price_value": None,
            "pros": [],
            "cons": [],
            "overall_sentiment": None,
            "sentiment_score": None,
            "parser": "none",
        }

    return {
        "brand": brand,
        "model": model,
        "video_id": video["video_id"],
        "title": video["title"],
        "channel": video["channel"],
        "url": video["url"],
        "view_count": video.get("view_count", 0),
        "like_count": video.get("like_count", 0),
        "comment_count": video.get("comment_count", 0),
        "duration_iso": video.get("duration_iso", ""),
        "publish_date": video.get("publish_date", ""),
        "fetched_at": video.get("fetched_at", datetime.now(timezone.utc).isoformat()),
        "transcript_available": transcript is not None,
        "review_attributes": review_attributes,
        "text_chunks": chunks,
    }


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run(
    catalog: list[dict] | None = None,
    max_videos_per_model: int = 20,
    use_claude: bool = True,
    published_after: str | None = None,
    api_key: str | None = None,
    delay_between_requests: float = 1.0,
) -> list[dict]:
    """
    Run the full extraction pipeline.

    Parameters
    ----------
    catalog:
        List of {brand, model, search_query} dicts. Defaults to HEADPHONE_CATALOG.
    max_videos_per_model:
        How many YouTube videos to retrieve per headphone model.
    use_claude:
        If True, parse review attributes with Claude (needs ANTHROPIC_API_KEY).
        If False, use the heuristic parser.
    published_after:
        ISO 8601 date string (e.g. "2023-01-01T00:00:00Z") to filter older videos.
    api_key:
        YouTube API key override (falls back to env var / youtube_api_key.txt).
    delay_between_requests:
        Seconds to sleep between transcript + parse calls to be API-friendly.

    Returns
    -------
    List of newly processed records (not the full historical set).
    """
    _DATA_DIR.mkdir(parents=True, exist_ok=True)

    catalog = catalog or HEADPHONE_CATALOG
    processed_ids = _load_manifest()
    client = YouTubeClient(api_key=api_key)
    new_records: list[dict] = []

    for entry in catalog:
        brand = entry["brand"]
        model = entry["model"]
        query = entry["search_query"]

        logger.info("Processing: %s %s", brand, model)
        videos = client.get_videos_for_model(
            query,
            max_results=max_videos_per_model,
            published_after=published_after,
        )

        for video in videos:
            vid = video["video_id"]
            if vid in processed_ids:
                logger.debug("Skipping already-processed video %s", vid)
                continue

            logger.info("  → %s | %s | %s views", vid, video["title"][:60], video.get("view_count", 0))

            transcript = get_transcript(vid)
            if not transcript:
                logger.info("    No transcript available")

            record = _build_record(video, brand, model, transcript, use_claude)
            _append_record(record)
            processed_ids.add(vid)
            new_records.append(record)
            _save_manifest(processed_ids)

            time.sleep(delay_between_requests)

    logger.info("Pipeline complete. %d new records written.", len(new_records))
    return new_records


def _append_record(record: dict) -> None:
    """Append a single record as a JSON line to reviews.ndjson."""
    with _REVIEWS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


# ---------------------------------------------------------------------------
# Reader utilities
# ---------------------------------------------------------------------------

def iter_records() -> Iterator[dict]:
    """Iterate over all previously saved records from reviews.ndjson."""
    if not _REVIEWS_FILE.exists():
        return
    with _REVIEWS_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


def load_all_records() -> list[dict]:
    """Load all records into memory as a list."""
    return list(iter_records())


def load_text_chunks_for_vector_store() -> list[dict]:
    """
    Return all text chunks across all records — ready for embedding and
    ingestion into a vector store (Vertex AI, BigQuery, Pinecone, etc.).

    Each item: { chunk_id, text, metadata: { video_id, brand, model,
                                              chunk_index, total_chunks,
                                              title, channel, url,
                                              view_count, publish_date } }
    """
    chunks = []
    for record in iter_records():
        extra_meta = {
            "title": record["title"],
            "channel": record["channel"],
            "url": record["url"],
            "view_count": record["view_count"],
            "publish_date": record["publish_date"],
            "overall_sentiment": record["review_attributes"].get("overall_sentiment"),
        }
        for chunk in record.get("text_chunks", []):
            enriched = dict(chunk)
            enriched["metadata"] = {**chunk["metadata"], **extra_meta}
            chunks.append(enriched)
    return chunks
