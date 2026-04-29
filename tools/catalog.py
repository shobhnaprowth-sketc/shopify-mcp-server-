"""
Catalog, Price List, Currency & Markets tools.

Tools registered:
  ── Catalogs (B2B) ──────────────────────────────────────────────────────────
  get_catalogs
  get_catalog_by_id
  create_catalog
  update_catalog
  delete_catalog
  ── Price Lists ─────────────────────────────────────────────────────────────
  get_price_lists
  get_price_list_by_id
  create_price_list
  update_price_list
  delete_price_list
  add_prices_to_price_list       (chunked 250 at a time)
  delete_prices_from_price_list
  ── Currencies ──────────────────────────────────────────────────────────────
  get_currencies
  ── Markets & Rollouts ──────────────────────────────────────────────────────
  get_markets
  get_market_by_id
  create_market
  update_market
  delete_market
  add_regions_to_market
  remove_regions_from_market     (parallel)
"""
from typing import Optional

from client import shopify_gql, gql_error, parallel_batch, fmt


def register_tools(mcp):

    # ── CATALOGS ──────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_catalogs(first: int = 50, query: Optional[str] = None) -> str:
        """List all B2B catalogs with price list and market associations.

        Args:
            first: Number to return (default 50)
            query: Filter query string
        """
        data = await shopify_gql(
            """query GetCatalogs($first: Int!, $query: String) {
              catalogs(first: $first, query: $query) { edges { node {
                id title status
                priceList { id name currency }
                markets(first: 10) { edges { node { id name handle enabled } } }
              } } }
            }""",
            {"first": first, "query": query},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["catalogs"]["edges"]])

    @mcp.tool()
    async def get_catalog_by_id(id: str) -> str:
        """Get a B2B catalog by ID with price list and market details.

        Args:
            id: Catalog GID
        """
        data = await shopify_gql(
            """query GetCatalog($id: ID!) {
              catalog(id: $id) { id title status
                priceList { id name currency fixedPricesCount }
                markets(first: 20) { edges { node { id name handle enabled primary } } }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["catalog"])

    @mcp.tool()
    async def create_catalog(
        title: str,
        status: str = "ACTIVE",
        price_list_id: Optional[str] = None,
    ) -> str:
        """Create a new B2B catalog.

        Args:
            title: Catalog title
            status: ACTIVE | DRAFT | ARCHIVED (default ACTIVE)
            price_list_id: Price list GID to associate
        """
        inp: dict = {"title": title, "status": status}
        if price_list_id:
            inp["priceListId"] = price_list_id
        data = await shopify_gql(
            """mutation CatalogCreate($input: CatalogCreateInput!) {
              catalogCreate(input: $input) { catalog { id title status } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "catalogCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["catalogCreate"]["catalog"])

    @mcp.tool()
    async def update_catalog(
        id: str,
        title: Optional[str] = None,
        status: Optional[str] = None,
        price_list_id: Optional[str] = None,
    ) -> str:
        """Update a B2B catalog.

        Args:
            id: Catalog GID
            title: New title
            status: ACTIVE | DRAFT | ARCHIVED
            price_list_id: New price list GID
        """
        inp: dict = {"id": id}
        if title:
            inp["title"] = title
        if status:
            inp["status"] = status
        if price_list_id:
            inp["priceListId"] = price_list_id
        data = await shopify_gql(
            """mutation CatalogUpdate($input: CatalogUpdateInput!) {
              catalogUpdate(input: $input) { catalog { id title status } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "catalogUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["catalogUpdate"]["catalog"])

    @mcp.tool()
    async def delete_catalog(id: str) -> str:
        """Delete a catalog by ID.

        Args:
            id: Catalog GID
        """
        data = await shopify_gql(
            """mutation CatalogDelete($id: ID!) {
              catalogDelete(id: $id) { deletedId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "catalogDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["catalogDelete"]["deletedId"]})

    # ── PRICE LISTS ───────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_price_lists(first: int = 50) -> str:
        """List all price lists with currency and adjustment settings.

        Args:
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetPriceLists($first: Int!) {
              priceLists(first: $first) { edges { node {
                id name currency fixedPricesCount
                parent { adjustment { type value } }
              } } }
            }""",
            {"first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["priceLists"]["edges"]])

    @mcp.tool()
    async def get_price_list_by_id(id: str, prices_first: int = 100) -> str:
        """Get a price list with its variant prices.

        Args:
            id: Price list GID
            prices_first: Number of prices to include (default 100)
        """
        data = await shopify_gql(
            """query GetPriceList($id: ID!, $pricesFirst: Int!) {
              priceList(id: $id) { id name currency fixedPricesCount
                parent { adjustment { type value } }
                prices(first: $pricesFirst) { edges { node {
                  price { amount currencyCode }
                  compareAtPrice { amount currencyCode }
                  variant { id title sku product { id title } }
                } } }
              }
            }""",
            {"id": id, "pricesFirst": prices_first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["priceList"])

    @mcp.tool()
    async def create_price_list(
        name: str,
        currency: str,
        adjustment_type: Optional[str] = None,
        adjustment_value: Optional[float] = None,
    ) -> str:
        """Create a price list for a specific currency.

        Args:
            name: Price list name
            currency: ISO currency code e.g. EUR, GBP, USD
            adjustment_type: PERCENTAGE | FIXED_AMOUNT | PRICE — how unpriced variants are adjusted
            adjustment_value: Adjustment value (percentage 0-100 or amount)
        """
        inp: dict = {"name": name, "currency": currency}
        if adjustment_type:
            inp["parent"] = {"adjustment": {"type": adjustment_type, "value": adjustment_value or 0}}
        data = await shopify_gql(
            """mutation PriceListCreate($input: PriceListCreateInput!) {
              priceListCreate(input: $input) { priceList { id name currency } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "priceListCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["priceListCreate"]["priceList"])

    @mcp.tool()
    async def update_price_list(
        id: str,
        name: Optional[str] = None,
        currency: Optional[str] = None,
        adjustment_type: Optional[str] = None,
        adjustment_value: Optional[float] = None,
    ) -> str:
        """Update a price list's name, currency or adjustment settings.

        Args:
            id: Price list GID
            name: New name
            currency: New ISO currency code
            adjustment_type: PERCENTAGE | FIXED_AMOUNT | PRICE
            adjustment_value: New adjustment value
        """
        inp: dict = {}
        if name:
            inp["name"] = name
        if currency:
            inp["currency"] = currency
        if adjustment_type:
            inp["parent"] = {"adjustment": {"type": adjustment_type, "value": adjustment_value or 0}}
        data = await shopify_gql(
            """mutation PriceListUpdate($id: ID!, $input: PriceListUpdateInput!) {
              priceListUpdate(id: $id, input: $input) { priceList { id name currency } userErrors { field message } }
            }""",
            {"id": id, "input": inp},
        )
        e = gql_error(data, "priceListUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["priceListUpdate"]["priceList"])

    @mcp.tool()
    async def delete_price_list(id: str) -> str:
        """Delete a price list.

        Args:
            id: Price list GID
        """
        data = await shopify_gql(
            """mutation PriceListDelete($id: ID!) {
              priceListDelete(id: $id) { deletedId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "priceListDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["priceListDelete"]["deletedId"]})

    @mcp.tool()
    async def add_prices_to_price_list(
        price_list_id: str,
        prices: list,
    ) -> str:
        """Bulk add or update variant prices in a price list (chunks of 250).

        Args:
            price_list_id: Price list GID
            prices: List of price objects. Each:
                variantId (str, required): Variant GID
                price (str, required): Amount e.g. "19.99"
                currencyCode (str, required): ISO currency code
                compareAtPrice (str, optional): Compare-at price
        """
        CHUNK = 250
        all_added: list = []
        for i in range(0, len(prices), CHUNK):
            chunk = prices[i : i + CHUNK]
            prices_input = [
                {
                    "variantId": p["variantId"],
                    "price": {"amount": p["price"], "currencyCode": p["currencyCode"]},
                    **({"compareAtPrice": {"amount": p["compareAtPrice"], "currencyCode": p["currencyCode"]}} if p.get("compareAtPrice") else {}),
                }
                for p in chunk
            ]
            data = await shopify_gql(
                """mutation PriceListFixedPricesAdd($priceListId: ID!, $prices: [PriceListPriceInput!]!) {
                  priceListFixedPricesAdd(priceListId: $priceListId, prices: $prices) {
                    prices { price { amount currencyCode } variant { id title } }
                    userErrors { field message }
                  }
                }""",
                {"priceListId": price_list_id, "prices": prices_input},
            )
            e = gql_error(data, "priceListFixedPricesAdd")
            if e:
                raise ValueError(f"Chunk {i // CHUNK + 1}: {e}")
            all_added.extend(data["data"]["priceListFixedPricesAdd"]["prices"] or [])
        return fmt({"added": len(all_added), "prices": all_added})

    @mcp.tool()
    async def delete_prices_from_price_list(
        price_list_id: str,
        variant_ids: list,
    ) -> str:
        """Remove fixed prices for specific variants from a price list.

        Args:
            price_list_id: Price list GID
            variant_ids: List of variant GIDs to remove pricing for
        """
        data = await shopify_gql(
            """mutation PriceListFixedPricesByVariantDelete($priceListId: ID!, $variantIds: [ID!]!) {
              priceListFixedPricesByVariantDelete(priceListId: $priceListId, variantIds: $variantIds) {
                deletedFixedPriceVariantIds userErrors { field message }
              }
            }""",
            {"priceListId": price_list_id, "variantIds": variant_ids},
        )
        e = gql_error(data, "priceListFixedPricesByVariantDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["priceListFixedPricesByVariantDelete"]["deletedFixedPriceVariantIds"]})

    # ── CURRENCIES ────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_currencies() -> str:
        """Get the shop's primary currency and all enabled presentment currencies."""
        data = await shopify_gql(
            """query GetCurrencies {
              shop { currencyCode enabledPresentmentCurrencies
                currencyFormats { moneyFormat moneyWithCurrencyFormat }
              }
            }"""
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["shop"])

    # ── MARKETS ───────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_markets(first: int = 50) -> str:
        """List all markets with regions, currency settings and web presence.

        Args:
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetMarkets($first: Int!) {
              markets(first: $first) { edges { node {
                id name handle enabled primary
                regions(first: 20) { edges { node {
                  id ... on MarketRegionCountry { code name currency { currencyCode } }
                } } }
                webPresence { id rootUrls { locale url } subfolderSuffix domain { id host } }
                currencySetting { baseCurrency { currencyCode } localCurrencies }
              } } }
            }""",
            {"first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["markets"]["edges"]])

    @mcp.tool()
    async def get_market_by_id(id: str) -> str:
        """Get a single market with full details.

        Args:
            id: Market GID
        """
        data = await shopify_gql(
            """query GetMarket($id: ID!) {
              market(id: $id) { id name handle enabled primary
                regions(first: 50) { edges { node {
                  id ... on MarketRegionCountry { code name currency { currencyCode } }
                } } }
                webPresence { id rootUrls { locale url } subfolderSuffix domain { id host } }
                currencySetting { baseCurrency { currencyCode } localCurrencies }
                priceList { id name currency }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["market"])

    @mcp.tool()
    async def create_market(
        name: str,
        handle: Optional[str] = None,
        enabled: bool = True,
        regions: Optional[list] = None,
    ) -> str:
        """Create a new market with specified country regions.

        Args:
            name: Market name
            handle: URL slug handle
            enabled: Whether to enable immediately (default True)
            regions: List of {"code": "US"} objects with ISO 3166-1 alpha-2 country codes
        """
        inp: dict = {"name": name, "enabled": enabled}
        if handle:
            inp["handle"] = handle
        if regions:
            inp["regions"] = [{"code": r["code"]} for r in regions]
        data = await shopify_gql(
            """mutation MarketCreate($input: MarketCreateInput!) {
              marketCreate(input: $input) { market { id name handle enabled } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "marketCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["marketCreate"]["market"])

    @mcp.tool()
    async def update_market(
        id: str,
        name: Optional[str] = None,
        handle: Optional[str] = None,
        enabled: Optional[bool] = None,
    ) -> str:
        """Update a market's name, handle or enabled status.

        Args:
            id: Market GID
            name: New name
            handle: New URL handle
            enabled: Enable or disable the market
        """
        inp: dict = {}
        if name is not None:
            inp["name"] = name
        if handle is not None:
            inp["handle"] = handle
        if enabled is not None:
            inp["enabled"] = enabled
        data = await shopify_gql(
            """mutation MarketUpdate($id: ID!, $input: MarketUpdateInput!) {
              marketUpdate(id: $id, input: $input) { market { id name handle enabled } userErrors { field message } }
            }""",
            {"id": id, "input": inp},
        )
        e = gql_error(data, "marketUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["marketUpdate"]["market"])

    @mcp.tool()
    async def delete_market(id: str) -> str:
        """Delete a non-primary market.

        Args:
            id: Market GID
        """
        data = await shopify_gql(
            """mutation MarketDelete($id: ID!) {
              marketDelete(id: $id) { deletedId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "marketDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["marketDelete"]["deletedId"]})

    @mcp.tool()
    async def add_regions_to_market(
        market_id: str,
        country_codes: list,
    ) -> str:
        """Add country regions to an existing market.

        Args:
            market_id: Market GID
            country_codes: List of ISO 3166-1 alpha-2 country codes e.g. ["US", "CA"]
        """
        inp = [{"code": c} for c in country_codes]
        data = await shopify_gql(
            """mutation MarketRegionCreate($marketId: ID!, $input: [MarketRegionCreateInput!]!) {
              marketRegionCreate(marketId: $marketId, input: $input) {
                market { id name } userErrors { field message }
              }
            }""",
            {"marketId": market_id, "input": inp},
        )
        e = gql_error(data, "marketRegionCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["marketRegionCreate"]["market"])

    @mcp.tool()
    async def remove_regions_from_market(region_ids: list) -> str:
        """Remove regions from a market in parallel (5 concurrent).

        Args:
            region_ids: List of market region GIDs to remove
        """
        async def _delete(region_id: str) -> dict:
            r = await shopify_gql(
                """mutation MarketRegionDelete($id: ID!) {
                  marketRegionDelete(id: $id) { deletedId userErrors { field message } }
                }""",
                {"id": region_id},
            )
            ue = (r.get("data") or {}).get("marketRegionDelete", {}).get("userErrors", [])
            if r.get("errors") or ue:
                return {"id": region_id, "error": (r.get("errors") or [{}])[0].get("message") or ue[0]["message"]}
            return {"id": region_id, "deleted": r["data"]["marketRegionDelete"]["deletedId"]}

        return fmt(await parallel_batch(region_ids, _delete))
