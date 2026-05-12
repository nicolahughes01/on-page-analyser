import anthropic
import json
import re


SYSTEM_PROMPT = """You are an expert SEO and GEO (Generative Engine Optimization) content analyst.
You analyse scraped webpage data and return structured JSON. You never wrap JSON in markdown code blocks.
You always return valid, parseable JSON and nothing else."""

USER_PROMPT = """Analyse the following scraped content data for the target keyword: "{keyword}"

Client URL (the page we want to improve): {client_url}

Content data for all URLs:
{content_json}

Return ONLY a JSON object with this exact structure:

{{
  "url_analyses": [
    {{
      "url": "exact url",
      "seo_score": 0-100,
      "geo_score": 0-100,
      "semantic_keywords_found": ["up to 15 LSI/semantic keywords found in the content"],
      "faq_count": 0,
      "faq_relevance_score": 0-100,
      "faq_assessment": "1-2 sentence assessment of FAQ quality and relevance to keyword",
      "content_types_present": ["lists", "tables", "images", "video", "faqs", "statistics", "comparisons", "how-to steps", "case studies"],
      "geo_signals_present": ["direct answer in opening paragraph", "FAQ schema markup", "statistics with citations", "clear definitions", "expert author signals", "structured how-to content"],
      "geo_signals_missing": ["signals present in competitors but absent here"],
      "key_strengths": ["up to 3 strengths"],
      "key_weaknesses": ["up to 3 weaknesses"]
    }}
  ],
  "competitive_gaps": {{
    "avg_competitor_word_count": 0,
    "client_word_count_vs_avg": "e.g. 400 words below competitor average",
    "content_types_client_missing": ["content types present in 2+ competitors but absent from client"],
    "top_semantic_keywords_missing": ["up to 20 keywords used by competitors but not by the client"],
    "content_topics_missing": ["specific topics, angles or sections competitors cover that client does not"],
    "faq_questions_not_covered": ["up to 10 questions competitors answer that client does not"],
    "geo_quick_wins": ["up to 5 specific, actionable GEO improvements the client can make quickly"],
    "priority_recommendations": [
      {{
        "priority": "High",
        "action": "specific action to take",
        "reason": "why this matters",
        "impact": "expected SEO/GEO impact"
      }}
    ]
  }}
}}"""


def analyze_with_claude(scraped_data: list, keyword: str, client_url: str, api_key: str) -> dict:
    successful = [item for item in scraped_data if item["status"] == "success"]

    if not successful:
        raise ValueError("No URLs were successfully scraped — cannot run analysis.")

    # Slim down data to control token usage
    clean_data = []
    for item in successful:
        clean_data.append({
            "url": item["url"],
            "is_client": _normalise(item["url"]) == _normalise(client_url),
            "title": item["title"],
            "meta_description": item["meta_description"],
            "word_count": item["word_count"],
            "paragraph_count": item["paragraph_count"],
            "headings": item["headings"],
            "faqs": item["faqs"][:10],
            "has_faq_schema": item["has_faq_schema"],
            "schema_types": item["schema_types"],
            "has_lists": item["has_lists"],
            "has_tables": item["has_tables"],
            "has_images": item["has_images"],
            "has_video": item["has_video"],
            "internal_links": item["internal_links"],
            "external_links": item["external_links"],
            "content_sample": item["text_content"][:3000],
        })

    client = anthropic.Anthropic(api_key=api_key)

    prompt = USER_PROMPT.format(
        keyword=keyword,
        client_url=client_url,
        content_json=json.dumps(clean_data, indent=2),
    )

    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = message.content[0].text.strip()

    # Strip markdown code fences if present
    raw = re.sub(r"^```json?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)

    return json.loads(raw)


def _normalise(url: str) -> str:
    return url.strip().rstrip("/").lower()
