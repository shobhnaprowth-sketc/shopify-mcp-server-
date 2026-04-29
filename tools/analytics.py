"""
Analytics, Reports, Marketing Campaigns & Attribution tools.

Tools registered:
  ── ShopifyQL (raw + prebuilt queries) ──────────────────────────────────────
  run_shopifyql_query          execute any ShopifyQL query
  get_revenue_overview         total revenue, orders, AOV for a period
  get_sales_by_channel         revenue breakdown by sales channel
  get_top_products_analytics   best-sellers by revenue or quantity
  get_sales_over_time          daily/weekly/monthly sales trend
  get_customer_acquisition     new vs. returning customer breakdown
  get_conversion_analytics     sessions + conversion funnel
  ── Reports ─────────────────────────────────────────────────────────────────
  get_reports
  get_report_by_id
  create_report
  update_report
  delete_report
  ── Marketing Activities & Campaigns ────────────────────────────────────────
  get_marketing_activities
  get_marketing_activity_by_id
  create_marketing_activity
  update_marketing_activity
  delete_marketing_activity
  ── Attribution ─────────────────────────────────────────────────────────────
  get_channel_attribution      revenue by marketing channel type
  get_utm_attribution          revenue by UTM source and medium
"""
import asyncio
from datetime import datetime, timedelta
from typing import Optional

from client import shopify_gql, gql_error, fmt


def _default_range(days: int = 30) -> tuple[str, str]:
    """Return (since, until) as YYYY-MM-DD strings."""
    until = datetime.utcnow()
    since = until - timedelta(days=days)
    return since.strftime("%Y-%m-%d"), until.strftime("%Y-%m-%d")


async def _run_ql(query: str) -> dict:
    """Execute a ShopifyQL query and return the raw response dict."""
    data = await shopify_gql(
        """query RunShopifyQL($query: String!) {
          shopifyqlQuery(query: $query) {
            ... on TableResponse {
              tableData { headers { name dataType } rowData }
            }
            ... on ChartResponse {
              chartData { xAxisLabels dataSeries { name data { x y } } }
            }
            parseErrors { code message }
          }
        }""",
        {"query": query},
    )
    if data.get("errors"):
        raise ValueError(f"GraphQL Error: {data['errors']}")
    result = data["data"]["shopifyqlQuery"]
    if result.get("parseErrors"):
        errs = "; ".join(e["message"] for e in result["parseErrors"])
        raise ValueError(f"ShopifyQL parse error: {errs}")
    return result


def register_tools(mcp):

    # ── SHOPIFYQL ─────────────────────────────────────────────────────────────

    @mcp.tool()
    async def run_shopifyql_query(query: str) -> str:
        """Execute a raw ShopifyQL query. Returns table or chart data.

        ShopifyQL uses SQL-like syntax. Examples:
          FROM sales SHOW sum(net_sales) SINCE -30d UNTIL today
          FROM sessions SHOW sum(sessions) GROUP BY day SINCE -7d UNTIL today
          FROM sales SHOW sum(net_sales) GROUP BY product_title ORDER BY sum(net_sales) DESC LIMIT 20

        Args:
            query: Complete ShopifyQL query string
        """
        result = await _run_ql(query)
        return fmt(result)

    @mcp.tool()
    async def get_revenue_overview(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get revenue summary: total sales, order count and AOV for a date range.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        result = await _run_ql(
            f"FROM sales SHOW sum(net_sales) AS total_revenue, count(orders) AS total_orders, avg(net_sales) AS aov SINCE {since} UNTIL {until}"
        )
        return fmt({"period": {"since": since, "until": until}, "data": result})

    @mcp.tool()
    async def get_sales_by_channel(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get revenue and order counts broken down by sales channel.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        result = await _run_ql(
            f"FROM sales SHOW sum(net_sales) AS revenue, count(orders) AS orders GROUP BY sales_channel SINCE {since} UNTIL {until} ORDER BY revenue DESC"
        )
        return fmt({"period": {"since": since, "until": until}, "data": result})

    @mcp.tool()
    async def get_top_products_analytics(
        since: Optional[str] = None,
        until: Optional[str] = None,
        limit: int = 20,
        sort_by: str = "revenue",
    ) -> str:
        """Get top selling products by revenue or quantity.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
            limit: Number of top products (default 20)
            sort_by: 'revenue' or 'quantity' (default 'revenue')
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        metric = "sum(net_quantity) AS units_sold" if sort_by == "quantity" else "sum(net_sales) AS revenue"
        order_col = "units_sold" if sort_by == "quantity" else "revenue"
        result = await _run_ql(
            f"FROM sales SHOW {metric}, sum(net_sales) AS revenue, sum(net_quantity) AS units_sold "
            f"GROUP BY product_title SINCE {since} UNTIL {until} ORDER BY {order_col} DESC LIMIT {limit}"
        )
        return fmt({"period": {"since": since, "until": until}, "sortBy": sort_by, "data": result})

    @mcp.tool()
    async def get_sales_over_time(
        since: Optional[str] = None,
        until: Optional[str] = None,
        granularity: str = "day",
    ) -> str:
        """Get sales trend over time (daily / weekly / monthly).

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
            granularity: 'day' | 'week' | 'month' (default 'day')
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        result = await _run_ql(
            f"FROM sales SHOW sum(net_sales) AS revenue, count(orders) AS orders "
            f"GROUP BY {granularity} SINCE {since} UNTIL {until}"
        )
        return fmt({"period": {"since": since, "until": until}, "granularity": granularity, "data": result})

    @mcp.tool()
    async def get_customer_acquisition(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get new vs. returning customer counts and revenue for a date range.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        result = await _run_ql(
            f"FROM sales SHOW count(orders) AS orders, sum(net_sales) AS revenue "
            f"GROUP BY customer_type SINCE {since} UNTIL {until}"
        )
        return fmt({"period": {"since": since, "until": until}, "data": result})

    @mcp.tool()
    async def get_conversion_analytics(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get sessions, conversions and revenue in parallel for a date range.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        sessions_q = f"FROM sessions SHOW sum(sessions) AS sessions, sum(orders_placed) AS conversions SINCE {since} UNTIL {until}"
        orders_q = f"FROM sales SHOW count(orders) AS orders, sum(net_sales) AS revenue SINCE {since} UNTIL {until}"
        sessions_result, orders_result = await asyncio.gather(_run_ql(sessions_q), _run_ql(orders_q))
        return fmt({"period": {"since": since, "until": until}, "sessions": sessions_result, "orders": orders_result})

    # ── REPORTS ───────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_reports(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List saved ShopifyQL analytics reports.

        Args:
            first: Number to return (default 50)
            query: Filter by name
        """
        data = await shopify_gql(
            """query GetReports($first: Int!, $query: String) {
              reports(first: $first, query: $query) { edges { node {
                id name category shopifyqlQuery createdAt updatedAt
              } } }
            }""",
            {"first": first, "query": query},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["reports"]["edges"]])

    @mcp.tool()
    async def get_report_by_id(id: str) -> str:
        """Get a saved report by ID.

        Args:
            id: Report GID
        """
        data = await shopify_gql(
            """query GetReport($id: ID!) {
              report(id: $id) { id name category shopifyqlQuery createdAt updatedAt }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["report"])

    @mcp.tool()
    async def create_report(
        name: str,
        shopifyql_query: str,
    ) -> str:
        """Create a saved ShopifyQL analytics report.

        Args:
            name: Report name
            shopifyql_query: The ShopifyQL query to save e.g. 'FROM sales SHOW sum(net_sales) SINCE -30d UNTIL today'
        """
        data = await shopify_gql(
            """mutation ReportCreate($input: ReportInput!) {
              reportCreate(input: $input) {
                report { id name category shopifyqlQuery }
                userErrors { field message }
              }
            }""",
            {"input": {"name": name, "shopifyqlQuery": shopifyql_query}},
        )
        e = gql_error(data, "reportCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["reportCreate"]["report"])

    @mcp.tool()
    async def update_report(
        id: str,
        name: Optional[str] = None,
        shopifyql_query: Optional[str] = None,
    ) -> str:
        """Update a saved report's name or query.

        Args:
            id: Report GID
            name: New name
            shopifyql_query: New ShopifyQL query
        """
        inp: dict = {}
        if name is not None:
            inp["name"] = name
        if shopifyql_query is not None:
            inp["shopifyqlQuery"] = shopifyql_query
        data = await shopify_gql(
            """mutation ReportUpdate($id: ID!, $input: ReportInput!) {
              reportUpdate(id: $id, input: $input) {
                report { id name category shopifyqlQuery }
                userErrors { field message }
              }
            }""",
            {"id": id, "input": inp},
        )
        e = gql_error(data, "reportUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["reportUpdate"]["report"])

    @mcp.tool()
    async def delete_report(id: str) -> str:
        """Delete a saved report.

        Args:
            id: Report GID
        """
        data = await shopify_gql(
            """mutation ReportDelete($id: ID!) {
              reportDelete(id: $id) { deletedReportId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "reportDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["reportDelete"]["deletedReportId"]})

    # ── MARKETING ACTIVITIES & CAMPAIGNS ─────────────────────────────────────

    @mcp.tool()
    async def get_marketing_activities(
        first: int = 50,
    ) -> str:
        """List marketing activities (campaigns) with budget, channel and UTM info.

        Args:
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetMarketingActivities($first: Int!) {
              marketingActivities(first: $first) { edges { node {
                id title channel status
                budget { budgetType total { amount currencyCode } }
                start end
                utm { source medium campaign }
                activityListUrl
              } } }
            }""",
            {"first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["marketingActivities"]["edges"]])

    @mcp.tool()
    async def get_marketing_activity_by_id(id: str) -> str:
        """Get full details for a marketing activity including ad spend and UTM parameters.

        Args:
            id: Marketing activity GID
        """
        data = await shopify_gql(
            """query GetMarketingActivity($id: ID!) {
              marketingActivity(id: $id) {
                id title channel status
                budget { budgetType total { amount currencyCode } }
                start end
                utm { source medium campaign content term }
                urlTags activityListUrl
                adSpend { amount currencyCode }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["marketingActivity"])

    @mcp.tool()
    async def create_marketing_activity(
        title: str,
        channel: str,
        budget: Optional[str] = None,
        budget_currency: str = "USD",
        budget_type: str = "CAMPAIGN",
        started_at: Optional[str] = None,
        scheduled_to_end_at: Optional[str] = None,
        utm_source: Optional[str] = None,
        utm_medium: Optional[str] = None,
        utm_campaign: Optional[str] = None,
        url_tags: Optional[str] = None,
    ) -> str:
        """Create an external marketing activity for attribution tracking.

        Args:
            title: Campaign title
            channel: SEARCH | DISPLAY | SOCIAL | EMAIL | SMS | REFERRAL | CONTENT | AFFILIATE | NONE
            budget: Budget amount e.g. '500.00'
            budget_currency: ISO currency code (default USD)
            budget_type: DAILY | MONTHLY | CAMPAIGN (default CAMPAIGN)
            started_at: ISO 8601 start datetime
            scheduled_to_end_at: ISO 8601 scheduled end
            utm_source: UTM source e.g. 'google'
            utm_medium: UTM medium e.g. 'cpc'
            utm_campaign: UTM campaign name
            url_tags: URL parameter string for tracking
        """
        inp: dict = {"title": title, "channel": channel}
        if budget:
            inp["budget"] = {"budgetType": budget_type, "total": {"amount": budget, "currencyCode": budget_currency}}
        if started_at:
            inp["start"] = started_at
        if scheduled_to_end_at:
            inp["scheduledToEndAt"] = scheduled_to_end_at
        utm: dict = {}
        if utm_source:
            utm["source"] = utm_source
        if utm_medium:
            utm["medium"] = utm_medium
        if utm_campaign:
            utm["campaign"] = utm_campaign
        if utm:
            inp["utm"] = utm
        if url_tags:
            inp["urlTags"] = url_tags

        data = await shopify_gql(
            """mutation MarketingActivityCreateExternal($input: MarketingActivityCreateExternalInput!) {
              marketingActivityCreateExternal(input: $input) {
                marketingActivity { id title channel status }
                userErrors { field message }
              }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "marketingActivityCreateExternal")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["marketingActivityCreateExternal"]["marketingActivity"])

    @mcp.tool()
    async def update_marketing_activity(
        id: str,
        status: Optional[str] = None,
        budget: Optional[str] = None,
        scheduled_to_end_at: Optional[str] = None,
    ) -> str:
        """Update a marketing activity's status, budget or end date.

        Args:
            id: Marketing activity GID
            status: ACTIVE | PAUSED | DELETED | INACTIVE
            budget: New budget amount
            scheduled_to_end_at: New ISO 8601 end datetime
        """
        inp: dict = {"id": id}
        if status:
            inp["status"] = status
        if budget:
            inp["budget"] = {"total": {"amount": budget}}
        if scheduled_to_end_at:
            inp["scheduledToEndAt"] = scheduled_to_end_at
        data = await shopify_gql(
            """mutation MarketingActivityUpdate($input: MarketingActivityUpdateInput!) {
              marketingActivityUpdate(input: $input) {
                marketingActivity { id title status }
                userErrors { field message }
              }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "marketingActivityUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["marketingActivityUpdate"]["marketingActivity"])

    @mcp.tool()
    async def delete_marketing_activity(id: str) -> str:
        """Delete a marketing activity.

        Args:
            id: Marketing activity GID
        """
        data = await shopify_gql(
            """mutation MarketingActivityDeleteExternal($input: MarketingActivityDeleteExternalInput!) {
              marketingActivityDeleteExternal(input: $input) {
                deletedMarketingActivityId userErrors { field message }
              }
            }""",
            {"input": {"id": id}},
        )
        e = gql_error(data, "marketingActivityDeleteExternal")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["marketingActivityDeleteExternal"]["deletedMarketingActivityId"]})

    # ── ATTRIBUTION ───────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_channel_attribution(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get revenue attributed to each marketing channel type.

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        result = await _run_ql(
            f"FROM sales SHOW sum(net_sales) AS revenue, count(orders) AS orders "
            f"GROUP BY channel_type SINCE {since} UNTIL {until} ORDER BY revenue DESC"
        )
        return fmt({"period": {"since": since, "until": until}, "data": result})

    @mcp.tool()
    async def get_utm_attribution(
        since: Optional[str] = None,
        until: Optional[str] = None,
    ) -> str:
        """Get sales attribution broken down by UTM source and medium (fetched in parallel).

        Args:
            since: Start date YYYY-MM-DD (default: 30 days ago)
            until: End date YYYY-MM-DD (default: today)
        """
        s, u = _default_range(30)
        since = since or s
        until = until or u
        source_q = f"FROM sales SHOW sum(net_sales) AS revenue, count(orders) AS orders GROUP BY utm_source SINCE {since} UNTIL {until} ORDER BY revenue DESC"
        medium_q = f"FROM sales SHOW sum(net_sales) AS revenue, count(orders) AS orders GROUP BY utm_medium SINCE {since} UNTIL {until} ORDER BY revenue DESC"
        source_result, medium_result = await asyncio.gather(_run_ql(source_q), _run_ql(medium_q))
        return fmt({"period": {"since": since, "until": until}, "bySource": source_result, "byMedium": medium_result})
