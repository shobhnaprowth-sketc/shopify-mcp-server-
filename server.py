#!/usr/bin/env python3
"""
Shopify MCP Server — single entry point for all Shopify Admin API tools.

Usage:
  stdio mode (Claude CLI):
      python server.py

  HTTP mode (production / multi-client):
      python server.py --http --port=3001

Tool groups and their files:
  tools/products.py    — Products, Variants, Options
  tools/orders.py      — Orders
  tools/customers.py   — Customers
  tools/blogs.py       — Blogs + Blog Posts
  tools/collections.py — Collections
  tools/catalog.py     — B2B Catalogs, Price Lists, Currencies, Markets
  tools/inventory.py   — Locations, Inventory Items & Levels
  tools/discounts.py   — Discount Codes, Automatic Discounts
  tools/content.py     — Metaobjects, Files, Menus, Pages, Themes
  tools/analytics.py   — ShopifyQL, Reports, Campaigns, Attribution
"""
import os
import sys
# Make shopify_mcp/ importable as a flat namespace (client, config, tools.*)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP
    

from tools import ALL_MODULES

# ──  MCP server instance ────────────────────────────────────
mcp = FastMCP(
    name="shopify-store"
)


# ── Register every tool group ─────────────────────────────────────────────────
for _module in ALL_MODULES:
    _module.register_tools(mcp)

# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import sys

    _http = "--http" in sys.argv
    _port = 3001
    for _arg in sys.argv:
        if _arg.startswith("--port="):
            _port = int(_arg.split("=")[1])

    if _http:
        import json
        import uvicorn
        from config import DOMAIN

        # ── Health check ──────────────────────────────────────────────────
        async def _health(_scope, _receive, send):
            body = json.dumps({
                "status": "ok",
                "server": "shopify-mcp",
                "store": DOMAIN,
                "endpoint": "/shopify",
                "tool_groups": len(ALL_MODULES),
            }).encode()

            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [
                    [b"content-type", b"application/json"],
                    [b"content-length", str(len(body)).encode()],
                ],
            })
            await send({
                "type": "http.response.body",
                "body": body
            })

        _mcp_app = mcp.streamable_http_app()

        # ── Router with SSE fallback ──────────────────────────────────────
        class _Router:
            async def __call__(self, scope, receive, send):
                path = scope.get("path", "")

                # Health endpoint
                if scope["type"] == "http" and path == "/health":
                    await _health(scope, receive, send)
                    return

                # Rewrite /shopify → /mcp
                if path.startswith("/shopify"):
                    scope = {**scope, "path": "/mcp" + path[8:]}

                #  Inject Accept header if missing (dev-friendly fallback)
                if scope["type"] == "http":
                    headers = dict(scope.get("headers", []))
                    accept = headers.get(b"accept", b"")

                    if b"text/event-stream" not in accept:
                        # append header instead of replacing
                        new_headers = list(scope.get("headers", []))
                        new_headers.append((b"accept", b"text/event-stream"))
                        scope = {**scope, "headers": new_headers}

                await _mcp_app(scope, receive, send)

        print(f"Shopify MCP running on http://0.0.0.0:{_port}")
        print(f"  MCP endpoint : http://0.0.0.0:{_port}/shopify")
        print(f"  Health check : http://0.0.0.0:{_port}/health")

        uvicorn.run(_Router(), host="0.0.0.0", port=_port)

    else:
        mcp.run()