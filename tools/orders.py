"""
Orders tools.

Tools registered:
  get_orders          list orders with status filter
  get_order_by_id     single order with line items, shipping, metafields
  update_order        update tags, note, email, shipping address, metafields
"""
from typing import Optional

from client import shopify_gql, gql_error, fmt


def register_tools(mcp):

    @mcp.tool()
    async def get_orders(
        first: int = 50,
        status: Optional[str] = None,
        query: Optional[str] = None,
    ) -> str:
        """List orders with optional status filter.

        Args:
            first: Number to return (default 50)
            status: any | open | closed | cancelled (default: any)
            query: Shopify query syntax e.g. 'financial_status:paid created_at:>2024-01-01'
        """
        q = query or (f"status:{status}" if status and status != "any" else None)
        data = await shopify_gql(
            """query GetOrders($first: Int!, $query: String) {
              orders(first: $first, query: $query) { edges { node {
                id name email displayFinancialStatus displayFulfillmentStatus
                createdAt processedAt closedAt cancelledAt
                totalPriceSet { shopMoney { amount currencyCode } }
                subtotalPriceSet { shopMoney { amount currencyCode } }
                totalTaxSet { shopMoney { amount currencyCode } }
                lineItems(first: 10) { edges { node {
                  id title quantity variantTitle sku
                  originalUnitPriceSet { shopMoney { amount currencyCode } }
                } } }
                customer { id firstName lastName email }
                shippingAddress { firstName lastName address1 city province country zip }
              } } }
            }""",
            {"first": first, "query": q},
        )
        e = gql_error(data, "orders")
        if e:
            raise ValueError(e)
        return fmt([n["node"] for n in data["data"]["orders"]["edges"]])

    @mcp.tool()
    async def get_order_by_id(id: str) -> str:
        """Get full order details including all line items, fulfillments and metafields.

        Args:
            id: Order GID (gid://shopify/Order/...)
        """
        data = await shopify_gql(
            """query GetOrder($id: ID!) {
              order(id: $id) {
                id name email note tags
                displayFinancialStatus displayFulfillmentStatus
                createdAt processedAt closedAt cancelledAt cancelReason
                totalPriceSet { shopMoney { amount currencyCode } }
                subtotalPriceSet { shopMoney { amount currencyCode } }
                totalTaxSet { shopMoney { amount currencyCode } }
                totalShippingPriceSet { shopMoney { amount currencyCode } }
                totalDiscountsSet { shopMoney { amount currencyCode } }
                lineItems(first: 50) { edges { node {
                  id title quantity variantTitle sku fulfillmentStatus
                  originalUnitPriceSet { shopMoney { amount currencyCode } }
                  discountedUnitPriceSet { shopMoney { amount currencyCode } }
                  variant { id title sku }
                } } }
                fulfillments(first: 10) {
                  id status createdAt
                  trackingInfo { company number url }
                }
                shippingAddress { firstName lastName address1 address2 city province country zip phone }
                billingAddress { firstName lastName address1 address2 city province country zip }
                customer { id firstName lastName email phone }
                customAttributes { key value }
                metafields(first: 20) { edges { node { namespace key value type } } }
              }
            }""",
            {"id": id},
        )
        e = gql_error(data, "order")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["order"])

    @mcp.tool()
    async def update_order(
        id: str,
        tags: Optional[list] = None,
        note: Optional[str] = None,
        email: Optional[str] = None,
        custom_attributes: Optional[list] = None,
        metafields: Optional[list] = None,
        shipping_address: Optional[dict] = None,
    ) -> str:
        """Update order tags, note, email, shipping address or metafields.

        Args:
            id: Order GID
            tags: Replacement tag list
            note: Order note
            email: Customer email
            custom_attributes: List of {"key": "k", "value": "v"} objects
            metafields: List of {"namespace": "ns", "key": "k", "value": "v", "type": "t"} objects
            shipping_address: Dict with firstName, lastName, address1, city, province, country, zip, phone
        """
        order_input: dict = {"id": id}
        if tags is not None:
            order_input["tags"] = tags
        if note is not None:
            order_input["note"] = note
        if email is not None:
            order_input["email"] = email
        if custom_attributes:
            order_input["customAttributes"] = custom_attributes
        if metafields:
            order_input["metafields"] = metafields
        if shipping_address:
            order_input["shippingAddress"] = shipping_address

        data = await shopify_gql(
            """mutation OrderUpdate($input: OrderInput!) {
              orderUpdate(input: $input) {
                order { id name tags note email }
                userErrors { field message }
              }
            }""",
            {"input": order_input},
        )
        e = gql_error(data, "orderUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["orderUpdate"]["order"])
