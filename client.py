"""
Shopify Admin GraphQL client.

Shared by all tool modules. Provides:
  shopify_gql()      - Execute a GQL query/mutation with rate-limit retry
  gql_error()        - Extract error string from a GQL response (or None)
  parallel_batch()   - Run an async fn across a list with bounded concurrency
  fmt()              - Pretty-print a dict as JSON string (tool return value)
"""
import asyncio
import json
import time

import httpx

from config import GQL_URL, ACCESS_TOKEN


async def shopify_gql(
    query: str,
    variables: dict | None = None,
    retries: int = 3,
) -> dict:
    """POST a GraphQL request to Shopify Admin API.  Retries on 429 with Retry-After."""
    variables = variables or {}
    headers = {
        "Content-Type": "application/json",
        "X-Shopify-Access-Token": ACCESS_TOKEN,
    }
    async with httpx.AsyncClient(timeout=30.0) as http:
        for attempt in range(retries + 1):
            resp = await http.post(
                GQL_URL,
                json={"query": query, "variables": variables},
                headers=headers,
            )
            if resp.status_code == 429 and attempt < retries:
                wait = int(resp.headers.get("Retry-After", "2"))
                await asyncio.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
    raise RuntimeError("Shopify GraphQL: max retries exceeded")


def gql_error(data: dict, key: str) -> str | None:
    """Return an error string if the response contains top-level errors or userErrors."""
    if "errors" in data:
        return f"GraphQL Error: {json.dumps(data['errors'])}"
    node = (data.get("data") or {}).get(key) or {}
    if isinstance(node, dict):
        ue = node.get("userErrors", [])
        if ue:
            return "Error: " + ", ".join(e["message"] for e in ue)
    return None


async def parallel_batch(
    items: list,
    fn,
    concurrency: int = 5,
) -> list:
    """Run fn(item) for each item with up to `concurrency` concurrent coroutines.
    Failed items return {"error": "<message>"} instead of raising.
    """
    results: list = []
    for i in range(0, len(items), concurrency):
        chunk = items[i : i + concurrency]
        settled = await asyncio.gather(
            *[fn(item) for item in chunk], return_exceptions=True
        )
        results.extend(
            r if not isinstance(r, Exception) else {"error": str(r)}
            for r in settled
        )
    return results


def fmt(obj: object) -> str:
    """JSON-serialize obj for return from a tool function."""
    return json.dumps(obj, indent=2, default=str)
