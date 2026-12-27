"""Download 90 days of Wikipedia pageviews, unparsed, to data/pageviews_raw.jsonl.

Runs on your machine (or a scheduled CI job): this workspace's serverless compute
could not reach the Wikimedia API.
"""
import csv
import datetime as dt
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def pageviews(article, start, end):
    """Return (request_key, raw response body)."""
    title = urllib.parse.quote(article.replace(" ", "_"), safe="")
    key = ("metrics/pageviews/per-article/en.wikipedia/all-access/user/"
           f"{title}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    req = urllib.request.Request("https://wikimedia.org/api/rest_v1/" + key,
                                 headers={"User-Agent": "wireless-choice-prototype/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return key, resp.read().decode()


def main():
    with open(DATA / "product_external.csv", newline="") as f:
        articles = sorted({r["external_id"] for r in csv.DictReader(f)
                           if r["source_id"] == "wikipedia_pageviews"})
    end = dt.date.today() - dt.timedelta(days=2)
    start = end - dt.timedelta(days=90)
    rows = []
    for article in articles:
        try:
            key, body = pageviews(article, start, end)
            rows.append({"source_id": "wikipedia_pageviews", "request_key": key,
                         "external_id": article, "payload": body,
                         "ingested_at": dt.datetime.now(dt.timezone.utc).isoformat()})
            print("ok", article)
        except urllib.error.URLError as exc:
            print("skipped", article, exc)
        time.sleep(1)
    if not rows:
        raise SystemExit("No pageviews fetched; data/pageviews_raw.jsonl left unchanged")
    with open(DATA / "pageviews_raw.jsonl", "w") as f:
        f.writelines(json.dumps(row) + "\n" for row in rows)


if __name__ == "__main__":
    main()
