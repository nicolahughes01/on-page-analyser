import json
import time
import io

import pandas as pd
import streamlit as st

from scraper import scrape_url
from analyzer import analyze_with_claude
from sheets import export_to_sheets

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="SEO & GEO Analyser",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.score-high  { color: #1a9e56; font-weight: 700; font-size: 1.1rem; }
.score-mid   { color: #e07b00; font-weight: 700; font-size: 1.1rem; }
.score-low   { color: #c0392b; font-weight: 700; font-size: 1.1rem; }
.client-badge { background:#dbeafe; color:#1e40af; padding:2px 8px; border-radius:4px; font-size:0.75rem; font-weight:600; }
</style>
""", unsafe_allow_html=True)


def score_colour(n: int) -> str:
    if n >= 70:
        return "score-high"
    if n >= 40:
        return "score-mid"
    return "score-low"


def norm(url: str) -> str:
    return url.strip().rstrip("/").lower()


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.title("⚙️ Settings")

    # Anthropic key
    try:
        default_key = st.secrets["ANTHROPIC_API_KEY"]
    except (KeyError, FileNotFoundError):
        default_key = ""

    anthropic_key = st.text_input(
        "Anthropic API Key",
        value=default_key,
        type="password",
        help="Get one free at console.anthropic.com",
    )

    st.divider()
    st.subheader("Google Sheets Export")

    sheets_url = st.text_input(
        "Google Sheet URL",
        placeholder="https://docs.google.com/spreadsheets/d/…",
    )

    # Credentials — from secrets or uploaded file
    google_creds = None
    service_email = ""

    try:
        google_creds = st.secrets["GOOGLE_CREDENTIALS"]
        if isinstance(google_creds, dict):
            service_email = google_creds.get("client_email", "")
        st.success("Google credentials loaded from secrets ✓")
        if service_email:
            st.caption(f"Share your sheet with:\n`{service_email}`")
    except (KeyError, FileNotFoundError):
        uploaded = st.file_uploader(
            "Upload service account JSON",
            type="json",
            help="Download from Google Cloud Console → IAM → Service Accounts → Keys",
        )
        if uploaded:
            raw = uploaded.read().decode()
            try:
                creds_parsed = json.loads(raw)
                service_email = creds_parsed.get("client_email", "")
                google_creds = raw
                st.success("Credentials loaded ✓")
                st.info(f"Share your Google Sheet with:\n`{service_email}`")
            except json.JSONDecodeError:
                st.error("Invalid JSON file — please re-download from Google Cloud.")

    st.divider()
    st.caption("Need help? See the setup guide in the README.")


# ── Main area ─────────────────────────────────────────────────────────────────
st.title("🔍 SEO & GEO Content Analyser")
st.caption(
    "Analyse competitor pages to find content gaps, missing semantic keywords, "
    "FAQ opportunities, and GEO (AI search) signals."
)

col1, col2 = st.columns(2)
with col1:
    keyword = st.text_input("🎯 Target Keyword", placeholder="e.g. best project management software")
with col2:
    client_url = st.text_input("🏠 Client URL", placeholder="https://yourclient.com/target-page")

st.subheader("Competitor URLs")
st.caption("Paste the top-ranking pages for your target keyword (at least 1, up to 5)")

comp_cols = st.columns(2)
competitor_urls = []
for i in range(5):
    col = comp_cols[i % 2]
    url = col.text_input(f"Competitor {i + 1}", placeholder=f"https://example{i + 1}.com/page", key=f"c{i}")
    if url.strip():
        competitor_urls.append(url.strip())

# Readiness check
all_urls = ([client_url.strip()] if client_url.strip() else []) + competitor_urls
missing = []
if not keyword:
    missing.append("target keyword")
if not client_url:
    missing.append("client URL")
if not competitor_urls:
    missing.append("at least 1 competitor URL")
if not anthropic_key:
    missing.append("Anthropic API key (in sidebar)")

if missing:
    st.info(f"Still needed: {', '.join(missing)}")

run = st.button(
    "▶  Run Analysis",
    disabled=bool(missing),
    type="primary",
    use_container_width=True,
)

# ── Run analysis ──────────────────────────────────────────────────────────────
if run:
    st.session_state.pop("results", None)

    progress = st.progress(0, text="Starting…")
    status_text = st.empty()
    scraped = []
    total = len(all_urls)

    for i, url in enumerate(all_urls):
        label = "client" if norm(url) == norm(client_url) else f"competitor {i}"
        status_text.markdown(f"**Scraping {label}:** `{url[:70]}`")
        result = scrape_url(url)
        scraped.append(result)

        if result["status"] == "error":
            st.warning(f"Could not fully scrape `{url}`: {result['error']}")

        progress.progress((i + 1) / (total + 1), text=f"Scraped {i + 1} / {total}")
        time.sleep(0.4)

    status_text.markdown("**Running AI analysis with Claude…** (this takes ~20 seconds)")
    progress.progress(total / (total + 1), text="AI analysis running…")

    try:
        analysis = analyze_with_claude(scraped, keyword, client_url.strip(), anthropic_key)
    except Exception as e:
        st.error(f"Analysis failed: {e}")
        st.stop()

    progress.progress(1.0, text="Done!")
    status_text.empty()
    time.sleep(0.5)
    progress.empty()

    st.session_state["results"] = {
        "scraped": scraped,
        "analysis": analysis,
        "keyword": keyword,
        "client_url": client_url.strip(),
        "google_creds": google_creds,
        "sheets_url": sheets_url,
    }


# ── Display results ───────────────────────────────────────────────────────────
if "results" not in st.session_state:
    st.stop()

r = st.session_state["results"]
scraped: list = r["scraped"]
analysis: dict = r["analysis"]
keyword: str = r["keyword"]
client_url_stored: str = r["client_url"]
gaps: dict = analysis.get("competitive_gaps", {})
url_map: dict = {a["url"]: a for a in analysis.get("url_analyses", [])}

st.divider()
st.header(f'Results — "{keyword}"')

tab_overview, tab_structure, tab_faqs, tab_keywords, tab_recs = st.tabs(
    ["Overview", "Content Structure", "FAQs", "Keywords & GEO", "Recommendations"]
)

# ── Tab 1: Overview ───────────────────────────────────────────────────────────
with tab_overview:
    st.subheader("Scores at a Glance")

    good_scrapes = [s for s in scraped if s["status"] == "success"]
    cols = st.columns(max(len(good_scrapes), 1))

    for i, item in enumerate(good_scrapes):
        url = item["url"]
        is_client = norm(url) == norm(client_url_stored)
        a = url_map.get(url, {})
        seo = a.get("seo_score", 0)
        geo = a.get("geo_score", 0)

        with cols[i]:
            if is_client:
                st.markdown('<span class="client-badge">YOUR CLIENT</span>', unsafe_allow_html=True)
            else:
                st.caption(f"Competitor {i + 1 if not is_client else ''}")
            st.caption(f"`{url[:45]}{'…' if len(url) > 45 else ''}`")
            st.markdown(f"SEO: <span class='{score_colour(seo)}'>{seo}/100</span>", unsafe_allow_html=True)
            st.markdown(f"GEO: <span class='{score_colour(geo)}'>{geo}/100</span>", unsafe_allow_html=True)
            st.metric("Words", f"{item.get('word_count', 0):,}")
            st.metric("FAQs found", len(item.get("faqs", [])))

    st.divider()

    c1, c2, c3 = st.columns(3)
    c1.metric("Avg Competitor Word Count", f"{gaps.get('avg_competitor_word_count', 0):,}")
    c2.markdown(f"**Client vs Average**\n\n{gaps.get('client_word_count_vs_avg', 'N/A')}")

    # Content type matrix
    st.subheader("Content Types — Comparison Matrix")
    ct_rows = {}
    all_types = set()

    for item in good_scrapes:
        url = item["url"]
        a = url_map.get(url, {})
        types = set(a.get("content_types_present", []))
        is_client = norm(url) == norm(client_url_stored)
        label = "CLIENT" if is_client else f"Comp {good_scrapes.index(item)}"
        ct_rows[label] = types
        all_types.update(types)

    if all_types:
        sorted_types = sorted(all_types)
        df = pd.DataFrame(
            {label: ["✓" if t in types else "–" for t in sorted_types] for label, types in ct_rows.items()},
            index=sorted_types,
        )
        st.dataframe(df, use_container_width=True)

    missing_types = gaps.get("content_types_client_missing", [])
    if missing_types:
        st.warning(f"**Content types your client is missing:** {', '.join(missing_types)}")


# ── Tab 2: Content Structure ──────────────────────────────────────────────────
with tab_structure:
    st.subheader("Page-by-Page Breakdown")

    for item in scraped:
        url = item["url"]
        is_client = norm(url) == norm(client_url_stored)
        a = url_map.get(url, {})
        label = f"YOUR CLIENT — {url[:60]}" if is_client else url[:70]

        with st.expander(label, expanded=is_client):
            if item["status"] == "error":
                st.error(f"Scraping failed: {item['error']}")
                continue

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Word Count", f"{item['word_count']:,}")
            c2.metric("Paragraphs", item["paragraph_count"])
            c3.metric("Internal Links", item["internal_links"])
            c4.metric("External Links", item["external_links"])

            h = item.get("headings", {})
            if h.get("h1"):
                st.markdown(f"**H1:** {' | '.join(h['h1'])}")
            if h.get("h2"):
                preview = h["h2"][:6]
                more = f" … (+{len(h['h2']) - 6} more)" if len(h["h2"]) > 6 else ""
                st.markdown(f"**H2s ({len(h['h2'])}):** {', '.join(preview)}{more}")
            if h.get("h3"):
                st.markdown(f"**H3 count:** {len(h['h3'])}")

            features = []
            if item.get("has_lists"):      features.append("Lists")
            if item.get("has_tables"):     features.append("Tables")
            if item.get("has_images"):     features.append("Images")
            if item.get("has_video"):      features.append("Video")
            if item.get("has_faq_schema"): features.append("FAQ Schema")
            if item.get("schema_types"):   features.append("Schema: " + ", ".join(set(item["schema_types"])))
            if features:
                st.markdown("**Features present:** " + " · ".join(features))

            if a.get("key_strengths"):
                st.success("**Strengths:** " + " · ".join(a["key_strengths"]))
            if a.get("key_weaknesses"):
                st.error("**Weaknesses:** " + " · ".join(a["key_weaknesses"]))

            st.caption(f"Meta title: {item.get('title', '(none)')}")
            st.caption(f"Meta description: {item.get('meta_description', '(none)')}")


# ── Tab 3: FAQs ───────────────────────────────────────────────────────────────
with tab_faqs:
    st.subheader("FAQ Analysis")

    for item in scraped:
        if item["status"] != "success":
            continue
        url = item["url"]
        is_client = norm(url) == norm(client_url_stored)
        a = url_map.get(url, {})
        faqs = item.get("faqs", [])
        faq_score = a.get("faq_relevance_score", 0)
        label = f"CLIENT — {url[:50]}" if is_client else url[:60]

        with st.expander(f"{label}  |  {len(faqs)} FAQs  |  Relevance: {faq_score}/100", expanded=is_client):
            if a.get("faq_assessment"):
                st.info(a["faq_assessment"])
            if faqs:
                for faq in faqs:
                    st.markdown(f"**Q:** {faq.get('question', '')}")
                    if faq.get("answer"):
                        st.caption(faq["answer"][:250])
                    st.divider()
            else:
                st.write("No FAQs detected on this page.")

    missing_qs = gaps.get("faq_questions_not_covered", [])
    if missing_qs:
        st.subheader("Questions Competitors Answer — Client Doesn't")
        for q in missing_qs:
            st.markdown(f"- {q}")


# ── Tab 4: Keywords & GEO ─────────────────────────────────────────────────────
with tab_keywords:
    col_left, col_right = st.columns(2)

    with col_left:
        st.subheader("Missing Semantic Keywords")
        st.caption("Used by competitors but absent from the client's page")
        missing_kws = gaps.get("top_semantic_keywords_missing", [])
        if missing_kws:
            for kw in missing_kws:
                st.markdown(f"- `{kw}`")
        else:
            st.write("None identified.")

    with col_right:
        st.subheader("Semantic Keywords per URL")
        for a in analysis.get("url_analyses", []):
            url = a.get("url", "")
            is_client = norm(url) == norm(client_url_stored)
            label = "**CLIENT**" if is_client else f"`{url[:40]}`"
            kws = a.get("semantic_keywords_found", [])
            st.markdown(f"{label}: {', '.join(kws[:12]) or '—'}")

    st.divider()
    st.subheader("GEO Signals (AI Search Optimisation)")
    st.caption(
        "These signals help your content appear in Google AI Overviews, ChatGPT, Perplexity, and other AI search tools."
    )

    for a in analysis.get("url_analyses", []):
        url = a.get("url", "")
        is_client = norm(url) == norm(client_url_stored)
        geo = a.get("geo_score", 0)
        label = f"CLIENT — {url[:50]}" if is_client else url[:60]

        with st.expander(f"{label}  |  GEO score: {geo}/100", expanded=is_client):
            g1, g2 = st.columns(2)
            with g1:
                st.markdown("**Present ✓**")
                for sig in a.get("geo_signals_present", []):
                    st.markdown(f"- {sig}")
            with g2:
                st.markdown("**Missing ✗**")
                for sig in a.get("geo_signals_missing", []):
                    st.markdown(f"- {sig}")

    quick_wins = gaps.get("geo_quick_wins", [])
    if quick_wins:
        st.subheader("GEO Quick Wins for Your Client")
        for tip in quick_wins:
            st.success(tip)

    missing_topics = gaps.get("content_topics_missing", [])
    if missing_topics:
        st.subheader("Content Topics & Angles Client Hasn't Covered")
        for topic in missing_topics:
            st.markdown(f"- {topic}")


# ── Tab 5: Recommendations ────────────────────────────────────────────────────
with tab_recs:
    st.subheader("Priority Action Plan")

    all_recs = gaps.get("priority_recommendations", [])
    for level in ["High", "Medium", "Low"]:
        level_recs = [rec for rec in all_recs if rec.get("priority", "").lower() == level.lower()]
        if not level_recs:
            continue
        colours = {"High": "🔴", "Medium": "🟡", "Low": "🟢"}
        st.markdown(f"### {colours[level]} {level} Priority")
        for rec in level_recs:
            with st.container(border=True):
                st.markdown(f"**{rec.get('action', '')}**")
                st.write(rec.get("reason", ""))
                st.caption(f"Expected impact: {rec.get('impact', '')}")


# ── Export ────────────────────────────────────────────────────────────────────
st.divider()
st.subheader("Export Results")
exp_col1, exp_col2 = st.columns(2)

# CSV download — always available
with exp_col1:
    rows_for_csv = []
    for item in scraped:
        if item["status"] != "success":
            continue
        url = item["url"]
        a = url_map.get(url, {})
        rows_for_csv.append({
            "URL": url,
            "Type": "CLIENT" if norm(url) == norm(client_url_stored) else "Competitor",
            "Word Count": item["word_count"],
            "SEO Score": a.get("seo_score", ""),
            "GEO Score": a.get("geo_score", ""),
            "FAQ Count": len(item.get("faqs", [])),
            "FAQ Schema": "Yes" if item.get("has_faq_schema") else "No",
            "Has Lists": "Yes" if item.get("has_lists") else "No",
            "Has Tables": "Yes" if item.get("has_tables") else "No",
            "Has Video": "Yes" if item.get("has_video") else "No",
            "Schema Types": ", ".join(item.get("schema_types", [])),
            "Semantic Keywords Found": ", ".join(a.get("semantic_keywords_found", [])),
            "Strengths": " | ".join(a.get("key_strengths", [])),
            "Weaknesses": " | ".join(a.get("key_weaknesses", [])),
            "GEO Signals Present": " | ".join(a.get("geo_signals_present", [])),
            "GEO Signals Missing": " | ".join(a.get("geo_signals_missing", [])),
        })

    if rows_for_csv:
        df_csv = pd.DataFrame(rows_for_csv)
        csv_bytes = df_csv.to_csv(index=False).encode()
        safe_kw = keyword.replace(" ", "_")[:30]
        st.download_button(
            "⬇️  Download CSV",
            data=csv_bytes,
            file_name=f"seo_analysis_{safe_kw}.csv",
            mime="text/csv",
            use_container_width=True,
        )

# Google Sheets
with exp_col2:
    saved_creds = r.get("google_creds")
    saved_sheets_url = r.get("sheets_url") or sheets_url

    if saved_creds and saved_sheets_url:
        if st.button("📊  Export to Google Sheets", use_container_width=True):
            with st.spinner("Writing to Google Sheets…"):
                try:
                    sheet_link = export_to_sheets(
                        scraped,
                        analysis,
                        keyword,
                        client_url_stored,
                        saved_sheets_url,
                        saved_creds,
                    )
                    st.success(f"Exported! [Open Google Sheet]({sheet_link})")
                except Exception as e:
                    st.error(f"Export failed: {e}")
                    st.info(
                        "Check that the sheet is shared with the service account email shown in the sidebar."
                    )
    else:
        if not saved_sheets_url:
            st.info("Add your Google Sheet URL in the sidebar to enable Sheets export.")
        elif not saved_creds:
            st.info("Upload Google service account credentials in the sidebar to enable Sheets export.")
