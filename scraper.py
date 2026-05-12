import requests
from bs4 import BeautifulSoup
import json
import re
from urllib.parse import urlparse


def scrape_url(url: str) -> dict:
    result = {
        "url": url,
        "status": "error",
        "error": None,
        "title": "",
        "meta_description": "",
        "headings": {"h1": [], "h2": [], "h3": [], "h4": []},
        "word_count": 0,
        "text_content": "",
        "faqs": [],
        "has_faq_schema": False,
        "schema_types": [],
        "has_lists": False,
        "has_tables": False,
        "has_images": False,
        "has_video": False,
        "internal_links": 0,
        "external_links": 0,
        "paragraph_count": 0,
    }

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }

    try:
        response = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "noscript"]):
            tag.decompose()

        # Title
        title_tag = soup.find("title")
        result["title"] = title_tag.get_text(strip=True) if title_tag else ""

        # Meta description
        for attrs in [{"name": "description"}, {"property": "og:description"}]:
            meta = soup.find("meta", attrs=attrs)
            if meta and meta.get("content"):
                result["meta_description"] = meta["content"]
                break

        # Headings
        for level in ["h1", "h2", "h3", "h4"]:
            result["headings"][level] = [h.get_text(strip=True) for h in soup.find_all(level)]

        # Main content area
        main = (
            soup.find("main")
            or soup.find("article")
            or soup.find(id=re.compile(r"^(content|main|article|post)$", re.I))
            or soup.find(class_=re.compile(r"(entry-content|post-content|article-body|main-content)", re.I))
            or soup.body
        )

        if main:
            text = main.get_text(separator=" ", strip=True)
            text = re.sub(r"\s+", " ", text).strip()
            result["text_content"] = text[:8000]
            result["word_count"] = len(text.split())
            result["paragraph_count"] = len(main.find_all("p"))

        # Schema markup
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "{}")
                schemas = data if isinstance(data, list) else [data]
                for schema in schemas:
                    schema_type = schema.get("@type", "")
                    if schema_type:
                        result["schema_types"].append(schema_type)
                    if schema_type == "FAQPage":
                        result["has_faq_schema"] = True
                        for qa in schema.get("mainEntity", []):
                            answer_html = qa.get("acceptedAnswer", {}).get("text", "")
                            answer_text = BeautifulSoup(answer_html, "html.parser").get_text()[:300]
                            result["faqs"].append({
                                "question": qa.get("name", ""),
                                "answer": answer_text,
                            })
            except Exception:
                pass

        # HTML FAQ detection — accordion pattern
        if not result["faqs"]:
            for detail in soup.find_all("details")[:15]:
                summary = detail.find("summary")
                if summary:
                    q = summary.get_text(strip=True)
                    a = detail.get_text(strip=True).replace(q, "").strip()[:200]
                    result["faqs"].append({"question": q, "answer": a})

        # HTML FAQ detection — heading sections
        if not result["faqs"]:
            faq_keywords = ["faq", "frequently asked", "common question", "q&a", "q &"]
            for heading in soup.find_all(["h2", "h3", "h4"]):
                if any(kw in heading.get_text(strip=True).lower() for kw in faq_keywords):
                    sibling = heading.find_next_sibling()
                    while sibling and sibling.name not in ["h2", "h3", "h4"]:
                        text = sibling.get_text(strip=True)
                        if text and len(text) > 10:
                            result["faqs"].append({"question": text[:150], "answer": ""})
                        sibling = sibling.find_next_sibling()

        # Content type signals
        result["has_lists"] = bool(soup.find(["ul", "ol"]))
        result["has_tables"] = bool(soup.find("table"))
        result["has_images"] = bool(soup.find("img"))
        result["has_video"] = bool(soup.find(["video", "iframe"]))

        # Link counts
        domain = urlparse(url).netloc
        all_links = soup.find_all("a", href=True)
        result["internal_links"] = sum(
            1 for a in all_links
            if domain in a["href"] or (a["href"].startswith("/") and not a["href"].startswith("//"))
        )
        result["external_links"] = len(all_links) - result["internal_links"]

        result["status"] = "success"

    except requests.exceptions.Timeout:
        result["error"] = "Page timed out after 20 seconds"
    except requests.exceptions.HTTPError as e:
        result["error"] = f"HTTP {e.response.status_code} error"
    except requests.exceptions.ConnectionError:
        result["error"] = "Could not connect to URL"
    except Exception as e:
        result["error"] = str(e)

    return result
