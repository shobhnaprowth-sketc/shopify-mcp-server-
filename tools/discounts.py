"""
Discounts tools (code-based and automatic).

Tools registered:
  get_discounts                      list both code + automatic discounts
  get_discount_by_id                 single discount details
  get_discount_redeem_codes          list redeem codes for a code discount
  create_discount_code_basic         percentage or fixed-amount code
  create_discount_code_free_shipping free shipping code
  create_automatic_discount_basic    automatic % or fixed-amount discount
  create_automatic_discount_free_shipping automatic free shipping
  update_discount_code               update title, usage limit, dates
  update_automatic_discount          update title, dates
  delete_discount_code               delete a code discount
  delete_automatic_discount          delete an automatic discount
  bulk_create_discount_codes         create many codes in parallel (5 concurrent)
"""
import time
from typing import Optional

from client import shopify_gql, gql_error, parallel_batch, fmt


# ── Shared GraphQL fragments ──────────────────────────────────────────────────
_CODE_DISCOUNT_FIELDS = """
  id
  codeDiscount {
    ... on DiscountCodeBasic {
      title status usageLimit
      startsAt endsAt
      codes(first: 5) { edges { node { code usageCount } } }
      customerGets {
        value {
          ... on DiscountPercentage { percentage }
          ... on DiscountAmount { amount { amount currencyCode } }
        }
      }
    }
    ... on DiscountCodeBxgy  { title status startsAt endsAt codes(first: 5) { edges { node { code } } } }
    ... on DiscountCodeFreeShipping { title status startsAt endsAt codes(first: 5) { edges { node { code } } } }
  }
"""

_AUTO_DISCOUNT_FIELDS = """
  id
  automaticDiscount {
    ... on DiscountAutomaticBasic {
      title status startsAt endsAt
      customerGets { value { ... on DiscountPercentage { percentage } ... on DiscountAmount { amount { amount currencyCode } } } }
    }
    ... on DiscountAutomaticBxgy        { title status startsAt endsAt }
    ... on DiscountAutomaticFreeShipping { title status startsAt endsAt }
  }
"""


def register_tools(mcp):

    @mcp.tool()
    async def get_discounts(
        first: int = 50,
        discount_type: str = "all",
        query: Optional[str] = None,
    ) -> str:
        """List discounts. Fetches code and/or automatic discounts in parallel.

        Args:
            first: Number of each type to return (default 50)
            discount_type: 'code' | 'automatic' | 'all' (default 'all')
            query: Filter e.g. 'status:ACTIVE'
        """
        fetch_code = discount_type in ("code", "all")
        fetch_auto = discount_type in ("automatic", "all")

        import asyncio
        tasks = []
        if fetch_code:
            tasks.append(shopify_gql(f"query GetCode($first: Int!, $query: String) {{ codeDiscountNodes(first: $first, query: $query) {{ edges {{ node {{ {_CODE_DISCOUNT_FIELDS} }} }} }} }}", {"first": first, "query": query}))
        else:
            tasks.append(None)
        if fetch_auto:
            tasks.append(shopify_gql(f"query GetAuto($first: Int!, $query: String) {{ automaticDiscountNodes(first: $first, query: $query) {{ edges {{ node {{ {_AUTO_DISCOUNT_FIELDS} }} }} }} }}", {"first": first, "query": query}))
        else:
            tasks.append(None)

        results = await asyncio.gather(*[t for t in tasks if t is not None])
        idx = 0
        out: dict = {}
        if fetch_code:
            r = results[idx]; idx += 1
            if r.get("errors"):
                raise ValueError(f"GraphQL Error: {r['errors']}")
            out["codeDiscounts"] = [n["node"] for n in r["data"]["codeDiscountNodes"]["edges"]]
        if fetch_auto:
            r = results[idx]; idx += 1
            if r.get("errors"):
                raise ValueError(f"GraphQL Error: {r['errors']}")
            out["automaticDiscounts"] = [n["node"] for n in r["data"]["automaticDiscountNodes"]["edges"]]
        return fmt(out)

    @mcp.tool()
    async def get_discount_by_id(
        id: str,
        discount_type: str = "code",
    ) -> str:
        """Get full details for a single discount.

        Args:
            id: DiscountCodeNode or DiscountAutomaticNode GID
            discount_type: 'code' | 'automatic' (required, default 'code')
        """
        if discount_type == "code":
            data = await shopify_gql(f"query GetCodeDiscount($id: ID!) {{ codeDiscountNode(id: $id) {{ {_CODE_DISCOUNT_FIELDS} }} }}", {"id": id})
            if data.get("errors"):
                raise ValueError(f"GraphQL Error: {data['errors']}")
            return fmt(data["data"]["codeDiscountNode"])
        data = await shopify_gql(f"query GetAutoDiscount($id: ID!) {{ automaticDiscountNode(id: $id) {{ {_AUTO_DISCOUNT_FIELDS} }} }}", {"id": id})
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["automaticDiscountNode"])

    @mcp.tool()
    async def get_discount_redeem_codes(
        discount_id: str,
        first: int = 100,
    ) -> str:
        """Get all redeem codes for a code discount with usage counts.

        Args:
            discount_id: DiscountCodeNode GID
            first: Number of codes to return (default 100)
        """
        data = await shopify_gql(
            """query GetRedeemCodes($id: ID!, $first: Int!) {
              codeDiscountNode(id: $id) {
                id
                codeDiscount {
                  ... on DiscountCodeBasic { title codes(first: $first) { edges { node { id code usageCount } } } }
                  ... on DiscountCodeBxgy { title codes(first: $first) { edges { node { id code usageCount } } } }
                  ... on DiscountCodeFreeShipping { title codes(first: $first) { edges { node { id code usageCount } } } }
                }
              }
            }""",
            {"id": discount_id, "first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["codeDiscountNode"])

    @mcp.tool()
    async def create_discount_code_basic(
        title: str,
        code: str,
        value_type: str,
        value: float,
        currency_code: str = "USD",
        applies_once_per_customer: bool = False,
        usage_limit: Optional[int] = None,
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
        minimum_subtotal: Optional[str] = None,
        minimum_quantity: Optional[int] = None,
    ) -> str:
        """Create a percentage or fixed-amount discount code.

        Args:
            title: Internal discount title
            code: Discount code customers enter
            value_type: 'PERCENTAGE' or 'FIXED_AMOUNT'
            value: Percentage 0-100 or fixed amount
            currency_code: Currency for fixed amount e.g. USD (default USD)
            applies_once_per_customer: Limit one use per customer (default False)
            usage_limit: Total usage cap (None = unlimited)
            starts_at: ISO 8601 start datetime
            ends_at: ISO 8601 expiry datetime
            minimum_subtotal: Minimum order subtotal e.g. "50.00"
            minimum_quantity: Minimum item count
        """
        customer_gets: dict = {
            "value": (
                {"percentage": value / 100}
                if value_type == "PERCENTAGE"
                else {"discountAmount": {"amount": str(value), "currencyCode": currency_code, "appliesOnEachItem": False}}
            ),
            "items": {"all": True},
        }
        inp: dict = {"title": title, "code": code, "customerGets": customer_gets, "appliesOncePerCustomer": applies_once_per_customer}
        if usage_limit is not None:
            inp["usageLimit"] = usage_limit
        if starts_at:
            inp["startsAt"] = starts_at
        if ends_at:
            inp["endsAt"] = ends_at
        if minimum_subtotal:
            inp["minimumRequirement"] = {"subtotal": {"greaterThanOrEqualToSubtotal": minimum_subtotal}}
        elif minimum_quantity is not None:
            inp["minimumRequirement"] = {"quantity": {"greaterThanOrEqualToQuantity": str(minimum_quantity)}}

        data = await shopify_gql(
            """mutation DiscountCodeBasicCreate($basicCodeDiscount: DiscountCodeBasicInput!) {
              discountCodeBasicCreate(basicCodeDiscount: $basicCodeDiscount) {
                codeDiscountNode { id codeDiscount { ... on DiscountCodeBasic { title status } } }
                userErrors { field message }
              }
            }""",
            {"basicCodeDiscount": inp},
        )
        e = gql_error(data, "discountCodeBasicCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountCodeBasicCreate"]["codeDiscountNode"])

    @mcp.tool()
    async def create_discount_code_free_shipping(
        title: str,
        code: str,
        applies_once_per_customer: bool = False,
        usage_limit: Optional[int] = None,
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
        minimum_subtotal: Optional[str] = None,
        maximum_shipping_price: Optional[str] = None,
    ) -> str:
        """Create a free shipping discount code.

        Args:
            title: Internal title
            code: Discount code
            applies_once_per_customer: One use per customer
            usage_limit: Total usage cap
            starts_at: ISO 8601 start datetime
            ends_at: ISO 8601 expiry
            minimum_subtotal: Minimum order subtotal e.g. "50.00"
            maximum_shipping_price: Max shipping amount to discount e.g. "15.00"
        """
        inp: dict = {"title": title, "code": code, "appliesOncePerCustomer": applies_once_per_customer}
        if usage_limit is not None:
            inp["usageLimit"] = usage_limit
        if starts_at:
            inp["startsAt"] = starts_at
        if ends_at:
            inp["endsAt"] = ends_at
        if minimum_subtotal:
            inp["minimumRequirement"] = {"subtotal": {"greaterThanOrEqualToSubtotal": minimum_subtotal}}
        if maximum_shipping_price:
            inp["maximumShippingPrice"] = {"amount": maximum_shipping_price, "currencyCode": "USD"}

        data = await shopify_gql(
            """mutation DiscountCodeFreeShippingCreate($freeShippingCodeDiscount: DiscountCodeFreeShippingInput!) {
              discountCodeFreeShippingCreate(freeShippingCodeDiscount: $freeShippingCodeDiscount) {
                codeDiscountNode { id codeDiscount { ... on DiscountCodeFreeShipping { title status } } }
                userErrors { field message }
              }
            }""",
            {"freeShippingCodeDiscount": inp},
        )
        e = gql_error(data, "discountCodeFreeShippingCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountCodeFreeShippingCreate"]["codeDiscountNode"])

    @mcp.tool()
    async def create_automatic_discount_basic(
        title: str,
        value_type: str,
        value: float,
        currency_code: str = "USD",
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
        minimum_subtotal: Optional[str] = None,
        minimum_quantity: Optional[int] = None,
    ) -> str:
        """Create an automatic discount (no code needed) — percentage or fixed amount.

        Args:
            title: Discount title shown in cart
            value_type: 'PERCENTAGE' or 'FIXED_AMOUNT'
            value: Percentage 0-100 or fixed amount
            currency_code: Currency code (default USD)
            starts_at: ISO 8601 start datetime
            ends_at: ISO 8601 expiry
            minimum_subtotal: Minimum order subtotal
            minimum_quantity: Minimum item count
        """
        customer_gets: dict = {
            "value": ({"percentage": value / 100} if value_type == "PERCENTAGE" else {"discountAmount": {"amount": str(value), "currencyCode": currency_code, "appliesOnEachItem": False}}),
            "items": {"all": True},
        }
        inp: dict = {"title": title, "customerGets": customer_gets}
        if starts_at:
            inp["startsAt"] = starts_at
        if ends_at:
            inp["endsAt"] = ends_at
        if minimum_subtotal:
            inp["minimumRequirement"] = {"subtotal": {"greaterThanOrEqualToSubtotal": minimum_subtotal}}
        elif minimum_quantity is not None:
            inp["minimumRequirement"] = {"quantity": {"greaterThanOrEqualToQuantity": str(minimum_quantity)}}

        data = await shopify_gql(
            """mutation DiscountAutomaticBasicCreate($automaticBasicDiscount: DiscountAutomaticBasicInput!) {
              discountAutomaticBasicCreate(automaticBasicDiscount: $automaticBasicDiscount) {
                automaticDiscountNode { id automaticDiscount { ... on DiscountAutomaticBasic { title status } } }
                userErrors { field message }
              }
            }""",
            {"automaticBasicDiscount": inp},
        )
        e = gql_error(data, "discountAutomaticBasicCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountAutomaticBasicCreate"]["automaticDiscountNode"])

    @mcp.tool()
    async def create_automatic_discount_free_shipping(
        title: str,
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
        minimum_subtotal: Optional[str] = None,
        maximum_shipping_price: Optional[str] = None,
    ) -> str:
        """Create an automatic free shipping discount.

        Args:
            title: Discount title
            starts_at: ISO 8601 start datetime
            ends_at: ISO 8601 expiry
            minimum_subtotal: Minimum order subtotal
            maximum_shipping_price: Cap on shipping amount discounted
        """
        inp: dict = {"title": title}
        if starts_at:
            inp["startsAt"] = starts_at
        if ends_at:
            inp["endsAt"] = ends_at
        if minimum_subtotal:
            inp["minimumRequirement"] = {"subtotal": {"greaterThanOrEqualToSubtotal": minimum_subtotal}}
        if maximum_shipping_price:
            inp["maximumShippingPrice"] = {"amount": maximum_shipping_price, "currencyCode": "USD"}
        data = await shopify_gql(
            """mutation DiscountAutomaticFreeShippingCreate($freeShippingAutomaticDiscount: DiscountAutomaticFreeShippingInput!) {
              discountAutomaticFreeShippingCreate(freeShippingAutomaticDiscount: $freeShippingAutomaticDiscount) {
                automaticDiscountNode { id automaticDiscount { ... on DiscountAutomaticFreeShipping { title status } } }
                userErrors { field message }
              }
            }""",
            {"freeShippingAutomaticDiscount": inp},
        )
        e = gql_error(data, "discountAutomaticFreeShippingCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountAutomaticFreeShippingCreate"]["automaticDiscountNode"])

    @mcp.tool()
    async def update_discount_code(
        id: str,
        title: Optional[str] = None,
        usage_limit: Optional[int] = None,
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
    ) -> str:
        """Update a code discount's title, usage limit or active dates.

        Args:
            id: DiscountCodeNode GID
            title: New title
            usage_limit: New usage cap
            starts_at: New start datetime
            ends_at: New expiry datetime (pass empty string to remove)
        """
        inp: dict = {}
        if title is not None:
            inp["title"] = title
        if usage_limit is not None:
            inp["usageLimit"] = usage_limit
        if starts_at is not None:
            inp["startsAt"] = starts_at
        if ends_at is not None:
            inp["endsAt"] = ends_at or None
        data = await shopify_gql(
            """mutation DiscountCodeBasicUpdate($id: ID!, $basicCodeDiscount: DiscountCodeBasicInput!) {
              discountCodeBasicUpdate(id: $id, basicCodeDiscount: $basicCodeDiscount) {
                codeDiscountNode { id codeDiscount { ... on DiscountCodeBasic { title status } } }
                userErrors { field message }
              }
            }""",
            {"id": id, "basicCodeDiscount": inp},
        )
        e = gql_error(data, "discountCodeBasicUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountCodeBasicUpdate"]["codeDiscountNode"])

    @mcp.tool()
    async def update_automatic_discount(
        id: str,
        title: Optional[str] = None,
        starts_at: Optional[str] = None,
        ends_at: Optional[str] = None,
    ) -> str:
        """Update an automatic discount's title or active dates.

        Args:
            id: DiscountAutomaticNode GID
            title: New title
            starts_at: New start datetime
            ends_at: New expiry datetime
        """
        inp: dict = {}
        if title is not None:
            inp["title"] = title
        if starts_at is not None:
            inp["startsAt"] = starts_at
        if ends_at is not None:
            inp["endsAt"] = ends_at or None
        data = await shopify_gql(
            """mutation DiscountAutomaticBasicUpdate($id: ID!, $automaticBasicDiscount: DiscountAutomaticBasicInput!) {
              discountAutomaticBasicUpdate(id: $id, automaticBasicDiscount: $automaticBasicDiscount) {
                automaticDiscountNode { id automaticDiscount { ... on DiscountAutomaticBasic { title status } } }
                userErrors { field message }
              }
            }""",
            {"id": id, "automaticBasicDiscount": inp},
        )
        e = gql_error(data, "discountAutomaticBasicUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["discountAutomaticBasicUpdate"]["automaticDiscountNode"])

    @mcp.tool()
    async def delete_discount_code(id: str) -> str:
        """Delete a code discount.

        Args:
            id: DiscountCodeNode GID
        """
        data = await shopify_gql(
            """mutation DiscountCodeDelete($id: ID!) {
              discountCodeDelete(id: $id) { deletedCodeDiscountId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "discountCodeDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["discountCodeDelete"]["deletedCodeDiscountId"]})

    @mcp.tool()
    async def delete_automatic_discount(id: str) -> str:
        """Delete an automatic discount.

        Args:
            id: DiscountAutomaticNode GID
        """
        data = await shopify_gql(
            """mutation DiscountAutomaticDelete($id: ID!) {
              discountAutomaticDelete(id: $id) { deletedAutomaticDiscountId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "discountAutomaticDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["discountAutomaticDelete"]["deletedAutomaticDiscountId"]})

    @mcp.tool()
    async def bulk_create_discount_codes(discounts: list) -> str:
        """Create multiple discount codes in parallel (5 concurrent). Returns elapsed time.

        Args:
            discounts: List of discount objects. Each:
                title (str, required)
                code (str, required)
                value_type (str, required): 'PERCENTAGE' or 'FIXED_AMOUNT'
                value (float, required)
                currency_code (str, default 'USD')
                usage_limit (int, optional)
                starts_at (str, optional ISO 8601)
                ends_at (str, optional ISO 8601)
        """
        start = time.monotonic()

        async def _create(d: dict) -> dict:
            customer_gets: dict = {
                "value": ({"percentage": d["value"] / 100} if d["value_type"] == "PERCENTAGE" else {"discountAmount": {"amount": str(d["value"]), "currencyCode": d.get("currency_code", "USD"), "appliesOnEachItem": False}}),
                "items": {"all": True},
            }
            inp: dict = {"title": d["title"], "code": d["code"], "customerGets": customer_gets}
            if d.get("usage_limit"):
                inp["usageLimit"] = d["usage_limit"]
            if d.get("starts_at"):
                inp["startsAt"] = d["starts_at"]
            if d.get("ends_at"):
                inp["endsAt"] = d["ends_at"]
            r = await shopify_gql(
                """mutation DiscountCodeBasicCreate($basicCodeDiscount: DiscountCodeBasicInput!) {
                  discountCodeBasicCreate(basicCodeDiscount: $basicCodeDiscount) {
                    codeDiscountNode { id codeDiscount { ... on DiscountCodeBasic { title status } } }
                    userErrors { field message }
                  }
                }""",
                {"basicCodeDiscount": inp},
            )
            ue = (r.get("data") or {}).get("discountCodeBasicCreate", {}).get("userErrors", [])
            if r.get("errors") or ue:
                return {"code": d["code"], "error": (r.get("errors") or [{}])[0].get("message") or ue[0]["message"]}
            return {"code": d["code"], "id": r["data"]["discountCodeBasicCreate"]["codeDiscountNode"]["id"], "success": True}

        results = await parallel_batch(discounts, _create)
        elapsed = f"{time.monotonic() - start:.1f}s"
        success_count = sum(1 for r in results if r.get("success"))
        return fmt({"created": success_count, "total": len(discounts), "elapsed": elapsed, "note": f"Bulk creation of {len(discounts)} codes completed in {elapsed}" if len(discounts) > 10 else None, "results": results})
