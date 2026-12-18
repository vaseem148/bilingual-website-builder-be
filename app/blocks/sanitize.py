"""Server-side HTML sanitising for rich text (allow-list, via nh3 / ammonia).

The editor produces a small subset of HTML. Everything else (scripts, event handlers, styles,
iframes, `javascript:` URLs, comments) is removed before a draft is stored, so a published site
can render rich text with `dangerouslySetInnerHTML` safely.
"""

import re

import nh3

ALLOWED_TAGS = frozenset(
    {"p", "br", "strong", "b", "em", "i", "u", "s", "a", "ul", "ol", "li", "h2", "h3", "h4"}
    | {"blockquote"}
)
ALLOWED_ATTRIBUTES = {"a": frozenset({"href", "title"})}
URL_SCHEMES = frozenset({"http", "https", "mailto", "tel"})
LINK_REL = "noopener noreferrer"
MAX_HTML_LENGTH = 20_000

_TAG_RE = re.compile(r"<[^>]*>")
_SPACE_RE = re.compile(r"\s+")


def sanitize_html(html: str) -> str:
    """Return HTML that contains only allow-listed tags, attributes and URL schemes."""
    cleaned: str = nh3.clean(
        html,
        tags=set(ALLOWED_TAGS),
        attributes={tag: set(attrs) for tag, attrs in ALLOWED_ATTRIBUTES.items()},
        url_schemes=set(URL_SCHEMES),
        link_rel=LINK_REL,
        strip_comments=True,
    )
    return cleaned


def html_to_text(html: str) -> str:
    """Visible text of a sanitised fragment (for emptiness checks and translation prompts)."""
    text = _TAG_RE.sub(" ", html)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<")
    text = text.replace("&gt;", ">").replace("&quot;", '"').replace("&#39;", "'")
    return _SPACE_RE.sub(" ", text).strip()
