"""
Collections tools.

Tools registered:
  get_collections              list collections (smart + manual)
  create_collection            create a collection with optional products
  update_collection            update title, description or image
  delete_collection            delete a collection
  add_products_to_collection   add products to a manual collection
  remove_products_from_collection  remove products from a manual collection
"""
from typing import Optional

from client import shopify_gql, gql_error, fmt


def register_tools(mcp):

    @mcp.tool()
    async def get_collections(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List collections (both smart/automated and manual).

        Args:
            first: Number to return (default 50)
            query: Filter query e.g. 'title:Summer'
        """
        data = await shopify_gql(
            """query GetCollections($first: Int!, $query: String) {
              collections(first: $first, query: $query) { edges { node {
                id title handle description
                productsCount { count }
                image { url altText }
                sortOrder updatedAt
                ... on Collection {
                  ruleSet {
                    appliedDisjunctively
                    rules { column relation condition }
                  }
                }
              } } }
            }""",
            {"first": first, "query": query},
        )
        e = gql_error(data, "collections")
        if e:
            raise ValueError(e)
        return fmt([n["node"] for n in data["data"]["collections"]["edges"]])

    @mcp.tool()
    async def create_collection(
        title: str,
        description_html: Optional[str] = None,
        handle: Optional[str] = None,
        product_ids: Optional[list] = None,
        image_src: Optional[str] = None,
        image_alt: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> str:
        """Create a new manual collection.

        Args:
            title: Collection title
            description_html: HTML description
            handle: URL handle (auto-generated if omitted)
            product_ids: List of product GIDs to add
            image_src: Collection image URL
            image_alt: Image alt text
            sort_order: MANUAL | BEST_SELLING | ALPHA_ASC | ALPHA_DESC | PRICE_DESC | PRICE_ASC | CREATED | CREATED_DESC
        """
        col_input: dict = {"title": title}
        if description_html:
            col_input["descriptionHtml"] = description_html
        if handle:
            col_input["handle"] = handle
        if sort_order:
            col_input["sortOrder"] = sort_order
        if image_src:
            col_input["image"] = {"src": image_src, "altText": image_alt or ""}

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
            raise ValueError(e)
        collection = data["data"]["collectionCreate"]["collection"]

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
            e2 = gql_error(add_data, "collectionAddProducts")
            if e2:
                collection["productsWarning"] = e2
            else:
                collection["productsAdded"] = len(product_ids)

        return fmt(collection)

    @mcp.tool()
    async def update_collection(
        id: str,
        title: Optional[str] = None,
        description_html: Optional[str] = None,
        handle: Optional[str] = None,
        image_src: Optional[str] = None,
        image_alt: Optional[str] = None,
        sort_order: Optional[str] = None,
    ) -> str:
        """Update a collection's details.

        Args:
            id: Collection GID
            title: New title
            description_html: New HTML description
            handle: New URL handle
            image_src: New image URL
            image_alt: New image alt text
            sort_order: New sort order
        """
        col_input: dict = {"id": id}
        if title is not None:
            col_input["title"] = title
        if description_html is not None:
            col_input["descriptionHtml"] = description_html
        if handle is not None:
            col_input["handle"] = handle
        if sort_order is not None:
            col_input["sortOrder"] = sort_order
        if image_src:
            col_input["image"] = {"src": image_src, "altText": image_alt or ""}

        data = await shopify_gql(
            """mutation CollectionUpdate($input: CollectionInput!) {
              collectionUpdate(input: $input) {
                collection { id title handle }
                userErrors { field message }
              }
            }""",
            {"input": col_input},
        )
        e = gql_error(data, "collectionUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["collectionUpdate"]["collection"])

    @mcp.tool()
    async def delete_collection(id: str) -> str:
        """Delete a collection (products are not deleted).

        Args:
            id: Collection GID
        """
        data = await shopify_gql(
            """mutation CollectionDelete($input: CollectionDeleteInput!) {
              collectionDelete(input: $input) {
                deletedCollectionId userErrors { field message }
              }
            }""",
            {"input": {"id": id}},
        )
        e = gql_error(data, "collectionDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["collectionDelete"]["deletedCollectionId"]})

    @mcp.tool()
    async def add_products_to_collection(
        collection_id: str,
        product_ids: list,
    ) -> str:
        """Add products to a manual collection.

        Args:
            collection_id: Collection GID
            product_ids: List of product GIDs to add
        """
        data = await shopify_gql(
            """mutation CollectionAddProducts($id: ID!, $productIds: [ID!]!) {
              collectionAddProducts(id: $id, productIds: $productIds) {
                collection { id title productsCount { count } }
                userErrors { field message }
              }
            }""",
            {"id": collection_id, "productIds": product_ids},
        )
        e = gql_error(data, "collectionAddProducts")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["collectionAddProducts"]["collection"])

    @mcp.tool()
    async def remove_products_from_collection(
        collection_id: str,
        product_ids: list,
    ) -> str:
        """Remove products from a manual collection.

        Args:
            collection_id: Collection GID
            product_ids: List of product GIDs to remove
        """
        data = await shopify_gql(
            """mutation CollectionRemoveProducts($id: ID!, $productIds: [ID!]!) {
              collectionRemoveProducts(id: $id, productIds: $productIds) {
                job { id done }
                userErrors { field message }
              }
            }""",
            {"id": collection_id, "productIds": product_ids},
        )
        e = gql_error(data, "collectionRemoveProducts")
        if e:
            raise ValueError(e)
        return fmt({"removed": len(product_ids), "collectionId": collection_id})
