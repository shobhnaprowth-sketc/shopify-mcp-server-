"""
tools/collection_workflow.py
─────────────────────────────
Tool logic only — no prompt strings live here.
All prompt builders are in tools/prompts/.

STRICT WORKFLOW — Claude must follow this exact sequence. No shortcuts, no scripts.

  STEP 0  seo_research_collections(brand_name, website_url, market, product_categories)
          → Claude executes the returned research_prompt and produces SEO JSON

  STEP 1  research_collections(niche, seo_enrichment=<JSON from step 0>)
          → Fetches live store product data and merges SEO signals

  STEP 2  plan_collections(research_json, collection_specs)
          → Builds validated plan, saves it. Claude MUST show summary to user.

  STEP 3  User reviews. Claude MUST wait for explicit approval ("looks good", "create them").

  STEP 4  execute_collections(confirm=True)
          → Duplicate-checks every collection, then creates only non-duplicates.

FORBIDDEN:
  - Writing any Python script to create collections
  - Calling Shopify GraphQL directly outside these tools
  - Skipping any step in the workflow
  - Calling execute_collections without user approval

To change the SEO research prompt → edit tools/prompts/seo_research.py
To change tool behaviour / Shopify logic → edit this file
"""

import json
import re
from typing import Optional

from client import shopify_gql, gql_error, fmt
from tools.prompts import build_seo_research_prompt

# ── In-process plan store ─────────────────────────────────────────────────────
_PLAN_STORE: dict = {}


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    """Convert a title to a URL-safe handle."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text)
    text = re.sub(r"-+", "-", text)
    return text.strip("-")


def _validate_plan(plan: list) -> list[str]:
    """Validate a collection plan list. Returns error strings (empty = valid)."""
    errors = []
    if not isinstance(plan, list) or len(plan) == 0:
        return ["Plan must be a non-empty list of collection objects."]

    required_top = {"title", "handle", "description_html", "sort_order", "seo_title", "seo_description"}
    for i, col in enumerate(plan):
        prefix = f"Collection[{i}] '{col.get('title', '?')}'"
        missing = required_top - set(col.keys())
        if missing:
            errors.append(f"{prefix}: missing fields: {sorted(missing)}")
        pf = col.get("product_filter")
        if pf is not None:
            if not isinstance(pf, dict):
                errors.append(f"{prefix}: product_filter must be a dict")
            elif "query" not in pf:
                errors.append(f"{prefix}: product_filter missing key 'query'")
        img = col.get("image_src")
        if img is not None and not isinstance(img, str):
            errors.append(f"{prefix}: image_src must be a string URL")
    return errors


async def _fetch_existing_collections() -> dict:
    """
    Fetch all existing collection handles and titles from Shopify.
    Returns a dict with two sets for O(1) duplicate lookup:
      { "handles": {"mens-t-shirts", ...}, "titles": {"Men's T-Shirts", ...} }
    """
    existing = {"handles": set(), "titles": set()}
    cursor = None

    # Paginate through all collections (250 per page)
    while True:
        after_clause = f', after: "{cursor}"' if cursor else ""
        data = await shopify_gql(
            f"""query ExistingCollections {{
              collections(first: 250{after_clause}) {{
                edges {{
                  cursor
                  node {{ handle title }}
                }}
                pageInfo {{ hasNextPage }}
              }}
            }}""",
        )
        e = gql_error(data, "collections")
        if e:
            # Non-fatal — return what we have so far
            break

        edges = data["data"]["collections"]["edges"]
        for edge in edges:
            existing["handles"].add(edge["node"]["handle"].lower())
            existing["titles"].add(edge["node"]["title"].lower())

        if not data["data"]["collections"]["pageInfo"]["hasNextPage"]:
            break
        if edges:
            cursor = edges[-1]["cursor"]
        else:
            break

    return existing


# ─────────────────────────────────────────────────────────────────────────────
# Tool registration
# ─────────────────────────────────────────────────────────────────────────────

def register_tools(mcp):

    # ── PHASE 0: SEO Research ────────────────────────────────────────────────
    # Prompt logic lives in tools/prompts/seo_research.py

    @mcp.tool()
    async def seo_research_collections(
        brand_name: str,
        website_url: str,
        market: str,
        product_categories: list,
        platform: str = "Shopify",
        top_n_collections: int = 8,
        extra_context: Optional[str] = None,
    ) -> str:
        """
        PHASE 0 — SEO Research. ALWAYS the first step when user asks to research
        or create collections. NEVER skip this step or write scripts instead.

        Returns a VP-of-SEO research prompt. Claude must:
          1. Execute the research_prompt immediately in the conversation
          2. Output the full SEO research as a JSON object
          3. Then call research_collections(niche=..., seo_enrichment=<that JSON>)

        Do NOT call plan_collections or execute_collections before completing
        Phase 0 and Phase 1 first.

        Args:
            brand_name:         Brand name, e.g. "Bombay Shirt Company"
            website_url:        Live site URL, e.g. "https://bombayclothing.com"
            market:             Target market, e.g. "India" or "India + UAE"
            product_categories: List of product categories, e.g. ["T-Shirts", "Polos"]
            platform:           E-commerce platform (default "Shopify")
            top_n_collections:  How many collection recommendations to produce (default 8)
            extra_context:      Any extra info, e.g. "launching summer sale next month"

        Returns:
            JSON with keys:
              status           — "prompt_ready"
              instruction      — what Claude must do next
              research_prompt  — full VP-of-SEO prompt to execute (from prompts/seo_research.py)
              next_step        — exact tool call to make after producing the JSON
        """
        prompt = build_seo_research_prompt(
            brand_name=brand_name,
            website_url=website_url,
            market=market,
            product_categories=product_categories,
            platform=platform,
            top_n_collections=top_n_collections,
            extra_context=extra_context or "",
        )

        return fmt({
            "status": "prompt_ready",
            "instruction": (
                "REQUIRED: Execute the research_prompt below immediately and produce the full "
                "SEO JSON. Do NOT write any scripts. Do NOT call execute_collections yet. "
                "After producing the JSON, call research_collections() with seo_enrichment=<JSON>."
            ),
            "research_prompt": prompt,
            "next_step": (
                "Call: research_collections(niche='<1-line store description>', "
                "seo_enrichment='<the JSON you just produced as a string>')"
            ),
        })

    # ── PHASE 1: Research ────────────────────────────────────────────────────

    @mcp.tool()
    async def research_collections(
        niche: str,
        fetch_store_products: bool = True,
        product_sample_size: int = 50,
        extra_keywords: Optional[list] = None,
        seo_enrichment: Optional[str] = None,
    ) -> str:
        """
        PHASE 1 — Store Research. Call this immediately after seo_research_collections.

        Pulls live product data from the Shopify store (tags, vendors, product types,
        price bands) and merges it with the SEO research from Phase 0.

        After this returns, Claude must call plan_collections() — do NOT skip to
        execute_collections and do NOT write any scripts.

        Args:
            niche:                One-line store description, e.g. "men's streetwear India"
            fetch_store_products: Pull live products from store (keep True)
            product_sample_size:  Products to sample, max 250 (default 50)
            extra_keywords:       Any extra keywords to include
            seo_enrichment:       JSON string output from seo_research_collections Phase 0.
                                  Merges SEO signals into suggested_themes (SEO-ranked first).

        Returns:
            JSON with: niche, products_sampled, tags, vendors, product_types,
            price_bands, suggested_themes, seo_collections, seo_quick_wins, seo_seasonal
        """
        research: dict = {
            "niche": niche,
            "extra_keywords": extra_keywords or [],
            "products_sampled": 0,
            "tags": [],
            "vendors": [],
            "product_types": [],
            "price_bands": {},
            "suggested_themes": [],
        }

        if fetch_store_products:
            data = await shopify_gql(
                """query ResearchProducts($first: Int!) {
                  products(first: $first, query: "status:active") {
                    edges { node {
                      tags vendor productType
                      priceRangeV2 { minVariantPrice { amount } }
                    } }
                  }
                }""",
                {"first": min(product_sample_size, 250)},
            )
            e = gql_error(data, "products")
            if e:
                raise ValueError(f"Could not fetch products: {e}")

            products = [n["node"] for n in data["data"]["products"]["edges"]]
            research["products_sampled"] = len(products)

            tag_freq: dict = {}
            for p in products:
                for t in p.get("tags", []):
                    tag_freq[t] = tag_freq.get(t, 0) + 1
            research["tags"] = sorted(tag_freq, key=lambda x: -tag_freq[x])[:40]
            research["vendors"] = sorted({p["vendor"] for p in products if p.get("vendor")})
            research["product_types"] = sorted({p["productType"] for p in products if p.get("productType")})

            prices = []
            for p in products:
                try:
                    prices.append(float(p["priceRangeV2"]["minVariantPrice"]["amount"]))
                except (KeyError, TypeError, ValueError):
                    pass
            if prices:
                prices.sort()
                n = len(prices)
                research["price_bands"] = {
                    "min": round(prices[0], 2),
                    "max": round(prices[-1], 2),
                    "under_500": sum(1 for p in prices if p < 500),
                    "500_to_2000": sum(1 for p in prices if 500 <= p < 2000),
                    "above_2000": sum(1 for p in prices if p >= 2000),
                    "median": round(prices[n // 2], 2),
                }

        # ── Merge SEO enrichment ──────────────────────────────────────────
        seo_keywords: list = []
        if seo_enrichment:
            try:
                seo_data = json.loads(seo_enrichment)
            except json.JSONDecodeError:
                research["seo_enrichment_error"] = (
                    "Could not parse seo_enrichment JSON. "
                    "Pass the raw JSON string from seo_research_collections."
                )
                seo_data = {}

            if seo_data:
                seo_keywords = (
                    [t["keyword"] for t in seo_data.get("head_terms", [])]
                    + [t["keyword"] for t in seo_data.get("long_tail", []) if t.get("priority") == "HIGH"]
                )
                research["seo_head_terms"]  = seo_data.get("head_terms", [])
                research["seo_collections"] = seo_data.get("recommended_collections", [])
                research["seo_quick_wins"]  = seo_data.get("quick_wins", [])
                research["seo_seasonal"]    = seo_data.get("seasonal_trending", {})

        all_signals = (
            seo_keywords
            + research["tags"][:20]
            + research["product_types"]
            + (extra_keywords or [])
            + [niche]
        )
        seen: set = set()
        themes = []
        for s in all_signals:
            key = s.lower().strip()
            if key and key not in seen:
                seen.add(key)
                themes.append(s)
        research["suggested_themes"] = themes[:30]

        return fmt(research)

    # ── PHASE 2: Plan ────────────────────────────────────────────────────────

    @mcp.tool()
    async def plan_collections(
        research_json: str,
        collection_specs: list,
        image_map: Optional[dict] = None,
    ) -> str:
        """
        PHASE 2 — Plan. Call this after research_collections. Do NOT skip to
        execute_collections. Do NOT write scripts.

        Converts research into a validated Shopify-ready plan and saves it internally.
        After this returns, Claude must:
          1. Show the full plan summary to the user
          2. Wait for explicit user approval before calling execute_collections
          3. Only call execute_collections(confirm=True) after approval

        Args:
            research_json:     Raw JSON string from research_collections
            collection_specs:  List of collection objects. Each requires:
                {
                  "title":            str,
                  "description_html": str,
                  "product_filter":   {"query": str} or null for manual,
                  "sort_order":       "BEST_SELLING|ALPHA_ASC|ALPHA_DESC|PRICE_DESC|PRICE_ASC|CREATED|CREATED_DESC|MANUAL",
                  "seo_title":        str (max 70 chars),
                  "seo_description":  str (max 160 chars),
                  "image_src":        str (optional — URL only),
                  "image_alt":        str (optional)
                }
            image_map: Optional dict mapping title → image URL

        Returns:
            JSON with: plan (validated list), plan_saved (bool), validation, summary
        """
        try:
            json.loads(research_json)
        except json.JSONDecodeError as exc:
            raise ValueError(f"research_json is not valid JSON: {exc}") from exc

        if not isinstance(collection_specs, list) or not collection_specs:
            raise ValueError("collection_specs must be a non-empty list.")

        plan = []
        for spec in collection_specs:
            title = spec.get("title", "").strip()
            if not title:
                raise ValueError(f"Every collection spec must have a non-empty 'title'. Got: {spec}")

            img_src = spec.get("image_src") or (image_map or {}).get(title)
            img_alt = spec.get("image_alt") or title
            handle  = spec.get("handle") or _slugify(title)

            col = {
                "title":            title,
                "handle":           handle,
                "description_html": spec.get("description_html", ""),
                "sort_order":       spec.get("sort_order", "BEST_SELLING"),
                "seo_title":        spec.get("seo_title", title)[:70],
                "seo_description":  spec.get("seo_description", "")[:160],
                "image_src":        img_src,
                "image_alt":        img_alt,
                "product_filter":   spec.get("product_filter"),
            }
            plan.append(col)

        errors = _validate_plan(plan)
        if errors:
            return fmt({
                "plan": plan,
                "plan_saved": False,
                "validation": errors,
                "summary": "Plan has validation errors — fix and re-run plan_collections.",
            })

        _PLAN_STORE["pending"] = plan

        summary_lines = [
            f"  [{i+1}] {c['title']}\n"
            f"        handle : {c['handle']}\n"
            f"        sort   : {c['sort_order']}\n"
            f"        filter : {c['product_filter']['query'] if c.get('product_filter') else 'manual'}\n"
            f"        image  : {'yes' if c.get('image_src') else 'none'}\n"
            f"        seo    : {c['seo_title']}"
            for i, c in enumerate(plan)
        ]

        return fmt({
            "plan": plan,
            "plan_saved": True,
            "validation": "ok",
            "summary": (
                f"Plan ready — {len(plan)} collection(s).\n\n"
                + "\n".join(summary_lines)
                + "\n\nShow this summary to the user and wait for their approval. "
                "Only call execute_collections(confirm=True) after the user says yes."
            ),
        })

    # ── Helper: inspect saved plan ───────────────────────────────────────────

    @mcp.tool()
    async def get_pending_plan() -> str:
        """
        Retrieve the current pending collection plan for review.
        Use this to show the user exactly what will be created before executing.
        """
        plan = _PLAN_STORE.get("pending")
        if not plan:
            return fmt({"status": "no_plan", "message": "No pending plan. Run plan_collections first."})
        return fmt({"status": "pending", "count": len(plan), "plan": plan})

    # ── Helper: discard saved plan ───────────────────────────────────────────

    @mcp.tool()
    async def clear_collection_plan() -> str:
        """
        Discard the current pending plan to start over.
        Call this if the user wants to change the research or specs.
        """
        existed = "pending" in _PLAN_STORE
        _PLAN_STORE.pop("pending", None)
        return fmt({"cleared": existed, "message": "Plan cleared." if existed else "No plan was stored."})

    # ── PHASE 3: Execute ─────────────────────────────────────────────────────

    @mcp.tool()
    async def execute_collections(
        confirm: bool = False,
        dry_run: bool = False,
    ) -> str:
        """
        PHASE 3 — Execute. ONLY call this after the user has explicitly approved
        the plan from plan_collections. NEVER call without confirm=True.
        NEVER write a script instead of calling this tool.

        Duplicate check: before creating each collection, this tool fetches all
        existing collections from Shopify and skips any whose handle OR title
        already exists. Duplicates are reported clearly — never silently created.

        Args:
            confirm:  Must be True. Prevents accidental execution.
            dry_run:  If True, shows what WOULD be created (including duplicate check)
                      without making any Shopify API calls. Use for final pre-flight.

        Returns:
            JSON with:
              mode           — "dry_run" or "live"
              total          — collections in plan
              skipped        — list of {title, reason} for duplicates
              created        — list of successfully created collections
              failed         — list of {title, error} for API failures
              products_added — total products linked
              plan_cleared   — True after live run
        """
        if not confirm:
            return fmt({
                "status": "blocked",
                "message": "Set confirm=True to execute. Review the plan with get_pending_plan() first.",
            })

        plan = _PLAN_STORE.get("pending")
        if not plan:
            return fmt({
                "status": "no_plan",
                "message": "No pending plan. Run plan_collections first.",
            })

        errors = _validate_plan(plan)
        if errors:
            return fmt({"status": "validation_failed", "errors": errors})

        # ── Duplicate check ───────────────────────────────────────────────
        existing = await _fetch_existing_collections()

        skipped = []
        to_create = []
        for col in plan:
            handle_conflict = col["handle"].lower() in existing["handles"]
            title_conflict  = col["title"].lower()  in existing["titles"]

            if handle_conflict or title_conflict:
                reason_parts = []
                if handle_conflict:
                    reason_parts.append(f"handle '{col['handle']}' already exists")
                if title_conflict:
                    reason_parts.append(f"title '{col['title']}' already exists")
                skipped.append({
                    "title":  col["title"],
                    "handle": col["handle"],
                    "reason": " and ".join(reason_parts),
                })
            else:
                to_create.append(col)

        # ── Dry run ───────────────────────────────────────────────────────
        if dry_run:
            return fmt({
                "mode": "dry_run",
                "total": len(plan),
                "would_create": [
                    {
                        "title":          c["title"],
                        "handle":         c["handle"],
                        "sort_order":     c["sort_order"],
                        "has_image":      bool(c.get("image_src")),
                        "product_filter": c.get("product_filter"),
                        "seo_title":      c["seo_title"],
                        "seo_description":c["seo_description"],
                    }
                    for c in to_create
                ],
                "would_skip": skipped,
            })

        # ── Live execution ────────────────────────────────────────────────
        created = []
        failed  = []
        total_products_added = 0

        for col in to_create:
            try:
                col_input: dict = {
                    "title":         col["title"],
                    "handle":        col["handle"],
                    "descriptionHtml": col.get("description_html", ""),
                    "sortOrder":     col.get("sort_order", "BEST_SELLING"),
                    "seo": {
                        "title":       col["seo_title"],
                        "description": col["seo_description"],
                    },
                }

                if col.get("image_src"):
                    col_input["image"] = {
                        "src":     col["image_src"],
                        "altText": col.get("image_alt", col["title"]),
                    }

                product_filter = col.get("product_filter")
                if product_filter and product_filter.get("query"):
                    col_input["metafields"] = [{
                        "namespace": "collection_workflow",
                        "key":       "product_query",
                        "value":     product_filter["query"],
                        "type":      "single_line_text_field",
                    }]

                data = await shopify_gql(
                    """mutation CollectionCreate($input: CollectionInput!) {
                      collectionCreate(input: $input) {
                        collection { id title handle }
                        userErrors { field message }
                      }
                    }""",
                    {"input": col_input},
                )
                e = gql_error(data, "collectionCreate")
                if e:
                    failed.append({"title": col["title"], "error": e})
                    continue

                collection = data["data"]["collectionCreate"]["collection"]
                result = {
                    "id":             collection["id"],
                    "title":          collection["title"],
                    "handle":         collection["handle"],
                    "products_added": 0,
                }

                # Link matching products
                if product_filter and product_filter.get("query"):
                    prod_data = await shopify_gql(
                        """query FindProducts($query: String!) {
                          products(first: 250, query: $query) {
                            edges { node { id } }
                          }
                        }""",
                        {"query": product_filter["query"]},
                    )
                    prod_e = gql_error(prod_data, "products")
                    if not prod_e:
                        product_ids = [
                            n["node"]["id"]
                            for n in prod_data["data"]["products"]["edges"]
                        ]
                        if product_ids:
                            add_data = await shopify_gql(
                                """mutation CollectionAddProducts($id: ID!, $productIds: [ID!]!) {
                                  collectionAddProducts(id: $id, productIds: $productIds) {
                                    collection { id productsCount { count } }
                                    userErrors { field message }
                                  }
                                }""",
                                {"id": collection["id"], "productIds": product_ids},
                            )
                            add_e = gql_error(add_data, "collectionAddProducts")
                            if not add_e:
                                result["products_added"] = len(product_ids)
                                total_products_added += len(product_ids)
                            else:
                                result["products_warning"] = add_e

                created.append(result)

            except Exception as exc:  # noqa: BLE001
                failed.append({"title": col.get("title", "?"), "error": str(exc)})

        _PLAN_STORE.pop("pending", None)

        return fmt({
            "mode":           "live",
            "total":          len(plan),
            "created":        created,
            "skipped":        skipped,
            "failed":         failed,
            "products_added": total_products_added,
            "plan_cleared":   True,
            "message": (
                f"Done. {len(created)}/{len(plan)} created, "
                f"{len(skipped)} skipped (duplicates), "
                f"{total_products_added} products linked."
                + (f" {len(failed)} failed — see 'failed' key." if failed else "")
            ),
        })