"""
SEO Blog Generation Pipeline.

Uses Claude AI to generate competitor-aware, keyword-optimized blog content
and publishes it directly to Shopify.

Tools registered:
  analyze_competitor_blog   - Scrape & analyze a competitor blog URL
  generate_seo_blog_post    - AI-generate + publish one SEO blog post
  bulk_generate_seo_posts   - Batch generate + publish multiple SEO posts
"""
import asyncio
import json
import os
import re
from datetime import datetime, timezone
from typing import Optional

import httpx

from client import shopify_gql, gql_error, fmt


# ── HTML scraping helpers ─────────────────────────────────────────────────────

def _strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    for enc, ch in [("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"),
                    ("&gt;", ">"), ("&#39;", "'"), ("&quot;", '"')]:
        text = text.replace(enc, ch)
    return re.sub(r"\s+", " ", text).strip()


def _extract_tags(html: str, tag: str) -> list[str]:
    pattern = rf"<{tag}[^>]*>(.*?)</{tag}>"
    return [_strip_tags(m) for m in re.findall(pattern, html, re.IGNORECASE | re.DOTALL)]


def _extract_meta(html: str, name: str) -> str:
    for pat in [
        rf'<meta[^>]+name=["\']?{re.escape(name)}["\']?[^>]+content=["\']([^"\']*)["\']',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']?{re.escape(name)}["\']?',
    ]:
        m = re.search(pat, html, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


async def _scrape_url(url: str) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; SEOBot/1.0)",
        "Accept": "text/html,application/xhtml+xml",
    }
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as http:
        resp = await http.get(url, headers=headers)
        resp.raise_for_status()
        return resp.text


def _analyze_html(html: str) -> dict:
    title_tags = _extract_tags(html, "title")
    body_match = re.search(r"<body[^>]*>(.*?)</body>", html, re.IGNORECASE | re.DOTALL)
    body_text = _strip_tags(body_match.group(1)) if body_match else _strip_tags(html)
    return {
        "title": title_tags[0] if title_tags else "",
        "meta_description": _extract_meta(html, "description"),
        "h1": _extract_tags(html, "h1"),
        "h2": _extract_tags(html, "h2"),
        "h3": _extract_tags(html, "h3"),
        "word_count": len(body_text.split()),
    }


# ── Claude AI content generation ──────────────────────────────────────────────

async def _call_claude(
    topic: str,
    keywords: list[str],
    competitor_data: list[dict],
    store_niche: str,
) -> dict:
    """Generate SEO blog content via Claude API. Returns structured dict."""
    import anthropic  # deferred — only needed for this tool group

    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY not set. Add it to your .env file to use SEO blog generation."
        )

    competitor_block = ""
    if competitor_data:
        lines = []
        for i, c in enumerate(competitor_data, 1):
            lines.append(
                f"Competitor {i} ({c.get('url', '')}):\n"
                f"  Title: {c.get('title', 'N/A')}\n"
                f"  Meta: {c.get('meta_description', 'N/A')}\n"
                f"  H1: {', '.join(c.get('h1', [])) or 'N/A'}\n"
                f"  H2 sections: {', '.join(c.get('h2', [])) or 'N/A'}\n"
                f"  Word count: ~{c.get('word_count', 0)}"
            )
        competitor_block = "\n\nCOMPETITOR ANALYSIS (use this to find gaps):\n" + "\n\n".join(lines)

    prompt = f"""You are an expert SEO content writer specialising in e-commerce blogs.

TASK: Write a complete, SEO-optimised Shopify blog post.

STORE NICHE : {store_niche or "e-commerce / retail"}
TOPIC       : {topic}
KEYWORDS    : {", ".join(keywords)}{competitor_block}

CONTENT RULES:
1. Title — compelling, keyword-rich, 50-60 characters, click-worthy
2. Meta description — 145-155 chars, primary keyword included, ends with a hook/CTA
3. Structure:
   - Intro paragraph: hook + primary keyword within first 100 words
   - 4-6 <h2> sections covering the topic comprehensively
   - At least 2 <h2> sections must have 2-3 <h3> subsections
   - FAQ section (5-7 Qs) using <h3> for each question, <p> for each answer
   - Closing <h2> with a conversion CTA linking to the store collection
4. SEO:
   - Primary keyword density 1-2%
   - Sprinkle LSI / related keywords naturally
   - Internal-link placeholder: <a href="/collections/all">Shop our collection</a>
   - Image placeholder where relevant: <img src="" alt="[descriptive alt text]" loading="lazy">
5. Tone: helpful, authoritative, conversational — no keyword stuffing, no fluff
6. Word count: 1,200-1,800 words
7. Tags: 5-8 Shopify-style tags (short, relevant)
8. Fill content GAPS competitors missed — cover angles they skipped

Respond ONLY with valid JSON (no markdown fences) using exactly this schema:
{{
  "title": "...",
  "meta_description": "...",
  "slug": "url-friendly-slug",
  "summary_html": "<p>150-200 char excerpt</p>",
  "body_html": "...complete HTML...",
  "tags": ["tag1", "tag2"],
  "seo_notes": "brief notes on keyword placement and gap coverage"
}}"""

    client = anthropic.AsyncAnthropic(api_key=api_key)
    response = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    raw = response.content[0].text.strip()
    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw)
    if fence:
        raw = fence.group(1).strip()

    return json.loads(raw)


# ── Shopify publish helper ────────────────────────────────────────────────────

async def _publish_article(blog_id: str, content: dict, author: Optional[str], publish_now: bool) -> dict:
    article_input: dict = {
        "title": content["title"],
        "blogId": blog_id,
        "body": content["body_html"],
    }
    if content.get("summary_html"):
        article_input["summary"] = content["summary_html"]
    if content.get("tags"):
        tags = content["tags"]
        article_input["tags"] = list(tags) if isinstance(tags, list) else [t.strip() for t in tags.split(",")]
    if author:
        article_input["author"] = {"name": author}
    if publish_now:
        article_input["isPublished"] = True
        article_input["publishDate"] = datetime.now(timezone.utc).isoformat()

    data = await shopify_gql(
        """mutation ArticleCreate($article: ArticleCreateInput!) {
          articleCreate(article: $article) {
            article { id title handle publishedAt }
            userErrors { field message }
          }
        }""",
        {"article": article_input},
    )
    err = gql_error(data, "articleCreate")
    if err:
        raise ValueError(err)
    return data["data"]["articleCreate"]["article"]


# ── Tool registration ─────────────────────────────────────────────────────────

def register_tools(mcp):

    # ── Inner pipeline (shared by single + bulk tools) ──────────────────────

    async def _run_pipeline(
        blog_id: str,
        topic: str,
        target_keywords: list,
        competitor_urls: Optional[list],
        author: Optional[str],
        publish_now: bool,
        store_niche: Optional[str],
    ) -> dict:
        # 1 — Scrape competitors in parallel
        competitor_data: list[dict] = []
        if competitor_urls:
            async def _analyze(url: str) -> dict:
                try:
                    html = await _scrape_url(url)
                    result = _analyze_html(html)
                    result["url"] = url
                    return result
                except Exception as exc:
                    return {"url": url, "error": str(exc)}

            competitor_data = list(
                await asyncio.gather(*[_analyze(u) for u in competitor_urls])
            )

        clean_competitors = [c for c in competitor_data if "error" not in c]

        # 2 — Generate content with Claude
        content = await _call_claude(
            topic=topic,
            keywords=list(target_keywords),
            competitor_data=clean_competitors,
            store_niche=store_niche or "",
        )

        # 3 — Publish to Shopify
        article = await _publish_article(blog_id, content, author, publish_now)

        return {
            "published": article,
            "seo_metadata": {
                "title": content["title"],
                "meta_description": content["meta_description"],
                "slug": content.get("slug"),
                "tags": content.get("tags"),
            },
            "seo_notes": content.get("seo_notes"),
            "competitor_analysis": competitor_data,
        }

    # ── Tools ────────────────────────────────────────────────────────────────

    @mcp.tool()
    async def analyze_competitor_blog(url: str) -> str:
        """Scrape a competitor blog post and return its SEO structure + content gaps.

        Extracts: page title, meta description, H1/H2/H3 headings, word count.
        Use the H2 list to spot gaps your post should fill.

        Args:
            url: Full URL of the competitor blog post
        """
        try:
            html = await _scrape_url(url)
        except Exception as exc:
            return fmt({"error": f"Failed to fetch {url}: {exc}"})

        result = _analyze_html(html)
        result["url"] = url
        result["gap_hint"] = (
            "Compare the H2 sections above against your target topic. "
            "Sections missing here = gaps your post should cover."
        )
        return fmt(result)

    @mcp.tool()
    async def generate_seo_blog_post(
        blog_id: str,
        topic: str,
        target_keywords: list,
        competitor_urls: Optional[list] = None,
        author: Optional[str] = None,
        publish_now: bool = False,
        store_niche: Optional[str] = None,
    ) -> str:
        """Generate an SEO-optimized blog post with Claude AI and publish it to Shopify.

        Pipeline:
        1. Scrapes competitor URLs (if provided) for heading structure & content gap analysis
        2. Calls Claude AI to write 1,200-1,800 word content with:
           - Keyword-optimized H2/H3 headings
           - FAQ section (5-7 questions)
           - Conversion CTA
           - Meta title + description
        3. Publishes the article to your Shopify blog

        Args:
            blog_id       : Blog GID (get via get_blogs)
            topic         : Blog post topic / working title
            target_keywords: Primary + LSI keywords to target
            competitor_urls: Competitor post URLs to analyze for content gaps
            author        : Author name (optional)
            publish_now   : True = publish immediately, False = save as draft
            store_niche   : Brief store description e.g. "women's fashion India"
        """
        try:
            result = await _run_pipeline(
                blog_id=blog_id,
                topic=topic,
                target_keywords=target_keywords,
                competitor_urls=competitor_urls,
                author=author,
                publish_now=publish_now,
                store_niche=store_niche,
            )
            return fmt(result)
        except Exception as exc:
            return fmt({"error": str(exc)})

    @mcp.tool()
    async def bulk_generate_seo_posts(
        blog_id: str,
        posts: list,
        store_niche: Optional[str] = None,
        publish_now: bool = False,
        author: Optional[str] = None,
    ) -> str:
        """Batch-generate and publish multiple SEO blog posts (3 concurrent).

        Args:
            blog_id    : Blog GID for all posts
            posts      : List of post configs. Each item must have:
                           topic (str)           — post topic
                           target_keywords (list) — keywords to target
                           competitor_urls (list, optional) — URLs to analyze
            store_niche: Store/niche context applied to all posts
            publish_now: Publish all immediately if True, else save as drafts
            author     : Author name for all posts
        """
        async def _one(post_config: dict) -> dict:
            try:
                result = await _run_pipeline(
                    blog_id=blog_id,
                    topic=post_config["topic"],
                    target_keywords=post_config.get("target_keywords", []),
                    competitor_urls=post_config.get("competitor_urls"),
                    author=author,
                    publish_now=publish_now,
                    store_niche=store_niche,
                )
                result["_topic"] = post_config["topic"]
                return result
            except Exception as exc:
                return {"_topic": post_config.get("topic", "?"), "error": str(exc)}

        results: list[dict] = []
        for i in range(0, len(posts), 3):
            chunk = posts[i : i + 3]
            settled = await asyncio.gather(*[_one(p) for p in chunk])
            results.extend(settled)

        success = [r for r in results if "published" in r]
        failed = [r for r in results if "error" in r]
        return fmt({
            "total": len(posts),
            "success": len(success),
            "failed": len(failed),
            "results": results,
        })
