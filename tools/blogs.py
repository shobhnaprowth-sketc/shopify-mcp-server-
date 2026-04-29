"""
Blogs & Blog Posts tools.

Tools registered:
  get_blogs                list blogs
  create_blog              create a blog
  edit_blog                update a blog
  delete_blog              delete a blog
  bulk_delete_blogs        delete multiple blogs in parallel
  get_blog_posts           list posts for a blog
  create_blog_post         create a post
  edit_blog_post           update a post
  delete_blog_post         delete a post
  bulk_delete_blog_posts   delete multiple posts in parallel
  bulk_create_blog_posts   create multiple posts in parallel
"""
import asyncio
from typing import Optional

from client import shopify_gql, gql_error, parallel_batch, fmt


def register_tools(mcp):

    @mcp.tool()
    async def get_blogs(first: int = 50) -> str:
        """List all blogs in the store.

        Args:
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetBlogs($first: Int!) {
              blogs(first: $first) { edges { node {
                id title handle commentPolicy
              } } }
            }""",
            {"first": first},
        )
        return fmt([n["node"] for n in data["data"]["blogs"]["edges"]])

    @mcp.tool()
    async def create_blog(
        title: str,
        comment_policy: Optional[str] = None,
    ) -> str:
        """Create a new blog.

        Args:
            title: Blog title
            comment_policy: CLOSED | MODERATE | AUTO_PUBLISHED (default CLOSED)
        """
        blog_input: dict = {"title": title}
        if comment_policy:
            blog_input["commentPolicy"] = comment_policy
        data = await shopify_gql(
            """mutation BlogCreate($blog: BlogCreateInput!) {
              blogCreate(blog: $blog) {
                blog { id title handle }
                userErrors { field message }
              }
            }""",
            {"blog": blog_input},
        )
        e = gql_error(data, "blogCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["blogCreate"]["blog"])

    @mcp.tool()
    async def edit_blog(
        id: str,
        title: Optional[str] = None,
        comment_policy: Optional[str] = None,
    ) -> str:
        """Update a blog's title or comment policy.

        Args:
            id: Blog GID
            title: New title
            comment_policy: CLOSED | MODERATE | AUTO_PUBLISHED
        """
        blog_input: dict = {}
        if title:
            blog_input["title"] = title
        if comment_policy:
            blog_input["commentPolicy"] = comment_policy
        data = await shopify_gql(
            """mutation BlogUpdate($id: ID!, $blog: BlogUpdateInput!) {
              blogUpdate(id: $id, blog: $blog) {
                blog { id title handle commentPolicy }
                userErrors { field message }
              }
            }""",
            {"id": id, "blog": blog_input},
        )
        e = gql_error(data, "blogUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["blogUpdate"]["blog"])

    @mcp.tool()
    async def delete_blog(id: str) -> str:
        """Delete a blog and all its posts.

        Args:
            id: Blog GID
        """
        data = await shopify_gql(
            """mutation BlogDelete($id: ID!) {
              blogDelete(id: $id) { deletedBlogId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "blogDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["blogDelete"]["deletedBlogId"]})

    @mcp.tool()
    async def bulk_delete_blogs(blog_ids: list) -> str:
        """Delete multiple blogs in parallel (5 concurrent).

        Args:
            blog_ids: List of blog GIDs to delete
        """
        async def _delete(blog_id: str) -> dict:
            r = await shopify_gql(
                """mutation BlogDelete($id: ID!) {
                  blogDelete(id: $id) { deletedBlogId userErrors { field message } }
                }""",
                {"id": blog_id},
            )
            ue = (r.get("data") or {}).get("blogDelete", {}).get("userErrors", [])
            return {"id": blog_id, "deleted": not ue, "error": ue[0]["message"] if ue else None}

        results = await parallel_batch(blog_ids, _delete)
        return fmt(results)

    @mcp.tool()
    async def get_blog_posts(
        blog_id: str,
        first: int = 50,
    ) -> str:
        """List posts for a specific blog.

        Args:
            blog_id: Blog GID
            first: Number to return (default 50)
        """
        data = await shopify_gql(
            """query GetBlogPosts($blogId: ID!, $first: Int!) {
              blog(id: $blogId) {
                id title
                articles(first: $first) { edges { node {
                  id title handle
                  author { name }
                  publishedAt createdAt tags
                  image { url altText }
                  summary
                } } }
              }
            }""",
            {"blogId": blog_id, "first": first},
        )
        return fmt(data["data"]["blog"])

    @mcp.tool()
    async def create_blog_post(
        blog_id: str,
        title: str,
        body_html: Optional[str] = None,
        author: Optional[str] = None,
        tags: Optional[list] = None,
        publish_now: Optional[bool] = None,
        publish_date: Optional[str] = None,
        summary: Optional[str] = None,
        image_url: Optional[str] = None,
        image_alt: Optional[str] = None,
    ) -> str:
        """Create a blog post (article).

        Args:
            blog_id: Blog GID
            title: Post title
            body_html: HTML content
            author: Author name
            tags: List of tag strings
            publish_now: True to publish immediately, False/None to save as draft
            publish_date: ISO 8601 scheduled publish date e.g. 2026-05-01T10:00:00Z
            summary: Plain-text or HTML excerpt/summary
            image_url: Featured image URL
            image_alt: Featured image alt text
        """
        article_input: dict = {"title": title, "blogId": blog_id}
        if body_html:
            article_input["body"] = body_html
        if author:
            article_input["author"] = {"name": author}
        if tags:
            article_input["tags"] = list(tags) if isinstance(tags, list) else [t.strip() for t in tags.split(",")]
        if publish_now is not None:
            article_input["isPublished"] = publish_now
        if publish_date:
            article_input["publishDate"] = publish_date
        if summary:
            article_input["summary"] = summary
        if image_url:
            article_input["image"] = {"url": image_url, "altText": image_alt or ""}

        data = await shopify_gql(
            """mutation ArticleCreate($article: ArticleCreateInput!) {
              articleCreate(article: $article) {
                article { id title handle publishedAt }
                userErrors { field message }
              }
            }""",
            {"article": article_input},
        )
        e = gql_error(data, "articleCreate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["articleCreate"]["article"])

    @mcp.tool()
    async def edit_blog_post(
        id: str,
        title: Optional[str] = None,
        body_html: Optional[str] = None,
        author: Optional[str] = None,
        tags: Optional[list] = None,
        publish_now: Optional[bool] = None,
        publish_date: Optional[str] = None,
        summary: Optional[str] = None,
    ) -> str:
        """Update a blog post.

        Args:
            id: Article GID
            title: New title
            body_html: New HTML content
            author: New author name
            tags: Replacement tag list
            publish_now: True to publish, False to unpublish
            publish_date: ISO 8601 scheduled publish date
            summary: New summary/excerpt
        """
        article_input: dict = {}
        if title:
            article_input["title"] = title
        if body_html is not None:
            article_input["body"] = body_html
        if author:
            article_input["author"] = {"name": author}
        if tags is not None:
            article_input["tags"] = list(tags) if isinstance(tags, list) else [t.strip() for t in tags.split(",")]
        if publish_now is not None:
            article_input["isPublished"] = publish_now
        if publish_date is not None:
            article_input["publishDate"] = publish_date
        if summary is not None:
            article_input["summary"] = summary

        data = await shopify_gql(
            """mutation ArticleUpdate($id: ID!, $article: ArticleUpdateInput!) {
              articleUpdate(id: $id, article: $article) {
                article { id title handle publishedAt }
                userErrors { field message }
              }
            }""",
            {"id": id, "article": article_input},
        )
        e = gql_error(data, "articleUpdate")
        if e:
            raise ValueError(e)
        return fmt(data["data"]["articleUpdate"]["article"])

    @mcp.tool()
    async def delete_blog_post(id: str) -> str:
        """Delete a blog post.

        Args:
            id: Article GID
        """
        data = await shopify_gql(
            """mutation ArticleDelete($id: ID!) {
              articleDelete(id: $id) { deletedArticleId userErrors { field message } }
            }""",
            {"id": id},
        )
        e = gql_error(data, "articleDelete")
        if e:
            raise ValueError(e)
        return fmt({"deleted": data["data"]["articleDelete"]["deletedArticleId"]})

    @mcp.tool()
    async def bulk_delete_blog_posts(article_ids: list) -> str:
        """Delete multiple blog posts in parallel (5 concurrent).

        Args:
            article_ids: List of article GIDs to delete
        """
        async def _delete(article_id: str) -> dict:
            r = await shopify_gql(
                """mutation ArticleDelete($id: ID!) {
                  articleDelete(id: $id) { deletedArticleId userErrors { field message } }
                }""",
                {"id": article_id},
            )
            ue = (r.get("data") or {}).get("articleDelete", {}).get("userErrors", [])
            return {"id": article_id, "deleted": not ue, "error": ue[0]["message"] if ue else None}

        return fmt(await parallel_batch(article_ids, _delete))

    @mcp.tool()
    async def bulk_create_blog_posts(
        blog_id: str,
        posts: list,
    ) -> str:
        """Create multiple blog posts in parallel (5 concurrent).

        Args:
            blog_id: Blog GID to add posts to
            posts: List of post objects. Each:
                title (str, required)
                body_html (str)           — HTML content
                author (str)              — author name
                tags (list of str)
                publish_now (bool)        — True to publish immediately
                publish_date (str)        — ISO 8601 scheduled date
                summary (str)             — excerpt text
        """
        async def _create(post: dict) -> dict:
            article_input: dict = {"title": post["title"], "blogId": blog_id}
            if post.get("body_html"):
                article_input["body"] = post["body_html"]
            if post.get("author"):
                article_input["author"] = {"name": post["author"]}
            if post.get("tags"):
                t = post["tags"]
                article_input["tags"] = list(t) if isinstance(t, list) else [x.strip() for x in t.split(",")]
            if post.get("publish_now") is not None:
                article_input["isPublished"] = post["publish_now"]
            if post.get("publish_date"):
                article_input["publishDate"] = post["publish_date"]
            if post.get("summary"):
                article_input["summary"] = post["summary"]
            r = await shopify_gql(
                """mutation ArticleCreate($article: ArticleCreateInput!) {
                  articleCreate(article: $article) {
                    article { id title handle }
                    userErrors { field message }
                  }
                }""",
                {"article": article_input},
            )
            ue = (r.get("data") or {}).get("articleCreate", {}).get("userErrors", [])
            if ue:
                return {"title": post["title"], "error": ue[0]["message"]}
            return r["data"]["articleCreate"]["article"]

        results = await parallel_batch(posts, _create)
        return fmt({"created": len([r for r in results if "id" in r]), "total": len(posts), "results": results})
