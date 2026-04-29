"""Loads environment variables and exports shared constants."""
import os
from dotenv import load_dotenv

_here = os.path.dirname(os.path.abspath(__file__))

# Load .env from this dir first, fall back to parent dir (where existing .env lives)
load_dotenv(os.path.join(_here, ".env"))
load_dotenv(os.path.join(_here, "..", ".env"))

ACCESS_TOKEN: str = os.environ["SHOPIFY_ACCESS_TOKEN"]
DOMAIN: str = os.environ["MYSHOPIFY_DOMAIN"]
API_VERSION: str = os.environ.get("SHOPIFY_API_VERSION", "2026-01")
GQL_URL: str = f"https://{DOMAIN}/admin/api/{API_VERSION}/graphql.json"
