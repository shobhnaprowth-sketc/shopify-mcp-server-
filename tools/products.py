"""
Products, Variants & Options tools.

Tools registered:
  get_products               list/search products
  get_product_by_id          single product with full detail
  create_product             create with images, variants, SEO, metafields
  update_product             update fields + attach new images
  delete_product             remove a product
  manage_product_variants    create/update variants (price, SKU, inventory, options)
  delete_product_variants    remove specific variants
  manage_product_options     create/update/delete product options (Size, Color…)
"""
import json
from typing import Optional

from client import shopify_gql, gql_error, parallel_batch, fmt


def register_tools(mcp):

    @mcp.tool()
    async def get_products(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List products with optional Shopify search query.

        Args:
            first: Number to return (1-250, default 50)
            query: Shopify search syntax e.g. 'title:shoe status:active vendor:Nike'
        """
        data = await shopify_gql(
            """query GetProducts($first: Int!, $query: String) {
              products(first: $first, query: $query) { edges { node {
                id title descriptionHtml vendor productType status tags handle
                priceRangeV2 {
                  minVariantPrice { amount currencyCode }
                  maxVariantPrice { amount currencyCode }
                }
                images(first: 3) { edges { node { url altText } } }
                variants(first: 5) { edges { node {
                  id title price compareAtPrice sku inventoryQuantity
                } } }
              } } }
            }""",
            {"first": first, "query": query},
        )
        e = gql_error(data, "products")
        if e:
            raise ValueError(e)
        return fmt([n["node"] for n in data["data"]["products"]["edges"]])

    @mcp.tool()
    async def get_product_by_id(id: str) -> str:
        """Get a single product with full details including all variants, options and metafields.

        Args:
            id: Product GID (gid://shopify/Product/...)
        """
        data = await shopify_gql(
            """query GetProduct($id: ID!) {
              product(id: $id) {
                id title descriptionHtml vendor productType status tags handle
                seo { title description }
                images(first: 20) { edges { node { id url altText width height } } }
                options { id name values position }
                variants(first: 50) { edges { node {
                  id title price compareAtPrice sku barcode inventoryQuantity
                  weight weightUnit requiresShipping taxable
                  selectedOptions { name value }
                  inventoryItem { id tracked }
                } } }
                metafields(first: 20) { edges { node {
                  id namespace key value type
                } } }
              }
            }""",
            {"id": id},
        )
        e = gql_error(data, "product")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["product"])

    @mcp.tool()
    async def create_product(
        title: str,
        description_html: Optional[str] = None,
        vendor: Optional[str] = None,
        product_type: Optional[str] = None,
        tags: Optional[list] = None,
        status: Optional[str] = None,
        seo_title: Optional[str] = None,
        seo_description: Optional[str] = None,
        images: Optional[list] = None,
        variants: Optional[list] = None,
        options: Optional[list] = None,
        metafields: Optional[list] = None,
        collection_ids: Optional[list] = None,
    ) -> str:
        """Create a new product.

        Args:
            title: Product title (required)
            description_html: HTML product description
            vendor: Brand/manufacturer name
            product_type: Product category
            tags: List of tag strings
            status: ACTIVE | DRAFT | ARCHIVED (default DRAFT)
            seo_title: SEO page title
            seo_description: SEO meta description
            images: List of {"src": "url", "altText": "..."} objects
            variants: List of variant objects {"price": "19.99", "sku": "ABC", "inventoryQuantity": 10}
            options: List of {"name": "Color", "values": ["Red","Blue"]} objects
            metafields: List of {"namespace": "ns", "key": "k", "value": "v", "type": "single_line_text_field"}
            collection_ids: List of collection GIDs to add this product to
        """
        product_input: dict = {"title": title}
        if description_html is not None:
            product_input["descriptionHtml"] = description_html
        if vendor:
            product_input["vendor"] = vendor
        if product_type:
            product_input["productType"] = product_type
        if tags:
            product_input["tags"] = tags
        if status:
            product_input["status"] = status
        if seo_title or seo_description:
            product_input["seo"] = {}
            if seo_title:
                product_input["seo"]["title"] = seo_title
            if seo_description:
                product_input["seo"]["description"] = seo_description
        if images:
            product_input["images"] = [{"src": img.get("src", img.get("url", "")), "altText": img.get("altText", "")} for img in images]
        if metafields:
            product_input["metafields"] = metafields

        data = await shopify_gql(
            """mutation ProductCreate($input: ProductInput!) {
              productCreate(input: $input) {
                product { id title status }
                userErrors { field message }
              }
            }""",
            {"input": product_input},
        )
        e = gql_error(data, "productCreate")
        if e:
            raise ValueError(e)
        product = data["data"]["productCreate"]["product"]

        # Add to collections in parallel if requested
        if collection_ids:
            async def add_to_collection(col_id: str) -> dict:
                r = await shopify_gql(
                    """mutation CollectionAddProducts($id: ID!, $productIds: [ID!]!) {
                      collectionAddProducts(id: $id, productIds: $productIds) {
                        userErrors { field message }
                      }
                    }""",
                    {"id": col_id, "productIds": [product["id"]]},
                )
                return {"collectionId": col_id, "ok": not r.get("data", {}).get("collectionAddProducts", {}).get("userErrors")}
            product["collectionsAdded"] = await parallel_batch(collection_ids, add_to_collection)

        return fmt(product)

    @mcp.tool()
    async def update_product(
        id: str,
        title: Optional[str] = None,
        description_html: Optional[str] = None,
        vendor: Optional[str] = None,
        product_type: Optional[str] = None,
        tags: Optional[list] = None,
        status: Optional[str] = None,
        seo_title: Optional[str] = None,
        seo_description: Optional[str] = None,
        add_images: Optional[list] = None,
    ) -> str:
        """Update an existing product. Only fields provided will be changed.

        Args:
            id: Product GID
            title: New title
            description_html: New HTML description
            vendor: New vendor
            product_type: New product type
            tags: New tags list (replaces existing)
            status: ACTIVE | DRAFT | ARCHIVED
            seo_title: SEO page title
            seo_description: SEO meta description
            add_images: List of {"src": "url", "altText": "..."} to attach
        """
        product_input: dict = {"id": id}
        if title is not None:
            product_input["title"] = title
        if description_html is not None:
            product_input["descriptionHtml"] = description_html
        if vendor is not None:
            product_input["vendor"] = vendor
        if product_type is not None:
            product_input["productType"] = product_type
        if tags is not None:
            product_input["tags"] = tags
        if status is not None:
            product_input["status"] = status
        if seo_title or seo_description:
            product_input["seo"] = {}
            if seo_title:
                product_input["seo"]["title"] = seo_title
            if seo_description:
                product_input["seo"]["description"] = seo_description

        data = await shopify_gql(
            """mutation ProductUpdate($input: ProductInput!) {
              productUpdate(input: $input) {
                product { id title status }
                userErrors { field message }
              }
            }""",
            {"input": product_input},
        )
        e = gql_error(data, "productUpdate")
        if e:
            raise ValueError(e)
        product = data["data"]["productUpdate"]["product"]

        if add_images:
            img_data = await shopify_gql(
                """mutation ProductCreateMedia($productId: ID!, $media: [CreateMediaInput!]!) {
                  productCreateMedia(productId: $productId, media: $media) {
                    media { ... on MediaImage { image { url } } }
                    mediaUserErrors { field message }
                  }
                }""",
                {
                    "productId": id,
                    "media": [{"originalSource": img.get("src", img.get("url", "")), "alt": img.get("altText", ""), "mediaContentType": "IMAGE"} for img in add_images],
                },
            )
            product["mediaAdded"] = img_data.get("data", {}).get("productCreateMedia", {}).get("media", [])

        return fmt(product)

    @mcp.tool()
    async def delete_product(id: str) -> str:
        """Delete a product permanently.

        Args:
            id: Product GID (gid://shopify/Product/...)
        """
        data = await shopify_gql(
            """mutation ProductDelete($input: ProductDeleteInput!) {
              productDelete(input: $input) {
                deletedProductId
                userErrors { field message }
              }
            }""",
            {"input": {"id": id}},
        )
        e = gql_error(data, "productDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["productDelete"]["deletedProductId"]})

    @mcp.tool()
    async def manage_product_variants(
        product_id: str,
        variants: list,
    ) -> str:
        """Create or update product variants. For new variants omit the id field.

        Args:
            product_id: Product GID
            variants: List of variant objects. Each object supports:
                id (str, omit to create new)
                price (str, required e.g. "19.99")
                compareAtPrice (str)
                sku (str)
                barcode (str)
                inventoryQuantity (int)
                weight (float)
                weightUnit (KILOGRAMS | GRAMS | POUNDS | OUNCES)
                requiresShipping (bool)
                taxable (bool)
                options (list of str, e.g. ["Red", "M"])
        """
        results = []
        for v in variants:
            v_id = v.get("id")
            if v_id:
                # Update existing variant
                input_obj = {"id": v_id}
                for field in ["price", "compareAtPrice", "sku", "barcode", "weight", "weightUnit", "requiresShipping", "taxable"]:
                    if field in v:
                        input_obj[field] = v[field]
                r = await shopify_gql(
                    """mutation ProductVariantUpdate($input: ProductVariantInput!) {
                      productVariantUpdate(input: $input) {
                        productVariant { id title price sku }
                        userErrors { field message }
                      }
                    }""",
                    {"input": input_obj},
                )
                ue = (r.get("data") or {}).get("productVariantUpdate", {}).get("userErrors", [])
                results.append(r["data"]["productVariantUpdate"]["productVariant"] if not ue else {"error": ue[0]["message"]})
            else:
                # Create new variant via productVariantsBulkCreate
                input_obj = {}
                for field in ["price", "compareAtPrice", "sku", "barcode", "weight", "weightUnit", "requiresShipping", "taxable"]:
                    if field in v:
                        input_obj[field] = v[field]
                if "options" in v:
                    input_obj["options"] = v["options"]
                r = await shopify_gql(
                    """mutation ProductVariantsBulkCreate($productId: ID!, $variants: [ProductVariantsBulkInput!]!) {
                      productVariantsBulkCreate(productId: $productId, variants: $variants) {
                        productVariants { id title price sku }
                        userErrors { field message }
                      }
                    }""",
                    {"productId": product_id, "variants": [input_obj]},
                )
                ue = (r.get("data") or {}).get("productVariantsBulkCreate", {}).get("userErrors", [])
                created = (r.get("data") or {}).get("productVariantsBulkCreate", {}).get("productVariants", [])
                results.append(created[0] if created and not ue else {"error": ue[0]["message"] if ue else "unknown"})

        return fmt({"variants": results})

    @mcp.tool()
    async def delete_product_variants(
        product_id: str,
        variant_ids: list,
    ) -> str:
        """Delete specific variants from a product in bulk.

        Args:
            product_id: Product GID
            variant_ids: List of variant GIDs to delete
        """
        data = await shopify_gql(
            """mutation ProductVariantsBulkDelete($productId: ID!, $variantsIds: [ID!]!) {
              productVariantsBulkDelete(productId: $productId, variantsIds: $variantsIds) {
                product { id }
                userErrors { field message }
              }
            }""",
            {"productId": product_id, "variantsIds": variant_ids},
        )
        e = gql_error(data, "productVariantsBulkDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": variant_ids, "productId": product_id})

    @mcp.tool()
    async def manage_product_options(
        product_id: str,
        options: list,
    ) -> str:
        """Create, update or delete product options (e.g. Size, Color).

        Args:
            product_id: Product GID
            options: List of option objects. Each:
                action (str): "create" | "update" | "delete" (default "create")
                id (str): Option GID (required for update/delete)
                name (str): Option name e.g. "Color"
                values (list of str): Option values e.g. ["Red", "Blue", "Green"]
        """
        results = []
        for opt in options:
            action = opt.get("action", "create")
            if action == "delete":
                r = await shopify_gql(
                    """mutation ProductOptionDelete($productId: ID!, $optionId: ID!) {
                      productOptionDelete(productId: $productId, optionId: $optionId) {
                        deletedOptionId
                        userErrors { field message }
                      }
                    }""",
                    {"productId": product_id, "optionId": opt["id"]},
                )
                results.append({"deleted": opt["id"], "ok": not r.get("data", {}).get("productOptionDelete", {}).get("userErrors")})
            elif action == "update":
                r = await shopify_gql(
                    """mutation ProductOptionUpdate($productId: ID!, $option: OptionUpdateInput!) {
                      productOptionUpdate(productId: $productId, option: $option) {
                        product { id }
                        userErrors { field message }
                      }
                    }""",
                    {"productId": product_id, "option": {"id": opt["id"], "name": opt.get("name"), "values": [{"name": v} for v in opt.get("values", [])]}},
                )
                results.append({"updated": opt["id"], "ok": not r.get("data", {}).get("productOptionUpdate", {}).get("userErrors")})
            else:
                r = await shopify_gql(
                    """mutation ProductOptionsCreate($productId: ID!, $options: [OptionCreateInput!]!) {
                      productOptionsCreate(productId: $productId, options: $options) {
                        product { id options { id name values } }
                        userErrors { field message }
                      }
                    }""",
                    {"productId": product_id, "options": [{"name": opt["name"], "values": [{"name": v} for v in opt.get("values", [])]}]},
                )
                ue = (r.get("data") or {}).get("productOptionsCreate", {}).get("userErrors", [])
                results.append({"created": opt.get("name"), "ok": not ue, "error": ue[0]["message"] if ue else None})

        return fmt({"results": results})
