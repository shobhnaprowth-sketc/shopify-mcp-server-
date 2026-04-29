"""
prompts/seo_research.py
────────────────────────
All prompt strings for SEO-driven collection research.

Keeping prompts here means:
  - Tweaking copy / schema never touches tool logic
  - Easy to A/B test prompt variations
  - Single source of truth for the SEO research schema

Exported:
  build_seo_research_prompt(...)  → str   full research prompt for Claude to execute
  SEO_RESEARCH_JSON_SCHEMA        → str   the expected JSON output schema (for reference/docs)
"""

# ── Expected JSON output schema ───────────────────────────────────────────────
# Kept as a module-level constant so it can be imported in tests or docs
# without constructing a full prompt.

SEO_RESEARCH_JSON_SCHEMA = """{
  "brand": "string",
  "market": "string",
  "head_terms": [
    {
      "keyword": "string",
      "volume_estimate": "string  e.g. '2,400/mo [est]'",
      "difficulty": "string  e.g. 'Low / Medium / High'",
      "intent": "string  e.g. 'Transactional'",
      "category": "string"
    }
  ],
  "long_tail": [
    {
      "keyword": "string",
      "volume_estimate": "string",
      "intent": "string",
      "priority": "HIGH | MEDIUM | LOW",
      "category": "string"
    }
  ],
  "buyer_intent_clusters": {
    "informational": [
      {"keyword": "string", "content_type": "string", "url_slug": "string"}
    ],
    "commercial": [
      {"keyword": "string", "content_type": "string", "url_slug": "string"}
    ],
    "transactional": [
      {"keyword": "string", "content_type": "string", "url_slug": "string"}
    ]
  },
  "quick_wins": [
    {
      "keyword": "string",
      "current_position_estimate": "string  e.g. 'Position 8-12 [est]'",
      "fix": "string  specific on-page action",
      "traffic_uplift": "string  e.g. '+120 visits/mo [est]'"
    }
  ],
  "new_page_opportunities": [
    {
      "keyword": "string",
      "volume_estimate": "string",
      "intent": "string",
      "page_type": "string  e.g. 'Collection page'",
      "url_slug": "string  e.g. '/collections/red-t-shirts'"
    }
  ],
  "seasonal_trending": {
    "seasonal": [
      {"keyword": "string", "peak_months": "string", "volume_estimate": "string"}
    ],
    "trending": [
      {"keyword": "string", "trend_direction": "string", "volume_estimate": "string"}
    ]
  },
  "recommended_collections": [
    {
      "title": "string",
      "handle": "string  URL-safe slug",
      "seo_title": "string  max 70 chars",
      "seo_description": "string  max 160 chars",
      "product_filter_query": "string  valid Shopify search query e.g. 'tag:red AND product_type:T-Shirt'",
      "rationale": "string  1-2 sentences on commercial impact",
      "priority": "HIGH | MEDIUM | LOW"
    }
  ],
  "raw_audit_table": "string  pipe-delimited rows: Area|Finding|Severity|Priority|Recommended Fix",
  "data_note": "string  disclaimer distinguishing estimated vs verified metrics"
}"""


# ── Prompt builder ────────────────────────────────────────────────────────────

def build_seo_research_prompt(
    brand_name: str,
    website_url: str,
    market: str,
    product_categories: list,
    platform: str = "Shopify",
    top_n_collections: int = 8,
    extra_context: str = "",
) -> str:
    """
    Build the full VP-of-SEO research prompt for a given brand.

    This is a pure function — no I/O, no side effects.
    The returned string is passed back to Claude.ai as a tool result;
    Claude reads it and executes the research directly in the conversation.

    Args:
        brand_name:          e.g. "Bombay Shirt Company"
        website_url:         e.g. "https://bombayclothing.com"
        market:              e.g. "India" or "India + UAE"
        product_categories:  e.g. ["T-Shirts", "Formal Shirts", "Polos"]
        platform:            default "Shopify"
        top_n_collections:   how many collection recommendations to produce
        extra_context:       any extra info, e.g. "launching summer sale next month"

    Returns:
        Fully populated prompt string ready for Claude to execute.
    """
    categories_str = ", ".join(product_categories)
    extra_block = f"\nExtra context: {extra_context}" if extra_context else ""

    return f"""You are a VP of SEO with 10+ years of experience working across India, \
Amazon, AdTech, and e-commerce brands. You think commercially — every recommendation \
maps to traffic, conversions, and revenue. You are direct, ruthless in prioritisation, \
and never give generic or surface-level advice.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BRAND CONTEXT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Brand              : {brand_name}
Website            : {website_url}
Platform           : {platform}
Market             : {market}
Product Categories : {categories_str}{extra_block}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
TASK: Complete commercial keyword research for {brand_name}.
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Deliver ALL 8 sections below:

1. HEAD TERM MAPPING
   For each product category: primary keyword, monthly search volume, difficulty,
   intent, target URL pattern on {website_url}.

2. SECONDARY & LONG-TAIL KEYWORDS
   5-8 per category. Specific to {market} search behaviour.
   Format: Keyword | Volume | Intent | Target URL | Priority (HIGH/MEDIUM/LOW)

3. BUYER INTENT CLUSTERS
   Three clusters — INFORMATIONAL / COMMERCIAL / TRANSACTIONAL.
   Top 5 keywords + content type + URL slug per cluster.

4. QUICK WIN KEYWORDS
   Top 10 where {brand_name} likely ranks positions 6-20.
   For each: keyword + page + specific on-page fix + traffic uplift estimate.

5. NEW PAGE OPPORTUNITIES
   5-8 keywords with no existing page on {website_url}.
   Keyword | Volume | Intent | Recommended page type | URL slug

6. SEASONAL & TRENDING
   5 seasonal keywords with peak months.
   3 trending keywords gaining volume in {market}.

7. RECOMMENDED COLLECTIONS (top {top_n_collections}, HIGH priority first)
   Each collection must include:
   - title, handle, seo_title (≤70 chars), seo_description (≤160 chars)
   - product_filter_query: valid Shopify product search query
     e.g. "tag:red AND product_type:T-Shirt" or "vendor:Nike"
   - rationale (1-2 sentences on commercial impact)
   - priority: HIGH | MEDIUM | LOW

8. AUDIT TABLE
   Full pipe-delimited table: Area | Finding | Severity | Priority | Recommended Fix

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STRICT RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Be specific to {brand_name} — reference real URL patterns where possible
- Apply real {market} search behaviour and local intent signals
- Flag estimated vs verified data in volume fields: e.g. "2,400/mo [est]"
- product_filter_query must use valid Shopify search syntax only
- seo_title ≤ 70 chars, seo_description ≤ 160 chars
- Output ONLY a single valid JSON object matching the schema below
- No prose, no markdown fences, no preamble — raw JSON only

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
REQUIRED OUTPUT SCHEMA
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
{SEO_RESEARCH_JSON_SCHEMA}"""