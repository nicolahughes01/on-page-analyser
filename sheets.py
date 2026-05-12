import json
from datetime import datetime
import gspread
from google.oauth2.service_account import Credentials


SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _get_client(creds_source) -> gspread.Client:
    """Accept a dict, Streamlit AttrDict, or JSON string."""
    if isinstance(creds_source, str):
        creds_info = json.loads(creds_source)
    else:
        creds_info = dict(creds_source)
    creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
    return gspread.authorize(creds)


def _safe(value):
    """Convert a value to something Sheets can accept."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return value


def export_to_sheets(
    scraped_data: list,
    analysis: dict,
    keyword: str,
    client_url: str,
    spreadsheet_url: str,
    creds_source,
) -> str:
    gc = _get_client(creds_source)
    spreadsheet = gc.open_by_url(spreadsheet_url)

    tab_name = f"{keyword[:28]} – {datetime.now().strftime('%d %b %Y')}"

    # Replace existing tab with same name
    try:
        spreadsheet.del_worksheet(spreadsheet.worksheet(tab_name))
    except gspread.WorksheetNotFound:
        pass

    ws = spreadsheet.add_worksheet(title=tab_name, rows=300, cols=20)

    url_analyses = {a["url"]: a for a in analysis.get("url_analyses", [])}
    gaps = analysis.get("competitive_gaps", {})

    def norm(u):
        return u.strip().rstrip("/").lower()

    rows = []

    # ── Header ──────────────────────────────────────────────────────────────
    rows += [
        [f"SEO & GEO Content Analysis — Keyword: {keyword}"],
        [f"Date: {datetime.now().strftime('%d %B %Y %H:%M')}"],
        [f"Client URL: {client_url}"],
        [],
    ]

    # ── Summary table ────────────────────────────────────────────────────────
    rows.append(["SUMMARY"])
    rows.append([
        "URL", "Type", "Word Count", "SEO Score", "GEO Score",
        "FAQ Count", "FAQ Schema?", "Lists?", "Tables?", "Video?", "Schema Types",
    ])
    for item in scraped_data:
        if item["status"] != "success":
            continue
        url = item["url"]
        a = url_analyses.get(url, {})
        is_client = norm(url) == norm(client_url)
        rows.append([
            url,
            "CLIENT" if is_client else "Competitor",
            item.get("word_count", 0),
            a.get("seo_score", ""),
            a.get("geo_score", ""),
            len(item.get("faqs", [])),
            "Yes" if item.get("has_faq_schema") else "No",
            "Yes" if item.get("has_lists") else "No",
            "Yes" if item.get("has_tables") else "No",
            "Yes" if item.get("has_video") else "No",
            _safe(item.get("schema_types", [])),
        ])

    rows.append([])

    # ── Content structure ────────────────────────────────────────────────────
    rows.append(["CONTENT STRUCTURE"])
    rows.append([
        "URL", "Meta Title", "Meta Description",
        "H1", "H2 Count", "H3 Count",
        "Paragraphs", "Internal Links", "External Links",
    ])
    for item in scraped_data:
        if item["status"] != "success":
            continue
        h = item.get("headings", {})
        rows.append([
            item["url"],
            item.get("title", ""),
            item.get("meta_description", ""),
            _safe(h.get("h1", [])),
            len(h.get("h2", [])),
            len(h.get("h3", [])),
            item.get("paragraph_count", 0),
            item.get("internal_links", 0),
            item.get("external_links", 0),
        ])

    rows.append([])

    # ── FAQ analysis ─────────────────────────────────────────────────────────
    rows.append(["FAQS FOUND"])
    rows.append(["URL", "Question", "Answer Preview"])
    for item in scraped_data:
        if item["status"] != "success":
            continue
        for faq in item.get("faqs", []):
            rows.append([item["url"], faq.get("question", ""), faq.get("answer", "")[:200]])

    rows.append([])

    # ── Semantic keywords per URL ────────────────────────────────────────────
    rows.append(["SEMANTIC KEYWORDS FOUND PER URL"])
    rows.append(["URL", "Keywords"])
    for a in analysis.get("url_analyses", []):
        rows.append([a.get("url", ""), _safe(a.get("semantic_keywords_found", []))])

    rows.append([])

    # ── GEO signals ──────────────────────────────────────────────────────────
    rows.append(["GEO SIGNALS"])
    rows.append(["URL", "GEO Score", "Signals Present", "Signals Missing", "Strengths", "Weaknesses"])
    for a in analysis.get("url_analyses", []):
        rows.append([
            a.get("url", ""),
            a.get("geo_score", ""),
            _safe(a.get("geo_signals_present", [])),
            _safe(a.get("geo_signals_missing", [])),
            _safe(a.get("key_strengths", [])),
            _safe(a.get("key_weaknesses", [])),
        ])

    rows.append([])

    # ── Competitive gaps ─────────────────────────────────────────────────────
    rows.append(["COMPETITIVE GAPS"])
    rows += [
        ["Average competitor word count", gaps.get("avg_competitor_word_count", "")],
        ["Client word count vs average", gaps.get("client_word_count_vs_avg", "")],
        [],
        ["Content types client is MISSING", _safe(gaps.get("content_types_client_missing", []))],
        [],
        ["Top semantic keywords client is MISSING"],
    ]
    for kw in gaps.get("top_semantic_keywords_missing", []):
        rows.append(["", kw])

    rows.append([])
    rows.append(["Content topics / angles client hasn't covered"])
    for topic in gaps.get("content_topics_missing", []):
        rows.append(["", topic])

    rows.append([])
    rows.append(["FAQ questions competitors answer that client DOESN'T"])
    for q in gaps.get("faq_questions_not_covered", []):
        rows.append(["", q])

    rows.append([])
    rows.append(["GEO Quick Wins"])
    for tip in gaps.get("geo_quick_wins", []):
        rows.append(["", tip])

    rows.append([])

    # ── Priority recommendations ─────────────────────────────────────────────
    rows.append(["PRIORITY RECOMMENDATIONS"])
    rows.append(["Priority", "Action", "Reason", "Expected Impact"])
    for rec in gaps.get("priority_recommendations", []):
        rows.append([
            rec.get("priority", ""),
            rec.get("action", ""),
            rec.get("reason", ""),
            rec.get("impact", ""),
        ])

    # Write everything in one API call
    ws.update("A1", rows)

    return spreadsheet.url
