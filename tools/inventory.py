"""
Inventory & Locations tools.

Tools registered:
  ── Locations ───────────────────────────────────────────────────────────────
  get_locations
  get_location_by_id
  create_location
  update_location
  activate_location
  deactivate_location
  ── Inventory Items ─────────────────────────────────────────────────────────
  get_inventory_items
  get_inventory_item_by_id
  update_inventory_item
  ── Inventory Levels ────────────────────────────────────────────────────────
  get_inventory_levels
  set_inventory_quantity     (absolute set)
  adjust_inventory_quantity  (delta adjust)
  bulk_adjust_inventory      (parallel, notifies if large)
  activate_inventory_at_location
  deactivate_inventory_at_location
  move_inventory
"""
import time
from typing import Optional

from client import shopify_gql, gql_error, parallel_batch, fmt


def register_tools(mcp):

    # ── LOCATIONS ─────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_locations(
        first: int = 50,
        include_inactive: bool = False,
    ) -> str:
        """List all fulfillment locations.

        Args:
            first: Number to return (default 50)
            include_inactive: Include deactivated locations (default False)
        """
        data = await shopify_gql(
            """query GetLocations($first: Int!, $includeInactive: Boolean) {
              locations(first: $first, includeInactive: $includeInactive) { edges { node {
                id name isActive isFulfillmentService fulfillsOnlineOrders
                address { address1 address2 city province country zip phone formatted }
              } } }
            }""",
            {"first": first, "includeInactive": include_inactive},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["locations"]["edges"]])

    @mcp.tool()
    async def get_location_by_id(id: str) -> str:
        """Get a location with its inventory summary (first 50 items).

        Args:
            id: Location GID
        """
        data = await shopify_gql(
            """query GetLocation($id: ID!) {
              location(id: $id) {
                id name isActive fulfillsOnlineOrders
                address { address1 address2 city province country zip phone formatted }
                inventoryLevels(first: 50) { edges { node {
                  id
                  quantities(names: ["available","on_hand","committed","incoming"]) { name quantity }
                  item { id sku variant { id title product { id title } } }
                } } }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["location"])

    @mcp.tool()
    async def create_location(
        name: str,
        address1: str,
        city: str,
        country_code: str,
        address2: Optional[str] = None,
        province_code: Optional[str] = None,
        zip_code: Optional[str] = None,
        phone: Optional[str] = None,
        fulfills_online_orders: bool = True,
    ) -> str:
        """Add a new fulfillment location.

        Args:
            name: Location name
            address1: Street address line 1
            city: City
            country_code: ISO 3166-1 alpha-2 country code e.g. US
            address2: Address line 2
            province_code: State/province code
            zip_code: Postal/zip code
            phone: Phone number
            fulfills_online_orders: Whether this location fulfills online orders (default True)
        """
        address: dict = {"address1": address1, "city": city, "countryCode": country_code}
        if address2:
            address["address2"] = address2
        if province_code:
            address["provinceCode"] = province_code
        if zip_code:
            address["zip"] = zip_code
        if phone:
            address["phone"] = phone
        inp: dict = {"name": name, "address": address, "fulfillsOnlineOrders": fulfills_online_orders}
        data = await shopify_gql(
            """mutation LocationAdd($input: LocationAddInput!) {
              locationAdd(input: $input) { location { id name isActive } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "locationAdd")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["locationAdd"]["location"])

    @mcp.tool()
    async def update_location(
        id: str,
        name: Optional[str] = None,
        address1: Optional[str] = None,
        address2: Optional[str] = None,
        city: Optional[str] = None,
        country_code: Optional[str] = None,
        province_code: Optional[str] = None,
        zip_code: Optional[str] = None,
        phone: Optional[str] = None,
        fulfills_online_orders: Optional[bool] = None,
    ) -> str:
        """Update a location's details.

        Args:
            id: Location GID
            name: New name
            address1: New address line 1
            address2: New address line 2
            city: New city
            country_code: New country code
            province_code: New province code
            zip_code: New postal code
            phone: New phone
            fulfills_online_orders: Update fulfillment flag
        """
        inp: dict = {"id": id}
        if name is not None:
            inp["name"] = name
        if fulfills_online_orders is not None:
            inp["fulfillsOnlineOrders"] = fulfills_online_orders
        address: dict = {}
        for key, val in [("address1", address1), ("address2", address2), ("city", city), ("countryCode", country_code), ("provinceCode", province_code), ("zip", zip_code), ("phone", phone)]:
            if val is not None:
                address[key] = val
        if address:
            inp["address"] = address
        data = await shopify_gql(
            """mutation LocationEdit($input: LocationEditInput!) {
              locationEdit(input: $input) { location { id name isActive } userErrors { field message } }
            }""",
            {"input": inp},
        )
        e = gql_error(data, "locationEdit")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["locationEdit"]["location"])

    @mcp.tool()
    async def activate_location(location_id: str) -> str:
        """Activate a deactivated location.

        Args:
            location_id: Location GID
        """
        data = await shopify_gql(
            """mutation LocationActivate($locationId: ID!) {
              locationActivate(locationId: $locationId) {
                location { id name isActive }
                locationActivateUserErrors { field message }
              }
            }""",
            {"locationId": location_id},
        )
        ue = (data.get("data") or {}).get("locationActivate", {}).get("locationActivateUserErrors", [])
        if data.get("errors") or ue:
            raise ValueError((data.get("errors") or [{}])[0].get("message") or ue[0]["message"])
        return fmt(data["data"]["locationActivate"]["location"])

    @mcp.tool()
    async def deactivate_location(
        location_id: str,
        destination_location_id: Optional[str] = None,
    ) -> str:
        """Deactivate a location. If it has inventory, specify a destination to move stock.

        Args:
            location_id: Location GID to deactivate
            destination_location_id: GID of location to move inventory to (required if location has stock)
        """
        data = await shopify_gql(
            """mutation LocationDeactivate($locationId: ID!, $destinationLocationId: ID) {
              locationDeactivate(locationId: $locationId, destinationLocationId: $destinationLocationId) {
                location { id name isActive }
                locationDeactivateUserErrors { field message }
              }
            }""",
            {"locationId": location_id, "destinationLocationId": destination_location_id},
        )
        ue = (data.get("data") or {}).get("locationDeactivate", {}).get("locationDeactivateUserErrors", [])
        if data.get("errors") or ue:
            raise ValueError((data.get("errors") or [{}])[0].get("message") or ue[0]["message"])
        return fmt(data["data"]["locationDeactivate"]["location"])

    # ── INVENTORY ITEMS ───────────────────────────────────────────────────────

    @mcp.tool()
    async def get_inventory_items(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List inventory items with SKUs and stock levels.

        Args:
            first: Number to return (default 50)
            query: Filter e.g. 'sku:ABC-123'
        """
        data = await shopify_gql(
            """query GetInventoryItems($first: Int!, $query: String) {
              inventoryItems(first: $first, query: $query) { edges { node {
                id sku tracked requiresShipping
                unitCost { amount currencyCode }
                variant { id title product { id title } }
                inventoryLevels(first: 5) { edges { node {
                  location { id name }
                  quantities(names: ["available"]) { name quantity }
                } } }
              } } }
            }""",
            {"first": first, "query": query},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["inventoryItems"]["edges"]])

    @mcp.tool()
    async def get_inventory_item_by_id(id: str) -> str:
        """Get a single inventory item with levels across all locations.

        Args:
            id: Inventory item GID
        """
        data = await shopify_gql(
            """query GetInventoryItem($id: ID!) {
              inventoryItem(id: $id) {
                id sku tracked requiresShipping
                unitCost { amount currencyCode }
                countryCodeOfOrigin harmonizedSystemCode
                variant { id title sku product { id title } }
                inventoryLevels(first: 30) { edges { node {
                  id location { id name isActive }
                  quantities(names: ["available","on_hand","committed","incoming","reserved"]) { name quantity }
                } } }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["inventoryItem"])

    @mcp.tool()
    async def update_inventory_item(
        id: str,
        tracked: Optional[bool] = None,
        cost: Optional[str] = None,
        country_code_of_origin: Optional[str] = None,
        harmonized_system_code: Optional[str] = None,
        requires_shipping: Optional[bool] = None,
    ) -> str:
        """Update an inventory item's tracking, cost or compliance fields.

        Args:
            id: Inventory item GID
            tracked: Enable/disable inventory tracking
            cost: Unit cost amount e.g. "9.99"
            country_code_of_origin: ISO country code
            harmonized_system_code: HS tariff code
            requires_shipping: Whether item requires shipping
        """
        inp: dict = {}
        if tracked is not None:
            inp["tracked"] = tracked
        if cost is not None:
            inp["cost"] = cost
        if country_code_of_origin is not None:
            inp["countryCodeOfOrigin"] = country_code_of_origin
        if harmonized_system_code is not None:
            inp["harmonizedSystemCode"] = harmonized_system_code
        if requires_shipping is not None:
            inp["requiresShipping"] = requires_shipping
        data = await shopify_gql(
            """mutation InventoryItemUpdate($id: ID!, $input: InventoryItemUpdateInput!) {
              inventoryItemUpdate(id: $id, input: $input) {
                inventoryItem { id sku tracked } userErrors { field message }
              }
            }""",
            {"id": id, "input": inp},
        )
        e = gql_error(data, "inventoryItemUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["inventoryItemUpdate"]["inventoryItem"])

    # ── INVENTORY LEVELS ──────────────────────────────────────────────────────

    @mcp.tool()
    async def get_inventory_levels(
        inventory_item_id: Optional[str] = None,
        location_id: Optional[str] = None,
    ) -> str:
        """Get inventory quantities. Provide either inventory_item_id (all locations) or location_id (all items there).

        Args:
            inventory_item_id: Inventory item GID — returns levels at all locations
            location_id: Location GID — returns all items at this location
        """
        if inventory_item_id:
            data = await shopify_gql(
                """query GetLevelsByItem($id: ID!) {
                  inventoryItem(id: $id) { id sku
                    inventoryLevels(first: 30) { edges { node {
                      location { id name }
                      quantities(names: ["available","on_hand","committed","incoming"]) { name quantity }
                    } } }
                  }
                }""",
                {"id": inventory_item_id},
            )
            if data.get("errors"):
                raise ValueError(f"GraphQL Error: {data['errors']}")
            return fmt(data["data"]["inventoryItem"])
        if location_id:
            data = await shopify_gql(
                """query GetLevelsByLocation($id: ID!) {
                  location(id: $id) { id name
                    inventoryLevels(first: 50) { edges { node {
                      item { id sku variant { id title product { id title } } }
                      quantities(names: ["available","on_hand","committed","incoming"]) { name quantity }
                    } } }
                  }
                }""",
                {"id": location_id},
            )
            if data.get("errors"):
                raise ValueError(f"GraphQL Error: {data['errors']}")
            return fmt(data["data"]["location"])
        raise ValueError("Provide either inventory_item_id or location_id")

    @mcp.tool()
    async def set_inventory_quantity(
        inventory_item_id: str,
        location_id: str,
        quantity: int,
        reason: str = "correction",
    ) -> str:
        """Set absolute inventory quantity at a location (replaces existing quantity).

        Args:
            inventory_item_id: Inventory item GID
            location_id: Location GID
            quantity: Absolute quantity to set
            reason: Reason string e.g. 'correction', 'received', 'cycle_count_available'
        """
        data = await shopify_gql(
            """mutation InventorySetQuantities($input: InventorySetQuantitiesInput!) {
              inventorySetQuantities(input: $input) {
                inventoryAdjustmentGroup { id reason changes { name delta } }
                userErrors { field message }
              }
            }""",
            {"input": {"name": "available", "reason": reason, "quantities": [{"inventoryItemId": inventory_item_id, "locationId": location_id, "quantity": quantity}]}},
        )
        e = gql_error(data, "inventorySetQuantities")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["inventorySetQuantities"]["inventoryAdjustmentGroup"])

    @mcp.tool()
    async def adjust_inventory_quantity(
        inventory_item_id: str,
        location_id: str,
        delta: int,
        reason: str = "correction",
    ) -> str:
        """Adjust inventory by a delta (+/- from current quantity).

        Args:
            inventory_item_id: Inventory item GID
            location_id: Location GID
            delta: Amount to add (positive) or remove (negative)
            reason: Reason string e.g. 'correction', 'received', 'return_restock'
        """
        data = await shopify_gql(
            """mutation InventoryAdjustQuantities($input: InventoryAdjustQuantitiesInput!) {
              inventoryAdjustQuantities(input: $input) {
                inventoryAdjustmentGroup { id reason changes { name delta } }
                userErrors { field message }
              }
            }""",
            {"input": {"name": "available", "reason": reason, "changes": [{"inventoryItemId": inventory_item_id, "locationId": location_id, "delta": delta}]}},
        )
        e = gql_error(data, "inventoryAdjustQuantities")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["inventoryAdjustQuantities"]["inventoryAdjustmentGroup"])

    @mcp.tool()
    async def bulk_adjust_inventory(adjustments: list) -> str:
        """Adjust inventory for multiple items in parallel (5 concurrent). Returns elapsed time when large.

        Args:
            adjustments: List of adjustment objects. Each:
                inventoryItemId (str, required)
                locationId (str, required)
                delta (int, required): positive to add, negative to remove
                reason (str, optional)
        """
        start = time.monotonic()
        large = len(adjustments) > 20

        async def _adjust(adj: dict) -> dict:
            r = await shopify_gql(
                """mutation InventoryAdjustQuantities($input: InventoryAdjustQuantitiesInput!) {
                  inventoryAdjustQuantities(input: $input) {
                    inventoryAdjustmentGroup { id }
                    userErrors { field message }
                  }
                }""",
                {"input": {"name": "available", "reason": adj.get("reason", "correction"), "changes": [{"inventoryItemId": adj["inventoryItemId"], "locationId": adj["locationId"], "delta": adj["delta"]}]}},
            )
            ue = (r.get("data") or {}).get("inventoryAdjustQuantities", {}).get("userErrors", [])
            if r.get("errors") or ue:
                return {"inventoryItemId": adj["inventoryItemId"], "error": (r.get("errors") or [{}])[0].get("message") or ue[0]["message"]}
            return {"inventoryItemId": adj["inventoryItemId"], "locationId": adj["locationId"], "delta": adj["delta"], "success": True}

        results = await parallel_batch(adjustments, _adjust)
        elapsed = f"{time.monotonic() - start:.1f}s"
        resp: dict = {"processed": len(results), "elapsed": elapsed, "results": results}
        if large:
            resp["note"] = f"Bulk adjust of {len(adjustments)} items completed in {elapsed}"
        return fmt(resp)

    @mcp.tool()
    async def activate_inventory_at_location(
        inventory_item_id: str,
        location_id: str,
    ) -> str:
        """Activate tracking for an inventory item at a location.

        Args:
            inventory_item_id: Inventory item GID
            location_id: Location GID
        """
        data = await shopify_gql(
            """mutation InventoryActivate($inventoryItemId: ID!, $locationId: ID!) {
              inventoryActivate(inventoryItemId: $inventoryItemId, locationId: $locationId) {
                inventoryLevel { id location { id name } quantities(names: ["available"]) { name quantity } }
                userErrors { field message }
              }
            }""",
            {"inventoryItemId": inventory_item_id, "locationId": location_id},
        )
        e = gql_error(data, "inventoryActivate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["inventoryActivate"]["inventoryLevel"])

    @mcp.tool()
    async def deactivate_inventory_at_location(
        inventory_item_id: str,
        location_id: str,
    ) -> str:
        """Deactivate an inventory item at a specific location.

        Args:
            inventory_item_id: Inventory item GID
            location_id: Location GID
        """
        data = await shopify_gql(
            """mutation InventoryDeactivate($inventoryItemId: ID!, $locationId: ID!) {
              inventoryDeactivate(inventoryItemId: $inventoryItemId, locationId: $locationId) {
                userErrors { field message }
              }
            }""",
            {"inventoryItemId": inventory_item_id, "locationId": location_id},
        )
        e = gql_error(data, "inventoryDeactivate")
        if e:
            raise ValueError(e)
        return fmt({"deactivated": True, "inventoryItemId": inventory_item_id, "locationId": location_id})

    @mcp.tool()
    async def move_inventory(
        changes: list,
        reason: str = "movement",
    ) -> str:
        """Move inventory quantities between locations.

        Args:
            changes: List of move objects. Each:
                inventoryItemId (str)
                fromLocationId (str)
                toLocationId (str)
                quantity (int)
            reason: Reason for the move (default 'movement')
        """
        move_changes = [
            {
                "inventoryItemId": c["inventoryItemId"],
                "fromLocationId": c["fromLocationId"],
                "toLocationId": c["toLocationId"],
                "quantity": c["quantity"],
            }
            for c in changes
        ]
        data = await shopify_gql(
            """mutation InventoryMoveQuantities($input: InventoryMoveQuantitiesInput!) {
              inventoryMoveQuantities(input: $input) {
                inventoryAdjustmentGroup { id reason changes { name delta } }
                userErrors { field message }
              }
            }""",
            {"input": {"reason": reason, "changes": move_changes}},
        )
        e = gql_error(data, "inventoryMoveQuantities")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["inventoryMoveQuantities"]["inventoryAdjustmentGroup"])
