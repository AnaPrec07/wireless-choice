"""
Transcript fetching and text chunking for YouTube videos.

Fetches auto-generated or manual captions via youtube-transcript-api and
produces overlapping text chunks with metadata suitable for vector store
ingestion (Vertex AI Matching Engine, Pinecone, pgvector, etc.).
"""

import logging
import re
from typing import Optional

from youtube_transcript_api import YouTubeTranscriptApi, TranscriptsDisabled, NoTranscriptFound

logger = logging.getLogger(__name__)

# Prefer English; fall back to any available language with translation.
_PREFERRED_LANGS = ["en", "en-US", "en-GB"]


def get_transcript(video_id: str) -> Optional[str]:
    """
    Return the full transcript text for *video_id*, or None if unavailable.

    Tries manual captions first, then auto-generated, then translated English.
    """
    try:
        transcript_list = YouTubeTranscriptApi.list_transcripts(video_id)

        # 1. Manual captions in English
        for lang in _PREFERRED_LANGS:
            try:
                transcript = transcript_list.find_manually_created_transcript([lang])
                return _join_segments(transcript.fetch())
            except Exception:
                pass

        # 2. Auto-generated English
        try:
            transcript = transcript_list.find_generated_transcript(_PREFERRED_LANGS)
            return _join_segments(transcript.fetch())
        except Exception:
            pass

        # 3. Any language translated to English
        for transcript in transcript_list:
            try:
                translated = transcript.translate("en")
                return _join_segments(translated.fetch())
            except Exception:
                continue

    except TranscriptsDisabled:
        logger.debug("Transcripts disabled for %s", video_id)
    except NoTranscriptFound:
        logger.debug("No transcript found for %s", video_id)
    except Exception as exc:
        logger.warning("Transcript fetch error for %s: %s", video_id, exc)

    return None


def _join_segments(segments: list) -> str:
    """Concatenate transcript segment dicts into a single cleaned string."""
    texts = []
    for seg in segments:
        text = seg.get("text", "") if isinstance(seg, dict) else getattr(seg, "text", "")
        texts.append(text.strip())
    raw = " ".join(texts)
    # Collapse multiple spaces / newlines
    return re.sub(r"\s+", " ", raw).strip()


def chunk_transcript(
    text: str,
    video_id: str,
    brand: str,
    model: str,
    chunk_size: int = 800,
    overlap: int = 150,
) -> list[dict]:
    """
    Split *text* into overlapping word-level chunks for vector store ingestion.

    Each chunk dict contains:
        chunk_id     – "<video_id>_<index>" (stable, unique)
        text         – the chunk text
        metadata     – fields to store alongside the embedding

    chunk_size: target number of words per chunk
    overlap:    number of words shared between consecutive chunks
    """
    words = text.split()
    if not words:
        return []

    chunks = []
    step = max(1, chunk_size - overlap)
    idx = 0
    chunk_index = 0

    while idx < len(words):
        chunk_words = words[idx : idx + chunk_size]
        chunks.append({
            "chunk_id": f"{video_id}_{chunk_index}",
            "text": " ".join(chunk_words),
            "metadata": {
                "video_id": video_id,
                "brand": brand,
                "model": model,
                "chunk_index": chunk_index,
            },
        })
        idx += step
        chunk_index += 1

    # Back-fill total_chunks now that we know it
    total = len(chunks)
    for chunk in chunks:
        chunk["metadata"]["total_chunks"] = total

    return chunks
