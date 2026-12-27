"""URL canonicalization, safe target validation, result models, and HTML extraction."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from ipaddress import ip_address
import re
import socket
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

TRACKING_KEYS = {"gclid", "fbclid", "msclkid", "yclid", "_ga", "_gl"}
SKIP_PATHS = re.compile(r"^/(?:wp-admin|admin|login|logout|sign-in|signin|cart|checkout)(?:/|$)", re.I)
SKIP_EXTENSIONS = re.compile(
    r"\.(?:jpe?g|png|gif|webp|svg|ico|css|js|map|woff2?|ttf|otf|pdf|zip|mp[34]|mov|avi)(?:$|\?)", re.I
)


def normalize_url(value: str, base: str | None = None) -> str:
    """Keep meaningful query parameters while removing fragments and known trackers."""
    absolute = urljoin(base, value.strip()) if base else value.strip()
    p = urlsplit(absolute)
    scheme = p.scheme.lower()
    if scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("Only absolute HTTP(S) URLs without credentials are supported")
    try:
        port = p.port
    except ValueError as exc:
        raise ValueError("Invalid URL port") from exc
    host = p.hostname.lower().rstrip(".")
    if not host:
        raise ValueError("Missing hostname")
    if ":" in host:
        host = "[" + host + "]"
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    authority = host + (":" + str(port) if port and not default_port else "")
    query = urlencode(
        sorted(
            (k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
            if k.lower() not in TRACKING_KEYS and not k.lower().startswith("utm_")
        ),
        doseq=True,
    )
    return urlunsplit((scheme, authority, p.path or "/", query, ""))


def same_host(url: str, root: str) -> bool:
    return urlsplit(url).hostname == urlsplit(root).hostname


def crawlable_path(url: str) -> bool:
    p = urlsplit(url)
    return not SKIP_PATHS.search(p.path) and not SKIP_EXTENSIONS.search(p.path)


@lru_cache(maxsize=512)
def _addresses(host: str) -> tuple[str, ...]:
    try:
        return tuple({entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})
    except socket.gaierror as exc:
        raise ValueError("Hostname cannot be resolved") from exc


def validate_target(url: str, allow_private: bool = False) -> None:
    """Prevent obvious SSRF targets. Enforce network egress policy in production too."""
    p = urlsplit(normalize_url(url))
    if allow_private:
        return
    if p.hostname in {"localhost", "localhost.localdomain"} or p.hostname.endswith(".localhost"):
        raise ValueError("Local targets are blocked")
    try:
        addresses = (str(ip_address(p.hostname)),)
    except ValueError:
        addresses = _addresses(p.hostname)
    if not addresses or any(not ip_address(a).is_global for a in addresses):
        raise ValueError("Private, reserved or unresolved target blocked")


@dataclass
class Link:
    url: str
    text: str = ""


@dataclass
class Page:
    url: str
    status: int = 0
    final_url: str = ""
    content_type: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    title: str = ""
    description: str = ""
    h1: list[str] = field(default_factory=list)
    canonicals: list[str] = field(default_factory=list)
    hreflang: list[dict[str, str]] = field(default_factory=list)
    robots: str = ""
    language: str = ""
    viewport: str = ""
    viewport_count: int = 0
    meta_refresh: str = ""
    word_count: int = 0
    images_count: int = 0
    images_without_alt: list[str] = field(default_factory=list)
    empty_anchor_urls: list[str] = field(default_factory=list)
    mixed_content_urls: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    redirects: int = 0
    elapsed_ms: int = 0
    error: str = ""
    render_error: str = ""
    body_text: str = ""
    paragraphs: list[str] = field(default_factory=list)
    headings: list[dict[str, object]] = field(default_factory=list)
    elements: dict[str, int] = field(default_factory=dict)
    text_html_ratio: float = 0.0
    content: dict = field(default_factory=dict)
    structured_data: dict = field(default_factory=dict)


@dataclass
class Issue:
    code: str
    severity: str
    url: str
    message: str
    recommendation: str
    evidence: str = ""


@dataclass
class Audit:
    start_url: str
    pages: list[Page] = field(default_factory=list)
    external_status: dict[str, int] = field(default_factory=dict)


def extract_html(url: str, html: str, status: int = 200,
                 headers: dict[str, str] | None = None, redirects: int = 0,
                 elapsed_ms: int = 0) -> Page:
    from seo_fixer.foundation.structured_data import extract_jsonld
    schema_data = extract_jsonld(html)
    soup = BeautifulSoup(html, "html.parser")
    head_title = soup.find("title")
    meta_desc = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    robots_meta = [
        m.get("content", "") for m in soup.find_all("meta")
        if (m.get("name") or "").lower() in {"robots", "googlebot", "bingbot"}
    ]
    canonical_tags = [
        a for a in soup.find_all("link")
        if "canonical" in [token.lower() for token in a.get("rel", [])]
    ]
    lang_tags = []
    for a in soup.find_all("link"):
        if "alternate" in [token.lower() for token in a.get("rel", [])] and a.get("hreflang"):
            lang_tags.append({"lang": a.get("hreflang", ""), "href": a.get("href", "")})
    heading_texts = [h.get_text(" ", strip=True) for h in soup.find_all("h1")]
    structure = [
        {"level": int(tag.name[1]), "text": tag.get_text(" ", strip=True)[:200]}
        for tag in soup.find_all(re.compile(r"^h[1-6]$"))
    ]
    images = soup.find_all("img")
    links: list[Link] = []
    empty_anchors: list[str] = []
    for a in soup.find_all("a", href=True):
        try:
            href = normalize_url(a["href"], url)
        except ValueError:
            continue
        text = a.get_text(" ", strip=True) or (a.get("aria-label") or "").strip()
        if not text:
            text = " ".join((i.get("alt") or "") for i in a.find_all("img")).strip()
        links.append(Link(href, text))
        if not text:
            empty_anchors.append(href)
    missing_alt = [img.get("src", "") for img in images if not img.has_attr("alt")]
    mixed = []
    if urlsplit(url).scheme == "https":
        for tag in soup.find_all(src=True):
            if tag.get("src", "").lower().startswith("http://"):
                mixed.append(tag["src"])
    for tag in soup(["script", "style", "noscript", "footer", "nav", "aside", "form"]):
        tag.decompose()
    content_root = soup.find("main") or soup.find("article") or soup.body or soup
    paragraphs = [tag.get_text(" ", strip=True) for tag in content_root.find_all("p")]
    body_text = content_root.get_text(" ", strip=True)[:100_000]
    elements = {
        "paragraphs": len(paragraphs),
        "images": len(content_root.find_all("img")),
        "videos": len(content_root.find_all(["video", "iframe"])),
        "lists": len(content_root.find_all(["ul", "ol"])),
        "tables": len(content_root.find_all("table")),
    }
    ratio = len(body_text.encode("utf-8")) / max(1, len(html.encode("utf-8")))
    viewport_metas = soup.find_all("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    viewport = viewport_metas[0] if viewport_metas else None
    refresh = soup.find("meta", attrs={"http-equiv": re.compile(r"^refresh$", re.I)})
    meta_refresh = ""
    if refresh and refresh.get("content"):
        match = re.search(r"url\s*=\s*(.+)$", refresh.get("content", ""), re.I)
        if match:
            meta_refresh = match.group(1).strip().strip("'\"")
    normalized_headers = {k.lower(): v for k, v in (headers or {}).items()}
    header_robots = normalized_headers.get("x-robots-tag", "")
    return Page(
        url=url,
        status=status,
        final_url=url,
        content_type=normalized_headers.get("content-type", "text/html"),
        headers=normalized_headers,
        title=head_title.get_text(" ", strip=True) if head_title else "",
        description=(meta_desc.get("content", "") if meta_desc else "").strip(),
        h1=heading_texts,
        canonicals=[
            normalize_url(a["href"], url)
            for a in canonical_tags if a.get("href") and _valid_link(a["href"], url)
        ],
        hreflang=lang_tags,
        robots=",".join([*robots_meta, header_robots]).lower(),
        language=(soup.html.get("lang", "") if soup.html else "").strip(),
        viewport=viewport.get("content", "") if viewport else "",
        viewport_count=len(viewport_metas),
        meta_refresh=meta_refresh,
        word_count=len(body_text.split()),
        images_count=len(images),
        images_without_alt=missing_alt,
        empty_anchor_urls=empty_anchors,
        mixed_content_urls=mixed,
        links=links,
        redirects=redirects,
        elapsed_ms=elapsed_ms,
        body_text=body_text,
        paragraphs=paragraphs[:400],
        headings=structure,
        elements=elements,
        text_html_ratio=ratio,
        structured_data=schema_data,
    )


def _valid_link(value: str, base: str) -> bool:
    try:
        normalize_url(value, base)
        return True
    except ValueError:
        return False
