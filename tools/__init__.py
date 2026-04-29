"""
Tool registry — each module exposes register_tools(mcp).
server.py iterates ALL_MODULES and calls register_tools for each.

To add a new tool group:
  1. Create tools/<group>.py with a register_tools(mcp) function
  2. Import it here and append to ALL_MODULES
"""
from . import (
    products,
    orders,
    customers,
    blogs,
    collections,
    catalog,
    inventory,
    discounts,
    content,
    analytics,
    seo_blog,
)
from .prompts.seo_research import build_seo_research_prompt, SEO_RESEARCH_JSON_SCHEMA

ALL_MODULES = [
    products,
    orders,
    customers,
    blogs,
    collections,
    catalog,
    inventory,
    discounts,
    content,
    analytics,
    seo_blog,
]
__all__ = [
    "build_seo_research_prompt",
    "SEO_RESEARCH_JSON_SCHEMA",
]
 