"""
Google Trends extraction tool for use with a Claude agent (tool_use API).

Tool schema + handler that an agent can call to pull interest-over-time
and related-queries data from Google Trends via pytrends.
"""

import json
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from pytrends.request import TrendReq

# ---------------------------------------------------------------------------
# Tool schema (passed to the Claude API as part of `tools`)
# ---------------------------------------------------------------------------

TOOL_DEFINITION = {
    "name": "extract_google_trends",
    "description": (
        "Extract Google Trends data for a list of keywords. "
        "Returns interest-over-time scores and related queries "
        "(both top and rising) for the given search terms. "
        "Optionally saves the results to the project data directory."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "keywords": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "List of search keywords to analyse (max 5, as per "
                    "Google Trends API limit). "
                    "Example: ['wireless headphones', 'bluetooth earbuds']"
                ),
            },
            "timeframe": {
                "type": "string",
                "description": (
                    "Time range for the data. Use Google Trends timeframe "
                    "strings such as 'today 12-m', 'today 3-m', "
                    "'today 5-y', or 'all'. Default: 'today 12-m'."
                ),
                "default": "today 12-m",
            },
            "geo": {
                "type": "string",
                "description": (
                    "Geographic region code (e.g. 'US', 'GB', ''). "
                    "Empty string means worldwide. Default: ''."
                ),
                "default": "",
            },
            "category": {
                "type": "integer",
                "description": (
                    "Google Trends category ID to restrict results. "
                    "0 means all categories. Default: 0."
                ),
                "default": 0,
            },
            "save_to_disk": {
                "type": "boolean",
                "description": (
                    "If true, saves top and rising query CSVs under "
                    "src/data/automated/<year>/<slug>/. Default: false."
                ),
                "default": False,
            },
        },
        "required": ["keywords"],
    },
}


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

def _slugify(text: str) -> str:
    return text.lower().replace(" ", "_")


def extract_google_trends(
    keywords: list[str],
    timeframe: str = "today 12-m",
    geo: str = "",
    category: int = 0,
    save_to_disk: bool = False,
) -> dict:
    """
    Pull Google Trends data for *keywords* and return a structured dict.

    Returns
    -------
    dict with keys:
        keywords        – the queried keywords
        timeframe       – the timeframe used
        geo             – the geo filter used
        interest_over_time – list of {date, <kw1>, <kw2>, ...} records
        related_queries – dict keyed by keyword, each with 'top' and
                          'rising' lists of {query, value} records
        saved_paths     – list of file paths written (empty if save_to_disk=False)
        error           – None on success, error message string on failure
    """
    result: dict = {
        "keywords": keywords,
        "timeframe": timeframe,
        "geo": geo,
        "interest_over_time": [],
        "related_queries": {},
        "saved_paths": [],
        "error": None,
    }

    if not keywords:
        result["error"] = "No keywords provided."
        return result

    if len(keywords) > 5:
        result["error"] = "Google Trends supports at most 5 keywords per request."
        return result

    try:
        pytrends = TrendReq(hl="en-US", tz=360)
        pytrends.build_payload(
            keywords,
            cat=category,
            timeframe=timeframe,
            geo=geo,
            gprop="",
        )

        # --- interest over time ---
        iot_df = pytrends.interest_over_time()
        if not iot_df.empty:
            iot_df = iot_df.drop(columns=["isPartial"], errors="ignore")
            iot_df.index = iot_df.index.strftime("%Y-%m-%d")
            result["interest_over_time"] = iot_df.reset_index().rename(
                columns={"index": "date"}
            ).to_dict(orient="records")

        # --- related queries ---
        related_raw = pytrends.related_queries()
        for kw in keywords:
            kw_data = related_raw.get(kw, {}) or {}
            top_df = kw_data.get("top")
            rising_df = kw_data.get("rising")
            result["related_queries"][kw] = {
                "top": top_df.to_dict(orient="records") if top_df is not None else [],
                "rising": rising_df.to_dict(orient="records") if rising_df is not None else [],
            }

        # --- optional persistence ---
        if save_to_disk:
            year = datetime.now().year
            slug = _slugify(keywords[0])
            base = (
                Path(__file__).resolve().parents[1]
                / "data" / "automated" / str(year) / slug
            )
            base.mkdir(parents=True, exist_ok=True)

            for kw in keywords:
                kw_slug = _slugify(kw)
                for query_type in ("top", "rising"):
                    records = result["related_queries"][kw][query_type]
                    if records:
                        df = pd.DataFrame(records)
                        path = base / f"{kw_slug}_{query_type}.csv"
                        df.to_csv(path, index=False)
                        result["saved_paths"].append(str(path))

            if result["interest_over_time"]:
                iot_path = base / f"{'_'.join(_slugify(k) for k in keywords)}_interest_over_time.csv"
                pd.DataFrame(result["interest_over_time"]).to_csv(iot_path, index=False)
                result["saved_paths"].append(str(iot_path))

    except Exception as exc:
        result["error"] = str(exc)

    return result


# ---------------------------------------------------------------------------
# Agent tool dispatcher
# ---------------------------------------------------------------------------

def handle_tool_call(tool_name: str, tool_input: dict) -> str:
    """
    Dispatch a tool_use call from a Claude agent response.

    Parameters
    ----------
    tool_name   : the `name` field from the tool_use content block
    tool_input  : the `input` dict from the tool_use content block

    Returns
    -------
    JSON string to pass back as the tool_result content.
    """
    if tool_name != "extract_google_trends":
        return json.dumps({"error": f"Unknown tool: {tool_name}"})

    result = extract_google_trends(
        keywords=tool_input.get("keywords", []),
        timeframe=tool_input.get("timeframe", "today 12-m"),
        geo=tool_input.get("geo", ""),
        category=tool_input.get("category", 0),
        save_to_disk=tool_input.get("save_to_disk", False),
    )
    return json.dumps(result, default=str)


# ---------------------------------------------------------------------------
# Quick smoke-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    sample = extract_google_trends(
        keywords=["wireless headphones", "bluetooth earbuds"],
        timeframe="today 3-m",
        geo="US",
    )
    if sample["error"]:
        print("Error:", sample["error"])
    else:
        print("Interest over time rows:", len(sample["interest_over_time"]))
        for kw, qdata in sample["related_queries"].items():
            print(f"  {kw} — top queries: {len(qdata['top'])}, rising: {len(qdata['rising'])}")
