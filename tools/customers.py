"""
Customers tools.

Tools registered:
  get_customers           list/search customers
  get_customer_orders     orders for a specific customer
  update_customer         update customer fields and metafields
"""
from typing import Optional

from client import shopify_gql, gql_error, fmt


def register_tools(mcp):

    @mcp.tool()
    async def get_customers(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List or search customers.

        Args:
            first: Number to return (default 50)
            query: Shopify search query e.g. 'email:john@example.com' or 'John Smith'
        """
        data = await shopify_gql(
            """query GetCustomers($first: Int!, $query: String) {
              customers(first: $first, query: $query) { edges { node {
                id firstName lastName email phone
                createdAt updatedAt
                ordersCount amountSpent { amount currencyCode }
                tags note taxExempt
                defaultAddress { address1 city country }
              } } }
            }""",
            {"first": first, "query": query},
        )
        e = gql_error(data, "customers")
        if e:
            raise ValueError(e)
        return fmt([n["node"] for n in data["data"]["customers"]["edges"]])

    @mcp.tool()
    async def get_customer_orders(
        customer_id: str,
        first: int = 20,
    ) -> str:
        """Get all orders for a specific customer.

        Args:
            customer_id: Customer GID (gid://shopify/Customer/...)
            first: Number of orders to return (default 20)
        """
        data = await shopify_gql(
            """query GetCustomerOrders($id: ID!, $first: Int!) {
              customer(id: $id) {
                id firstName lastName email
                orders(first: $first) { edges { node {
                  id name
                  displayFinancialStatus displayFulfillmentStatus
                  createdAt
                  totalPriceSet { shopMoney { amount currencyCode } }
                } } }
              }
            }""",
            {"id": customer_id, "first": first},
        )
        e = gql_error(data, "customer")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["customer"])

    @mcp.tool()
    async def update_customer(
        id: str,
        first_name: Optional[str] = None,
        last_name: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        note: Optional[str] = None,
        tags: Optional[list] = None,
        tax_exempt: Optional[bool] = None,
        metafields: Optional[list] = None,
    ) -> str:
        """Update customer profile fields. Only provided fields are changed.

        Args:
            id: Customer GID
            first_name: First name
            last_name: Last name
            email: Email address
            phone: Phone number (E.164 format e.g. +14155550123)
            note: Internal note
            tags: Replacement tag list
            tax_exempt: Whether the customer is tax exempt
            metafields: List of {"namespace": "ns", "key": "k", "value": "v", "type": "t"}
        """
        customer_input: dict = {"id": id}
        if first_name is not None:
            customer_input["firstName"] = first_name
        if last_name is not None:
            customer_input["lastName"] = last_name
        if email is not None:
            customer_input["email"] = email
        if phone is not None:
            customer_input["phone"] = phone
        if note is not None:
            customer_input["note"] = note
        if tags is not None:
            customer_input["tags"] = tags
        if tax_exempt is not None:
            customer_input["taxExempt"] = tax_exempt
        if metafields:
            customer_input["metafields"] = metafields

        data = await shopify_gql(
            """mutation CustomerUpdate($input: CustomerInput!) {
              customerUpdate(input: $input) {
                customer { id firstName lastName email phone tags note taxExempt }
                userErrors { field message }
              }
            }""",
            {"input": customer_input},
        )
        e = gql_error(data, "customerUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["customerUpdate"]["customer"])
