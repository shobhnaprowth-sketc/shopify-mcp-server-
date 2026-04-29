"""
Content tools — Metaobjects, Files, Menus, Pages, Themes.

Tools registered:
  ── Metaobjects ─────────────────────────────────────────────────────────────
  get_metaobject_definitions
  get_metaobject_definition
  create_metaobject_definition
  update_metaobject_definition
  delete_metaobject_definition
  get_metaobjects
  get_metaobject_by_id
  create_metaobject
  update_metaobject
  delete_metaobject
  upsert_metaobject
  ── Files ────────────────────────────────────────────────────────────────────
  get_files
  create_file_from_url
  update_file
  delete_file
  bulk_delete_files
  ── Menus ────────────────────────────────────────────────────────────────────
  get_menus
  get_menu_by_handle
  create_menu
  update_menu
  delete_menu
  ── Pages ────────────────────────────────────────────────────────────────────
  get_pages
  get_page_by_id
  create_page
  update_page
  delete_page
  ── Themes ───────────────────────────────────────────────────────────────────
  get_themes
  get_active_theme
  publish_theme
  delete_theme
"""
from typing import Optional

from client import shopify_gql, gql_error, fmt


def register_tools(mcp):

    # ── METAOBJECTS ───────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_metaobject_definitions(first: int = 50) -> str:
        """List all metaobject type definitions.

        Args:
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetMetaobjectDefs($first: Int!) {
              metaobjectDefinitions(first: $first) { edges { node {
                id name type displayNameKey
                fieldDefinitions { key name required description type { name } }
              } } }
            }""",
            {"first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["metaobjectDefinitions"]["edges"]])

    @mcp.tool()
    async def get_metaobject_definition(
        id: Optional[str] = None,
        type: Optional[str] = None,
    ) -> str:
        """Get a metaobject definition by ID or type handle.

        Args:
            id: Definition GID (use this OR type)
            type: Type handle e.g. 'product_faq' (use this OR id)
        """
        if not id and not type:
            raise ValueError("Provide either id or type")
        if id:
            data = await shopify_gql("query GetMetaobjectDefById($id: ID!) { metaobjectDefinition(id: $id) { id name type displayNameKey fieldDefinitions { key name required description type { name } } } }", {"id": id})
            if data.get("errors"):
                raise ValueError(f"GraphQL Error: {data['errors']}")
            return fmt(data["data"]["metaobjectDefinition"])
        data = await shopify_gql("query GetMetaobjectDefByType($type: String!) { metaobjectDefinitionByType(type: $type) { id name type displayNameKey fieldDefinitions { key name required description type { name } } } }", {"type": type})
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["metaobjectDefinitionByType"])

    @mcp.tool()
    async def create_metaobject_definition(
        name: str,
        type: str,
        field_definitions: list,
        display_name_key: Optional[str] = None,
    ) -> str:
        """Create a new metaobject type definition with fields.

        Args:
            name: Display name e.g. 'Product FAQ'
            type: Unique type handle (snake_case) e.g. 'product_faq'
            field_definitions: List of field objects. Each:
                name (str, required): Display name
                key (str, required): Field key (snake_case)
                type (str, required): Metafield type e.g. 'single_line_text_field', 'multi_line_text_field',
                    'number_integer', 'boolean', 'date', 'url', 'file_reference', 'product_reference'
                required (bool, default False)
                description (str, optional)
            display_name_key: Field key to use as the entry display name
        """
        defn: dict = {
            "name": name,
            "type": type,
            "fieldDefinitions": [
                {
                    "name": f["name"],
                    "key": f["key"],
                    "type": f["type"],
                    "required": f.get("required", False),
                    **({"description": f["description"]} if f.get("description") else {}),
                }
                for f in field_definitions
            ],
        }
        if display_name_key:
            defn["displayNameKey"] = display_name_key
        data = await shopify_gql(
            """mutation MetaobjectDefinitionCreate($definition: MetaobjectDefinitionCreateInput!) {
              metaobjectDefinitionCreate(definition: $definition) {
                metaobjectDefinition { id name type }
                userErrors { field message }
              }
            }""",
            {"definition": defn},
        )
        e = gql_error(data, "metaobjectDefinitionCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["metaobjectDefinitionCreate"]["metaobjectDefinition"])

    @mcp.tool()
    async def update_metaobject_definition(
        id: str,
        name: Optional[str] = None,
        display_name_key: Optional[str] = None,
        field_definitions: Optional[list] = None,
    ) -> str:
        """Update a metaobject definition.

        Args:
            id: Definition GID
            name: New display name
            display_name_key: New display name field key
            field_definitions: List of field update objects. Each:
                key (str, required): Field key to update
                name (str, optional): New display name
                required (bool, optional)
                description (str, optional)
        """
        defn: dict = {}
        if name is not None:
            defn["name"] = name
        if display_name_key is not None:
            defn["displayNameKey"] = display_name_key
        if field_definitions:
            defn["fieldDefinitions"] = [{"update": f} for f in field_definitions]
        data = await shopify_gql(
            """mutation MetaobjectDefinitionUpdate($id: ID!, $definition: MetaobjectDefinitionUpdateInput!) {
              metaobjectDefinitionUpdate(id: $id, definition: $definition) {
                metaobjectDefinition { id name type }
                userErrors { field message }
              }
            }""",
            {"id": id, "definition": defn},
        )
        e = gql_error(data, "metaobjectDefinitionUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["metaobjectDefinitionUpdate"]["metaobjectDefinition"])

    @mcp.tool()
    async def delete_metaobject_definition(id: str) -> str:
        """Delete a metaobject definition and ALL its entries.

        Args:
            id: Definition GID
        """
        data = await shopify_gql(
            """mutation MetaobjectDefinitionDelete($id: ID!) {
              metaobjectDefinitionDelete(id: $id) { deletedId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "metaobjectDefinitionDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["metaobjectDefinitionDelete"]["deletedId"]})

    @mcp.tool()
    async def get_metaobjects(type: str, first: int = 50) -> str:
        """List metaobject entries of a given type.

        Args:
            type: Metaobject type handle
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetMetaobjects($type: String!, $first: Int!) {
              metaobjects(type: $type, first: $first) { edges { node {
                id handle type updatedAt
                fields { key value jsonValue type }
              } } }
            }""",
            {"type": type, "first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["metaobjects"]["edges"]])

    @mcp.tool()
    async def get_metaobject_by_id(id: str) -> str:
        """Get a single metaobject entry by ID.

        Args:
            id: Metaobject GID
        """
        data = await shopify_gql(
            """query GetMetaobject($id: ID!) {
              metaobject(id: $id) { id handle type updatedAt fields { key value jsonValue type } }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["metaobject"])

    @mcp.tool()
    async def create_metaobject(
        type: str,
        fields: list,
        handle: Optional[str] = None,
        status: Optional[str] = None,
    ) -> str:
        """Create a new metaobject entry.

        Args:
            type: Metaobject type handle
            fields: List of {"key": "field_key", "value": "field_value"} objects
            handle: Optional unique handle
            status: ACTIVE | DRAFT (for publishable metaobjects)
        """
        metaobject: dict = {"type": type, "fields": fields}
        if handle:
            metaobject["handle"] = handle
        if status:
            metaobject["capabilities"] = {"publishable": {"status": status}}
        data = await shopify_gql(
            """mutation MetaobjectCreate($metaobject: MetaobjectCreateInput!) {
              metaobjectCreate(metaobject: $metaobject) {
                metaobject { id handle type fields { key value } }
                userErrors { field message }
              }
            }""",
            {"metaobject": metaobject},
        )
        e = gql_error(data, "metaobjectCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["metaobjectCreate"]["metaobject"])

    @mcp.tool()
    async def update_metaobject(
        id: str,
        fields: list,
        handle: Optional[str] = None,
        status: Optional[str] = None,
    ) -> str:
        """Update a metaobject entry's fields.

        Args:
            id: Metaobject GID
            fields: List of {"key": "field_key", "value": "new_value"} objects
            handle: New handle
            status: ACTIVE | DRAFT
        """
        metaobject: dict = {"fields": fields}
        if handle:
            metaobject["handle"] = handle
        if status:
            metaobject["capabilities"] = {"publishable": {"status": status}}
        data = await shopify_gql(
            """mutation MetaobjectUpdate($id: ID!, $metaobject: MetaobjectUpdateInput!) {
              metaobjectUpdate(id: $id, metaobject: $metaobject) {
                metaobject { id handle type fields { key value } }
                userErrors { field message }
              }
            }""",
            {"id": id, "metaobject": metaobject},
        )
        e = gql_error(data, "metaobjectUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["metaobjectUpdate"]["metaobject"])

    @mcp.tool()
    async def delete_metaobject(id: str) -> str:
        """Delete a metaobject entry.

        Args:
            id: Metaobject GID
        """
        data = await shopify_gql(
            """mutation MetaobjectDelete($id: ID!) {
              metaobjectDelete(id: $id) { deletedId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "metaobjectDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["metaobjectDelete"]["deletedId"]})

    @mcp.tool()
    async def upsert_metaobject(
        type: str,
        handle: str,
        fields: list,
        status: Optional[str] = None,
    ) -> str:
        """Create or update a metaobject by handle (idempotent).

        Args:
            type: Metaobject type handle
            handle: Unique handle to match on (creates if missing, updates if exists)
            fields: List of {"key": "k", "value": "v"} objects
            status: ACTIVE | DRAFT
        """
        metaobject: dict = {"fields": fields}
        if status:
            metaobject["capabilities"] = {"publishable": {"status": status}}
        data = await shopify_gql(
            """mutation MetaobjectUpsert($handle: MetaobjectHandleInput!, $metaobject: MetaobjectUpsertInput!) {
              metaobjectUpsert(handle: $handle, metaobject: $metaobject) {
                metaobject { id handle type fields { key value } }
                userErrors { field message }
              }
            }""",
            {"handle": {"type": type, "handle": handle}, "metaobject": metaobject},
        )
        e = gql_error(data, "metaobjectUpsert")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["metaobjectUpsert"]["metaobject"])

    # ── FILES ─────────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_files(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List files in the Shopify file manager.

        Args:
            first: Number to return (default 50)
            query: Filter e.g. 'filename:logo'
        """
        data = await shopify_gql(
            """query GetFiles($first: Int!, $query: String) {
              files(first: $first, query: $query) { edges { node {
                id alt createdAt
                ... on MediaImage { id alt mimeType image { url width height } }
                ... on Video        { id alt mimeType sources { url mimeType } }
                ... on GenericFile  { id alt mimeType url }
              } } }
            }""",
            {"first": first, "query": query},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["files"]["edges"]])

    @mcp.tool()
    async def create_file_from_url(
        original_source: str,
        content_type: str = "IMAGE",
        alt: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> str:
        """Upload a file to Shopify from a public URL.

        Args:
            original_source: Public URL of the file to upload
            content_type: IMAGE | VIDEO | DOCUMENT | GENERIC_FILE (default IMAGE)
            alt: Alt text
            filename: Desired filename in Shopify
        """
        file_input: dict = {"originalSource": original_source, "contentType": content_type}
        if alt:
            file_input["alt"] = alt
        if filename:
            file_input["filename"] = filename
        data = await shopify_gql(
            """mutation FileCreate($files: [FileCreateInput!]!) {
              fileCreate(files: $files) {
                files {
                  id alt
                  ... on MediaImage { image { url } }
                  ... on GenericFile { url }
                }
                userErrors { field message }
              }
            }""",
            {"files": [file_input]},
        )
        e = gql_error(data, "fileCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["fileCreate"]["files"])

    @mcp.tool()
    async def update_file(
        id: str,
        alt: Optional[str] = None,
        original_source: Optional[str] = None,
    ) -> str:
        """Update a file's alt text or replace its source URL.

        Args:
            id: File GID
            alt: New alt text
            original_source: New source URL to replace file content
        """
        file_input: dict = {"id": id}
        if alt is not None:
            file_input["alt"] = alt
        if original_source:
            file_input["originalSource"] = original_source
        data = await shopify_gql(
            """mutation FileUpdate($files: [FileUpdateInput!]!) {
              fileUpdate(files: $files) {
                files { id alt ... on MediaImage { image { url } } ... on GenericFile { url } }
                userErrors { field message }
              }
            }""",
            {"files": [file_input]},
        )
        e = gql_error(data, "fileUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["fileUpdate"]["files"])

    @mcp.tool()
    async def delete_file(id: str) -> str:
        """Delete a single file.

        Args:
            id: File GID
        """
        data = await shopify_gql(
            """mutation FileDelete($fileIds: [ID!]!) {
              fileDelete(fileIds: $fileIds) { deletedFileIds userErrors { field message } }
            }""",
            {"fileIds": [id]},
        )
        e = gql_error(data, "fileDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["fileDelete"]["deletedFileIds"]})

    @mcp.tool()
    async def bulk_delete_files(ids: list) -> str:
        """Delete multiple files in chunks of 100.

        Args:
            ids: List of file GIDs to delete
        """
        CHUNK = 100
        all_deleted: list = []
        for i in range(0, len(ids), CHUNK):
            chunk = ids[i : i + CHUNK]
            data = await shopify_gql(
                """mutation FileDelete($fileIds: [ID!]!) {
                  fileDelete(fileIds: $fileIds) { deletedFileIds userErrors { field message } }
                }""",
                {"fileIds": chunk},
            )
            e = gql_error(data, "fileDelete")
            if e:
                raise ValueError(f"Chunk {i // CHUNK + 1}: {e}")
            all_deleted.extend(data["data"]["fileDelete"]["deletedFileIds"] or [])
        return fmt({"deleted": len(all_deleted)})

    # ── MENUS ─────────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_menus(first: int = 20) -> str:
        """List all navigation menus with their items.

        Args:
            first: Number to return (default 20)
        """
        data = await shopify_gql(
            """query GetMenus($first: Int!) {
              menus(first: $first) { edges { node {
                id title handle
                items { id title url type items { id title url type } }
              } } }
            }""",
            {"first": first},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["menus"]["edges"]])

    @mcp.tool()
    async def get_menu_by_handle(handle: str) -> str:
        """Get a navigation menu by its handle.

        Args:
            handle: Menu handle e.g. 'main-menu', 'footer'
        """
        data = await shopify_gql(
            """query GetMenuByHandle($handle: String!) {
              menu(handle: $handle) { id title handle
                items { id title url type resourceId items { id title url type resourceId } }
              }
            }""",
            {"handle": handle},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["menu"])

    @mcp.tool()
    async def create_menu(
        title: str,
        handle: str,
        items: Optional[list] = None,
    ) -> str:
        """Create a navigation menu.

        Args:
            title: Menu title
            handle: URL handle e.g. 'main-menu'
            items: List of menu item objects. Each:
                title (str, required)
                type (str, required): HTTP | FRONTPAGE | CATALOG | COLLECTION | PRODUCT | PAGE | BLOG | ARTICLE
                url (str, for HTTP type)
                resourceId (str, for Shopify resource types)
                items (list, for nested sub-items)
        """
        data = await shopify_gql(
            """mutation MenuCreate($title: String!, $handle: String!, $items: [MenuItemCreateInput!]) {
              menuCreate(title: $title, handle: $handle, items: $items) {
                menu { id title handle }
                userErrors { field message }
              }
            }""",
            {"title": title, "handle": handle, "items": items or []},
        )
        e = gql_error(data, "menuCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["menuCreate"]["menu"])

    @mcp.tool()
    async def update_menu(
        id: str,
        title: Optional[str] = None,
        items: Optional[list] = None,
    ) -> str:
        """Update a menu's title or replace all items.

        Args:
            id: Menu GID
            title: New title
            items: Replacement items list (replaces ALL existing items)
        """
        data = await shopify_gql(
            """mutation MenuUpdate($id: ID!, $title: String, $items: [MenuItemUpdateInput!]) {
              menuUpdate(id: $id, title: $title, items: $items) {
                menu { id title handle items { id title url type } }
                userErrors { field message }
              }
            }""",
            {"id": id, "title": title, "items": items},
        )
        e = gql_error(data, "menuUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["menuUpdate"]["menu"])

    @mcp.tool()
    async def delete_menu(id: str) -> str:
        """Delete a navigation menu.

        Args:
            id: Menu GID
        """
        data = await shopify_gql(
            """mutation MenuDelete($id: ID!) {
              menuDelete(id: $id) { deletedMenuId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "menuDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["menuDelete"]["deletedMenuId"]})

    # ── PAGES ─────────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_pages(
        first: int = 50,
        query: Optional[str] = None,
    ) -> str:
        """List online store pages.

        Args:
            first: Number to return (default 50)
            query: Filter e.g. 'title:About'
        """
        data = await shopify_gql(
            """query GetPages($first: Int!, $query: String) {
              pages(first: $first, query: $query) { edges { node {
                id title handle bodySummary isPublished publishedAt createdAt updatedAt
              } } }
            }""",
            {"first": first, "query": query},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["pages"]["edges"]])

    @mcp.tool()
    async def get_page_by_id(id: str) -> str:
        """Get a page with full HTML content and metafields.

        Args:
            id: Page GID
        """
        data = await shopify_gql(
            """query GetPage($id: ID!) {
              page(id: $id) {
                id title handle body bodySummary author isPublished publishedAt createdAt updatedAt
                metafields(first: 20) { edges { node { namespace key value type } } }
              }
            }""",
            {"id": id},
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt(data["data"]["page"])

    @mcp.tool()
    async def create_page(
        title: str,
        body: Optional[str] = None,
        handle: Optional[str] = None,
        author: Optional[str] = None,
        is_published: bool = True,
        metafields: Optional[list] = None,
    ) -> str:
        """Create an online store page.

        Args:
            title: Page title
            body: HTML body content
            handle: URL handle (auto-generated if omitted)
            author: Author name
            is_published: Publish immediately (default True)
            metafields: List of {"namespace": "ns", "key": "k", "value": "v", "type": "t"}
        """
        page_input: dict = {"title": title, "isPublished": is_published}
        if body is not None:
            page_input["body"] = body
        if handle:
            page_input["handle"] = handle
        if author:
            page_input["author"] = author
        if metafields:
            page_input["metafields"] = metafields
        data = await shopify_gql(
            """mutation PageCreate($page: PageCreateInput!) {
              pageCreate(page: $page) { page { id title handle isPublished } userErrors { field message } }
            }""",
            {"page": page_input},
        )
        e = gql_error(data, "pageCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["pageCreate"]["page"])

    @mcp.tool()
    async def update_page(
        id: str,
        title: Optional[str] = None,
        body: Optional[str] = None,
        handle: Optional[str] = None,
        is_published: Optional[bool] = None,
    ) -> str:
        """Update an online store page.

        Args:
            id: Page GID
            title: New title
            body: New HTML body
            handle: New URL handle
            is_published: Publish or unpublish
        """
        page_input: dict = {}
        if title is not None:
            page_input["title"] = title
        if body is not None:
            page_input["body"] = body
        if handle is not None:
            page_input["handle"] = handle
        if is_published is not None:
            page_input["isPublished"] = is_published
        data = await shopify_gql(
            """mutation PageUpdate($id: ID!, $page: PageUpdateInput!) {
              pageUpdate(id: $id, page: $page) { page { id title handle isPublished } userErrors { field message } }
            }""",
            {"id": id, "page": page_input},
        )
        e = gql_error(data, "pageUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["pageUpdate"]["page"])

    @mcp.tool()
    async def delete_page(id: str) -> str:
        """Delete an online store page.

        Args:
            id: Page GID
        """
        data = await shopify_gql(
            """mutation PageDelete($id: ID!) {
              pageDelete(id: $id) { deletedPageId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "pageDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["pageDelete"]["deletedPageId"]})

    # ── THEMES ────────────────────────────────────────────────────────────────

    @mcp.tool()
    async def get_themes() -> str:
        """List all installed themes with their roles (MAIN, UNPUBLISHED, DEMO)."""
        data = await shopify_gql(
            """query GetThemes {
              themes(first: 20) { edges { node { id name role createdAt updatedAt themeStoreId } } }
            }"""
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        return fmt([n["node"] for n in data["data"]["themes"]["edges"]])

    @mcp.tool()
    async def get_active_theme() -> str:
        """Get the currently published (MAIN) theme."""
        data = await shopify_gql(
            """query GetActiveTheme {
              themes(first: 1, roles: [MAIN]) { edges { node { id name role createdAt updatedAt } } }
            }"""
        )
        if data.get("errors"):
            raise ValueError(f"GraphQL Error: {data['errors']}")
        themes = data["data"]["themes"]["edges"]
        return fmt(themes[0]["node"] if themes else None)

    @mcp.tool()
    async def publish_theme(id: str) -> str:
        """Set a theme as the published (MAIN) theme.

        Args:
            id: Theme GID to publish
        """
        data = await shopify_gql(
            """mutation ThemePublish($id: ID!) {
              themePublish(id: $id) { theme { id name role } userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "themePublish")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["themePublish"]["theme"])

    @mcp.tool()
    async def delete_theme(id: str) -> str:
        """Delete an unpublished theme. Cannot delete the currently active theme.

        Args:
            id: Theme GID
        """
        data = await shopify_gql(
            """mutation ThemeDelete($id: ID!) {
              themeDelete(id: $id) { deletedThemeId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "themeDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["themeDelete"]["deletedThemeId"]})
