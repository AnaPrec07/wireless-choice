"""Download 90 days of Wikipedia pageviews to data/pageviews.csv.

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
    title = urllib.parse.quote(article.replace(" ", "_"), safe="")
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
           f"en.wikipedia/all-access/user/{title}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    req = urllib.request.Request(url, headers={"User-Agent": "wireless-choice-prototype/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["items"]


def main():
    with open(DATA / "products.csv", newline="") as f:
        articles = sorted({p["wikipedia_article"] for p in csv.DictReader(f) if p["wikipedia_article"]})
    end = dt.date.today() - dt.timedelta(days=2)
    start = end - dt.timedelta(days=90)
    rows = []
    for article in articles:
        try:
            for item in pageviews(article, start, end):
                day = dt.datetime.strptime(item["timestamp"][:8], "%Y%m%d").date()
                rows.append([article, day.isoformat(), item["views"]])
            print("ok", article)
        except urllib.error.URLError as exc:
            print("skipped", article, exc)
        time.sleep(1)
    if not rows:
        raise SystemExit("No pageviews fetched; data/pageviews.csv left unchanged")
    with open(DATA / "pageviews.csv", "w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["article", "view_date", "views"])
        writer.writerows(rows)


if __name__ == "__main__":
    main()
