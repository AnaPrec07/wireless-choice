"""
YouTube Data API v3 wrapper.

Handles video search and metadata enrichment. Uses a simple API key (no OAuth)
because we only need public read access.

Set YOUTUBE_API_KEY in your environment or in a .env file at the project root.
"""

import os
import logging
from datetime import datetime, timezone
from pathlib import Path

import googleapiclient.discovery
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")

logger = logging.getLogger(__name__)

_API_KEY_FILE = Path(__file__).resolve().parents[3] / "youtube_api_key.txt"


def _load_api_key() -> str:
    key = os.getenv("YOUTUBE_API_KEY")
    if key:
        return key.strip()
    if _API_KEY_FILE.exists():
        return _API_KEY_FILE.read_text().strip()
    raise EnvironmentError(
        "YouTube API key not found. Set YOUTUBE_API_KEY env var or create youtube_api_key.txt."
    )


class YouTubeClient:
    """Thin wrapper around the YouTube Data API v3 search and videos endpoints."""

    def __init__(self, api_key: str | None = None):
        key = api_key or _load_api_key()
        self._youtube = googleapiclient.discovery.build(
            "youtube", "v3", developerKey=key, cache_discovery=False
        )

    def search_videos(
        self,
        query: str,
        max_results: int = 20,
        order: str = "relevance",
        published_after: str | None = None,
    ) -> list[dict]:
        """
        Search YouTube for videos matching *query*.

        Returns a list of lightweight video dicts containing only the fields
        available from the search endpoint (no view counts — use enrich_videos
        afterward for those).

        published_after: RFC 3339 timestamp string, e.g. "2022-01-01T00:00:00Z"
        order: "relevance" | "viewCount" | "date"
        """
        params: dict = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "maxResults": min(max_results, 50),
            "order": order,
            "relevanceLanguage": "en",
            "videoCaption": "closedCaption",  # only videos with captions
        }
        if published_after:
            params["publishedAfter"] = published_after

        try:
            response = self._youtube.search().list(**params).execute()
        except Exception as exc:
            logger.error("YouTube search failed for query %r: %s", query, exc)
            return []

        results = []
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            video_id = item.get("id", {}).get("videoId")
            if not video_id:
                continue
            results.append({
                "video_id": video_id,
                "title": snippet.get("title", ""),
                "channel": snippet.get("channelTitle", ""),
                "url": f"https://www.youtube.com/watch?v={video_id}",
                "publish_date": snippet.get("publishedAt", "")[:10],  # YYYY-MM-DD
                "description_snippet": snippet.get("description", "")[:300],
            })

        logger.info("Search %r → %d results", query, len(results))
        return results

    def enrich_videos(self, video_ids: list[str]) -> dict[str, dict]:
        """
        Fetch full statistics + content details for a batch of video IDs.

        Returns a dict keyed by video_id with view_count, like_count, duration.
        Batches requests in groups of 50 (API limit).
        """
        enriched: dict[str, dict] = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            try:
                response = (
                    self._youtube.videos()
                    .list(
                        part="statistics,contentDetails",
                        id=",".join(batch),
                    )
                    .execute()
                )
            except Exception as exc:
                logger.error("Videos.list failed for batch %s: %s", batch, exc)
                continue

            for item in response.get("items", []):
                vid = item["id"]
                stats = item.get("statistics", {})
                content = item.get("contentDetails", {})
                enriched[vid] = {
                    "view_count": int(stats.get("viewCount", 0)),
                    "like_count": int(stats.get("likeCount", 0)),
                    "comment_count": int(stats.get("commentCount", 0)),
                    "duration_iso": content.get("duration", ""),
                }

        return enriched

    def get_videos_for_model(
        self,
        search_query: str,
        max_results: int = 20,
        published_after: str | None = None,
    ) -> list[dict]:
        """
        Combined search + enrichment: returns up to max_results fully populated
        video metadata dicts, sorted by view count descending.
        """
        videos = self.search_videos(
            search_query, max_results=max_results, published_after=published_after
        )
        if not videos:
            return []

        video_ids = [v["video_id"] for v in videos]
        stats = self.enrich_videos(video_ids)

        for v in videos:
            extra = stats.get(v["video_id"], {})
            v["view_count"] = extra.get("view_count", 0)
            v["like_count"] = extra.get("like_count", 0)
            v["comment_count"] = extra.get("comment_count", 0)
            v["duration_iso"] = extra.get("duration_iso", "")
            v["fetched_at"] = datetime.now(timezone.utc).isoformat()

        videos.sort(key=lambda v: v["view_count"], reverse=True)
        return videos
