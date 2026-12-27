"""Deterministic synthetic ground-truth corpus for the evaluation harness.

Each template builds one :class:`GroundTruthSite` whose pages are authored so that a
known set of evaluable detector codes *should* fire. Labels come from the documented
detector intent (thresholds and remediation in :data:`seo_fixer.detectors.RULES`),
independently of the current implementation, so agreement measured by the harness is
a real signal. :func:`build_corpus` expands the templates across synthetic industries
to reach the requested site count with a fixed seed, keeping labels correct because
each clone is structurally identical to its template.

These are synthetic fixtures, not crawled real sites: they exercise detector logic
deterministically but cannot represent the full variety of the live web.
"""
from __future__ import annotations

import random

from seo_fixer.foundation.core import Page
from seo_fixer.quality.evaluation import GroundTruthPage as GP
from seo_fixer.quality.evaluation import GroundTruthSite as Site

INDUSTRIES = [
    "coworking", "bakery", "lawfirm", "clinic", "saas", "bookstore",
    "gym", "hotel", "agency", "nonprofit", "studio", "outfitter",
]

VIEWPORT = '<meta name="viewport" content="width=device-width, initial-scale=1">'

_WORD_BANK = (
    "team guide members booking pricing events community space service support hours "
    "access parking meeting rooms desks coffee studio welcome local friendly quiet "
    "flexible monthly weekly morning evening weekend project launch workshop session "
    "lounge kitchen printer network calendar reserve tour visit question answer plan"
).split()


def _sentence(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(_WORD_BANK) for _ in range(n)).capitalize() + "."


def _paragraph(seed: str, sentences: int = 5, lo: int = 9, hi: int = 15) -> str:
    rng = random.Random(seed)
    return " ".join(_sentence(rng, rng.randint(lo, hi)) for _ in range(sentences))


def _body(seed: str, paragraphs: int = 3, *, h2: bool = True, h1: str = "Welcome to our page") -> str:
    parts = [f"<h1>{h1}</h1>"]
    if h2:
        parts.append("<h2>About this page</h2>")
    for i in range(paragraphs):
        parts.append(f"<p>{_paragraph(f'{seed}:{i}', sentences=5)}</p>")
    return "\n".join(parts)


def _head(url: str, title: str, desc: str, *, canonical: str | None = "self",
          lang: str | None = "en", viewport: bool = True, robots: str | None = None,
          extra: str = "") -> str:
    tags = ['<meta charset="utf-8">']
    if viewport:
        tags.append(VIEWPORT)
    if title is not None:
        tags.append(f"<title>{title}</title>")
    if desc is not None:
        tags.append(f'<meta name="description" content="{desc}">')
    if robots is not None:
        tags.append(f'<meta name="robots" content="{robots}">')
    if canonical == "self":
        tags.append(f'<link rel="canonical" href="{url}">')
    elif canonical:
        tags.append(canonical)
    tags.append(extra)
    lang_attr = f' lang="{lang}"' if lang else ""
    return f'<!doctype html><html{lang_attr}><head>' + "".join(tags) + "</head>"


def _nav(urls_labels: list[tuple[str, str]]) -> str:
    links = "".join(f'<a href="{u}">{t}</a>' for u, t in urls_labels)
    return f"<nav>{links}</nav>"


def _page(url, title, desc, body, *, nav="", **head_kw) -> str:
    return _head(url, title, desc, **head_kw) + f"<body>{nav}<main>{body}</main></body></html>"


# Clean title/description generators within valid ranges (title 30-60, desc 70-160).
def _title(topic: str, idx: int) -> str:
    base = f"{topic.title()} services and resources for new members {idx}"
    return base[:58]


def _desc(topic: str, idx: int) -> str:
    base = (f"Learn about {topic} options, booking, pricing and community events for "
            f"members and visitors in location number {idx} today and this season.")
    return base[:155]


def _host(slug: str, idx: int) -> str:
    return f"https://{slug}-{idx:03d}.example"


#: Baseline response headers a well-configured HTTPS host returns. Injected onto the
#: start page of every site except those authoring their own (the security scenario),
#: so the host-level security detectors stay quiet unless a site opts out.
SECURE_HEADERS = {
    "strict-transport-security": "max-age=63072000; includeSubDomains",
    "x-content-type-options": "nosniff",
    "content-security-policy": "default-src 'self'",
}


# --------------------------------------------------------------------------- #
# Scenario templates. Each returns a fully labeled GroundTruthSite.
# --------------------------------------------------------------------------- #

def clean_site(idx: int, industry: str) -> Site:
    """Fully clean multi-page site: a strong false-positive probe (expects nothing)."""
    host = _host("clean-" + industry, idx)
    urls = [host + "/", host + "/about", host + "/services"]
    labels = [(urls[0], "Home"), (urls[1], "About"), (urls[2], "Services")]
    nav = _nav(labels)
    pages = []
    for i, url in enumerate(urls):
        topic = f"{industry} {['home','about','service'][i]}"
        pages.append(GP(
            url=url,
            html=_page(url, _title(topic, idx * 10 + i), _desc(topic, idx * 10 + i),
                       _body(f"clean:{idx}:{i}", paragraphs=3, h1=f"{topic.title()} overview"),
                       nav=nav),
            clean=True,
        ))
    return Site("clean-" + industry, industry, urls[0], pages,
                notes="All pages well-formed; any firing is a false positive.")


def title_meta_site(idx: int, industry: str) -> Site:
    host = _host("titlemeta-" + industry, idx)
    urls = [host + "/", host + "/short", host + "/long"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Short"), (urls[2], "Long")])
    # Home: missing title and description entirely.
    home = _head(urls[0], None, None, canonical="self") + \
        f"<body>{nav}<main>{_body('tm:miss:'+str(idx), 3)}</main></body></html>"
    short = _page(urls[1], "Short title", "Too short.",
                  _body("tm:short:" + str(idx), 3), nav=nav)
    long_title = "An extremely long and overly verbose page title that keeps going well beyond sixty characters"
    long_desc = ("This meta description is deliberately far too long and rambling so that it clearly "
                 "exceeds the recommended upper bound of one hundred and sixty characters for descriptions overall indeed.")
    long = _page(urls[2], long_title, long_desc, _body("tm:long:" + str(idx), 3), nav=nav)
    return Site("titlemeta-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, expected={"missing_title", "missing_description"}),
        GP(url=urls[1], html=short, expected={"short_title", "short_description"}),
        GP(url=urls[2], html=long, expected={"long_title", "long_description"}),
    ])


def headings_site(idx: int, industry: str) -> Site:
    host = _host("headings-" + industry, idx)
    urls = [host + "/", host + "/multi", host + "/jump", host + "/noh2"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Multi"), (urls[2], "Jump"), (urls[3], "Long")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    # Home: no H1 at all.
    home_body = "<h2>Section</h2>" + "".join(
        f"<p>{_paragraph(f'h:home:{idx}:{i}')}</p>" for i in range(3))
    home = _page(urls[0], t("home"), d("home"), home_body, nav=nav)
    # Multiple H1.
    multi_body = "<h1>First heading</h1><h1>Second heading</h1>" + "".join(
        f"<p>{_paragraph(f'h:multi:{idx}:{i}')}</p>" for i in range(3))
    multi = _page(urls[1], t("multi"), d("multi"), multi_body, nav=nav)
    # Heading level jump h1 -> h4.
    jump_body = "<h1>Primary heading</h1><h4>Skipped to level four</h4>" + "".join(
        f"<p>{_paragraph(f'h:jump:{idx}:{i}')}</p>" for i in range(3))
    jump = _page(urls[2], t("jump"), d("jump"), jump_body, nav=nav)
    # Long page (>=300 words) with no H2 -> sparse_subheadings.
    long_body = "<h1>Detailed article</h1>" + "".join(
        f"<p>{_paragraph(f'h:long:{idx}:{i}', sentences=8)}</p>" for i in range(6))
    noh2 = _page(urls[3], t("article"), d("article"), long_body, nav=nav)
    return Site("headings-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, expected={"missing_h1"}),
        GP(url=urls[1], html=multi, expected={"multiple_h1"}),
        GP(url=urls[2], html=jump, expected={"heading_level_jump"}),
        GP(url=urls[3], html=noh2, expected={"sparse_subheadings"}),
    ])


def canonical_site(idx: int, industry: str) -> Site:
    host = _host("canonical-" + industry, idx)
    urls = [host + "/", host + "/missing", host + "/multi", host + "/external", host + "/nonself"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Missing"), (urls[2], "Multi"),
                (urls[3], "External"), (urls[4], "Nonself")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"can:home:{idx}", 3), nav=nav)
    missing = _page(urls[1], t("missing"), d("missing"), _body(f"can:miss:{idx}", 3),
                    nav=nav, canonical=None)
    multi = _page(urls[2], t("multi"), d("multi"), _body(f"can:multi:{idx}", 3), nav=nav,
                  canonical=f'<link rel="canonical" href="{urls[2]}"><link rel="canonical" href="{urls[0]}">')
    external = _page(urls[3], t("external"), d("external"), _body(f"can:ext:{idx}", 3), nav=nav,
                     canonical='<link rel="canonical" href="https://other-site.example/page">')
    nonself = _page(urls[4], t("nonself"), d("nonself"), _body(f"can:self:{idx}", 3), nav=nav,
                    canonical=f'<link rel="canonical" href="{urls[0]}">')
    return Site("canonical-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=missing, expected={"missing_canonical"}),
        GP(url=urls[2], html=multi, expected={"multiple_canonicals", "nonself_canonical"}),
        GP(url=urls[3], html=external, expected={"external_canonical"}),
        GP(url=urls[4], html=nonself, expected={"nonself_canonical"}),
    ])


def indexability_site(idx: int, industry: str) -> Site:
    host = _host("index-" + industry, idx)
    urls = [host + "/", host + "/noindex", host + "/nofollow", host + "/nolang", host + "/noviewport"]
    nav = _nav([(urls[0], "Home"), (urls[1], "NoIndex"), (urls[2], "NoFollow"),
                (urls[3], "NoLang"), (urls[4], "NoViewport")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"ix:home:{idx}", 3), nav=nav)
    noindex = _page(urls[1], t("noindex"), d("noindex"), _body(f"ix:ni:{idx}", 3),
                    nav=nav, robots="noindex")
    nofollow = _page(urls[2], t("nofollow"), d("nofollow"), _body(f"ix:nf:{idx}", 3),
                     nav=nav, robots="nofollow")
    nolang = _page(urls[3], t("nolang"), d("nolang"), _body(f"ix:nl:{idx}", 3),
                   nav=nav, lang=None)
    noviewport = _page(urls[4], t("noviewport"), d("noviewport"), _body(f"ix:nv:{idx}", 3),
                       nav=nav, viewport=False)
    return Site("index-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=noindex, expected={"noindex"}),
        GP(url=urls[2], html=nofollow, expected={"nofollow"}),
        GP(url=urls[3], html=nolang, expected={"missing_html_lang"}),
        GP(url=urls[4], html=noviewport, expected={"missing_viewport"}),
    ])


def media_access_site(idx: int, industry: str) -> Site:
    host = _host("media-" + industry, idx)
    urls = [host + "/", host + "/noalt", host + "/emptyanchor", host + "/mixed", host + "/hreflang"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Alt"), (urls[2], "Anchor"),
                (urls[3], "Mixed"), (urls[4], "Hreflang")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"md:home:{idx}", 3), nav=nav)
    noalt = _page(urls[1], t("alt"), d("alt"),
                  '<img src="/photo.jpg"><img src="/logo.png">' + _body(f"md:alt:{idx}", 3), nav=nav)
    emptyanchor = _page(urls[2], t("anchor"), d("anchor"),
                        f'<a href="{urls[0]}"></a>' + _body(f"md:anchor:{idx}", 3), nav=nav)
    mixed = _page(urls[3], t("mixed"), d("mixed"),
                  '<img src="http://cdn.insecure.example/x.jpg" alt="logo">' + _body(f"md:mixed:{idx}", 3), nav=nav)
    hreflang = _page(urls[4], t("hreflang"), d("hreflang"), _body(f"md:hl:{idx}", 3), nav=nav,
                     extra='<link rel="alternate" hreflang="fr">')
    return Site("media-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=noalt, expected={"images_missing_alt"}),
        GP(url=urls[2], html=emptyanchor, expected={"empty_anchor"}),
        GP(url=urls[3], html=mixed, expected={"mixed_content"}),
        GP(url=urls[4], html=hreflang, expected={"hreflang_missing_href"}),
    ])


def content_site(idx: int, industry: str) -> Site:
    host = _host("content-" + industry, idx)
    urls = [host + "/", host + "/thin", host + "/longpara", host + "/dup-a", host + "/dup-b"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Thin"), (urls[2], "Long"),
                (urls[3], "A"), (urls[4], "B")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"ct:home:{idx}", 3), nav=nav)
    thin = _page(urls[1], t("thin"), d("thin"),
                 "<h1>Short page</h1><p>Very little content here on purpose indeed.</p>", nav=nav)
    big_para = _paragraph(f"ct:lp:{idx}", sentences=22, lo=10, hi=12)
    longpara = _page(urls[2], t("long"), d("long"),
                     f"<h1>Dense section</h1><h2>Detail</h2><p>{big_para}</p>", nav=nav)
    shared = _body(f"ct:dup:{idx}", 3, h1="Shared content block")
    dup_a = _page(urls[3], t("dupa"), d("dupa"), shared, nav=nav)
    dup_b = _page(urls[4], t("dupb"), d("dupb"), shared, nav=nav)
    return Site("content-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=thin, expected={"thin_content"}),
        GP(url=urls[2], html=longpara, expected={"long_paragraphs"}),
        GP(url=urls[3], html=dup_a, expected={"identical_body", "repeated_boilerplate"}),
        GP(url=urls[4], html=dup_b, expected={"identical_body", "repeated_boilerplate"}),
    ])


def duplicates_site(idx: int, industry: str) -> Site:
    host = _host("dupes-" + industry, idx)
    urls = [host + "/t1", host + "/t2", host + "/d1", host + "/d2"]
    nav = _nav([(urls[0], "T1"), (urls[1], "T2"), (urls[2], "D1"), (urls[3], "D2")])
    shared_title = _title(industry + " shared", idx)
    shared_desc = _desc(industry + " shared", idx)
    t1 = _page(urls[0], shared_title, _desc(industry + " one", idx), _body(f"du:t1:{idx}", 3), nav=nav)
    t2 = _page(urls[1], shared_title, _desc(industry + " two", idx), _body(f"du:t2:{idx}", 3), nav=nav)
    d1 = _page(urls[2], _title(industry + " three", idx), shared_desc, _body(f"du:d1:{idx}", 3), nav=nav)
    d2 = _page(urls[3], _title(industry + " four", idx), shared_desc, _body(f"du:d2:{idx}", 3), nav=nav)
    return Site("dupes-" + industry, industry, urls[0], [
        GP(url=urls[0], html=t1, expected={"duplicate_title"}),
        GP(url=urls[1], html=t2, expected={"duplicate_title"}),
        GP(url=urls[2], html=d1, expected={"duplicate_description"}),
        GP(url=urls[3], html=d2, expected={"duplicate_description"}),
    ])


def keyword_site(idx: int, industry: str) -> Site:
    host = _host("keyword-" + industry, idx)
    urls = [host + "/", host + "/optimized", host + "/missing", host + "/stuffed"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Optimized"), (urls[2], "Missing"), (urls[3], "Stuffed")])
    kw = "blue widget"
    stuff_kw = "chrome gadget"
    home = _page(urls[0], _title(industry + " home", idx), _desc(industry + " home", idx),
                 _body(f"kw:home:{idx}", 3), nav=nav)
    opt_body = (f"<h1>The blue widget buyer guide</h1><h2>Choosing a blue widget</h2>"
                f"<p>{_paragraph(f'kw:opt:{idx}')} We review the blue widget carefully.</p>"
                f"<p>{_paragraph(f'kw:opt2:{idx}')}</p><p>{_paragraph(f'kw:opt3:{idx}')}</p>")
    optimized = _page(urls[1], "The blue widget buyer guide for new shoppers",
                      _desc(industry + " blue widget", idx), opt_body, nav=nav)
    missing = _page(urls[2], _title(industry + " alternatives", idx),
                    _desc(industry + " alternatives", idx), _body(f"kw:miss:{idx}", 3), nav=nav)
    # Two short paragraphs keep every paragraph under the 180-word long_paragraphs
    # threshold while total words stay >=150 (no thin_content) and keyword density
    # stays high (>=5% with >=5 occurrences) so only keyword_stuffing fires.
    stuff_chunk = " ".join([stuff_kw] * 8)  # 8 occurrences
    stuffed_p1 = stuff_chunk + ". " + _paragraph(f"kw:stuff:{idx}", sentences=6, lo=11, hi=15)
    stuffed_p2 = _paragraph(f"kw:stuff2:{idx}", sentences=6, lo=11, hi=15)
    stuffed_body = (f"<h1>Chrome gadget reviews and the best chrome gadget picks</h1>"
                    f"<h2>Chrome gadget guide</h2><p>{stuffed_p1}</p><p>{stuffed_p2}</p>")
    stuffed = _page(urls[3], "Chrome gadget reviews and buying guide online store",
                    _desc(industry + " chrome gadget", idx), stuffed_body, nav=nav)
    return Site("keyword-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=optimized, keywords=[kw], expected={"target_keyword_overlap"}),
        GP(url=urls[2], html=missing, keywords=[kw],
           expected={"keyword_missing_title", "keyword_missing_h1",
                     "keyword_absent_body", "target_keyword_overlap"}),
        GP(url=urls[3], html=stuffed, keywords=[stuff_kw], expected={"keyword_stuffing"}),
    ])


def jsonld_site(idx: int, industry: str) -> Site:
    host = _host("jsonld-" + industry, idx)
    urls = [host + "/", host + "/malformed", host + "/invalidroot",
            host + "/nocontext", host + "/notype", host + "/badcontext", host + "/oversized"]
    nav = _nav([(u, u.rsplit("/", 1)[-1] or "Home") for u in urls])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)

    def with_jsonld(url, name, payload):
        extra = f'<script type="application/ld+json">{payload}</script>'
        return _page(url, t(name), d(name), _body(f"jl:{name}:{idx}", 3), nav=nav, extra=extra)

    valid = '{"@context":"https://schema.org","@type":"Organization","name":"Example"}'
    home = with_jsonld(urls[0], "home", valid)
    malformed = with_jsonld(urls[1], "malformed", '{"@context":"https://schema.org", "@type": ')
    invalidroot = with_jsonld(urls[2], "invalidroot", '"just a string"')
    nocontext = with_jsonld(urls[3], "nocontext", '{"@type":"Article","headline":"No context here"}')
    notype = with_jsonld(urls[4], "notype", '{"@context":"https://schema.org","name":"Typeless item"}')
    badcontext = with_jsonld(urls[5], "badcontext", '{"@context":"https://example.org/custom","@type":"Thing","name":"X"}')
    # A JSON-LD block beyond the 150 KB safety limit -> jsonld_oversized.
    huge = '{"@context":"https://schema.org","@type":"Article","articleBody":"' + ("x" * 160_000) + '"}'
    oversized = with_jsonld(urls[6], "oversized", huge)
    return Site("jsonld-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=malformed, expected={"jsonld_malformed"}),
        GP(url=urls[2], html=invalidroot, expected={"jsonld_invalid_root"}),
        GP(url=urls[3], html=nocontext, expected={"jsonld_missing_context"}),
        GP(url=urls[4], html=notype, expected={"jsonld_missing_type"}),
        GP(url=urls[5], html=badcontext, expected={"jsonld_unrecognized_context"}),
        GP(url=urls[6], html=oversized, expected={"jsonld_oversized"}),
    ])


def status_site(idx: int, industry: str) -> Site:
    host = _host("status-" + industry, idx)
    home_url = host + "/"
    err_url = host + "/gone"
    red_url = host + "/moved"
    other_url = host + "/created"
    fetch_url = host + "/timeout"
    robots_url = host + "/private"
    render_url = host + "/spa"
    nav = _nav([(home_url, "Home"), (red_url, "Moved"),
                (other_url, "Created"), (render_url, "App")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    # Only the home page links to the 404 page -> broken_internal_link on home alone.
    home_body = f'<a href="{err_url}">Removed listing</a>' + _body(f"st:home:{idx}", 3)
    home = _page(home_url, t("home"), d("home"), home_body, nav=nav)
    redirected = _page(red_url, t("moved"), d("moved"), _body(f"st:red:{idx}", 3), nav=nav)
    created = _page(other_url, t("created"), d("created"), _body(f"st:new:{idx}", 3), nav=nav)
    rendered = _page(render_url, t("app"), d("app"), _body(f"st:spa:{idx}", 3), nav=nav)
    return Site("status-" + industry, industry, home_url, [
        GP(url=home_url, html=home, expected={"broken_internal_link"}),
        GP(url=err_url, page=Page(url=err_url, status=404, final_url=err_url,
                                  content_type="text/html"),
           expected={"http_error"}),
        GP(url=red_url, html=redirected, redirects=1, expected={"redirected"}),
        GP(url=other_url, html=created, status=201, expected={"unexpected_status"}),
        GP(url=fetch_url, page=Page(url=fetch_url, status=0, final_url=fetch_url,
                                    content_type="", error="connect timeout"),
           expected={"fetch_failed"}),
        GP(url=robots_url, page=Page(url=robots_url, status=0, final_url=robots_url,
                                     content_type="", error="blocked_by_robots"),
           expected={"robots_blocked"}),
        GP(url=render_url, html=rendered, render_error="page.goto timeout",
           expected={"render_failed"}),
    ])


def graph_site(idx: int, industry: str) -> Site:
    host = _host("graph-" + industry, idx)
    home_url = host + "/"
    orphan_url = host + "/orphan"
    page2_url = host + "/page/2/"
    deep_url = host + "/deep"
    # Home links to page2 and deep, but NOT orphan.
    nav = _nav([(home_url, "Home"), (page2_url, "Page 2"), (deep_url, "Deep")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(home_url, t("home"), d("home"), _body(f"gr:home:{idx}", 3), nav=nav)
    # Orphan: 200, clean, but no inbound links -> unlinked_in_sample. Links out to home.
    orphan_nav = _nav([(home_url, "Home")])
    orphan = _page(orphan_url, t("orphan"), d("orphan"), _body(f"gr:orph:{idx}", 3), nav=orphan_nav)
    # Pagination page with no outgoing internal links -> pagination_depth.
    page2 = _page(page2_url, t("archive"), d("archive"), _body(f"gr:p2:{idx}", 3))
    # Deep redirect chain: 3 hops -> redirected + deep_redirect_chain.
    deep = _page(deep_url, t("deep"), d("deep"), _body(f"gr:deep:{idx}", 3), nav=nav)
    return Site("graph-" + industry, industry, home_url, [
        GP(url=home_url, html=home, clean=True),
        GP(url=orphan_url, html=orphan, expected={"unlinked_in_sample"}),
        GP(url=page2_url, html=page2, expected={"pagination_depth"}),
        GP(url=deep_url, html=deep, redirects=3,
           expected={"redirected", "deep_redirect_chain"}),
    ])


def pagination_site(idx: int, industry: str) -> Site:
    """>=20 pagination-like pages in one sample -> excessive_pagination on each."""
    host = _host("archive-" + industry, idx)
    home_url = host + "/"
    count = 22
    page_urls = [f"{host}/page/{n}/" for n in range(1, count + 1)]
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    pages = [GP(url=home_url,
                html=_page(home_url, t("home"), d("home"), _body(f"pg:home:{idx}", 3),
                           nav=_nav([(page_urls[0], "Page 1")])),
                clean=True)]
    for n, url in enumerate(page_urls, 1):
        nxt = page_urls[n] if n < count else home_url
        body = _body(f"pg:{idx}:{n}", 3)
        html = _page(url, t(f"page {n}"), d(f"page {n}"), body, nav=_nav([(nxt, "Next")]))
        pages.append(GP(url=url, html=html, expected={"excessive_pagination"}))
    return Site("archive-" + industry, industry, home_url, pages,
                notes="Each paginated page links to the next, isolating excessive_pagination.")


def soft_meta_viewport_site(idx: int, industry: str) -> Site:
    host = _host("rendering-" + industry, idx)
    urls = [host + "/", host + "/gone", host + "/refresh", host + "/dualviewport"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Gone"), (urls[2], "Refresh"), (urls[3], "View")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"rn:home:{idx}", 3), nav=nav)
    # Soft 404: 200 OK but the title reads like a not-found page.
    gone = _page(urls[1], "404 error: the requested page was not found here",
                 d("gone"), _body(f"rn:gone:{idx}", 3), nav=nav)
    refresh = _page(urls[2], t("refresh"), d("refresh"), _body(f"rn:ref:{idx}", 3), nav=nav,
                    extra='<meta http-equiv="refresh" content="0; url=/home">')
    dual = _page(urls[3], t("view"), d("view"), _body(f"rn:dv:{idx}", 3), nav=nav,
                 extra='<meta name="viewport" content="width=1024">')
    return Site("rendering-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=gone, expected={"soft_404"}),
        GP(url=urls[2], html=refresh, expected={"meta_refresh_redirect"}),
        GP(url=urls[3], html=dual, expected={"multiple_viewport"}),
    ])


def hreflang_site(idx: int, industry: str) -> Site:
    host = _host("hreflang-" + industry, idx)
    urls = [host + "/", host + "/invalid", host + "/nodefault", host + "/a", host + "/b"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Invalid"), (urls[2], "NoDefault"),
                (urls[3], "A"), (urls[4], "B")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"hl:home:{idx}", 3), nav=nav)
    # Invalid code, but an x-default is present and targets are uncrawled (no other flag).
    invalid = _page(urls[1], t("invalid"), d("invalid"), _body(f"hl:inv:{idx}", 3), nav=nav,
                    extra='<link rel="alternate" hreflang="english" href="https://alt.example/en">'
                          '<link rel="alternate" hreflang="x-default" href="https://alt.example/">')
    # Two valid alternates, no x-default, targets uncrawled.
    nodefault = _page(urls[2], t("nodefault"), d("nodefault"), _body(f"hl:nd:{idx}", 3), nav=nav,
                      extra='<link rel="alternate" hreflang="en" href="https://alt.example/en">'
                            '<link rel="alternate" hreflang="fr" href="https://alt.example/fr">')
    # /a declares an alternate to crawled /b, which does not link back -> no_return_tag.
    page_a = _page(urls[3], t("a"), d("a"), _body(f"hl:a:{idx}", 3), nav=nav,
                   extra=f'<link rel="alternate" hreflang="en" href="{urls[3]}">'
                         f'<link rel="alternate" hreflang="fr" href="{urls[4]}">'
                         f'<link rel="alternate" hreflang="x-default" href="{urls[3]}">')
    page_b = _page(urls[4], t("b"), d("b"), _body(f"hl:b:{idx}", 3), nav=nav)
    return Site("hreflang-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=invalid, expected={"hreflang_invalid_code"}),
        GP(url=urls[2], html=nodefault, expected={"hreflang_missing_x_default"}),
        GP(url=urls[3], html=page_a, expected={"hreflang_no_return_tag"}),
        GP(url=urls[4], html=page_b, clean=True),
    ])


def trailing_slash_site(idx: int, industry: str) -> Site:
    host = _host("slash-" + industry, idx)
    urls = [host + "/", host + "/guide", host + "/guide/"]
    nav = _nav([(urls[0], "Home"), (urls[1], "Guide"), (urls[2], "Guide slash")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"sl:home:{idx}", 3), nav=nav)
    # Same path with and without a trailing slash, distinct content to isolate the code.
    guide = _page(urls[1], t("guide one"), d("guide one"), _body(f"sl:g1:{idx}", 3), nav=nav)
    guide_slash = _page(urls[2], t("guide two"), d("guide two"), _body(f"sl:g2:{idx}", 4), nav=nav)
    return Site("slash-" + industry, industry, urls[0], [
        GP(url=urls[0], html=home, clean=True),
        GP(url=urls[1], html=guide, expected={"trailing_slash_inconsistency"}),
        GP(url=urls[2], html=guide_slash, expected={"trailing_slash_inconsistency"}),
    ])


def security_site(idx: int, industry: str) -> Site:
    host = _host("security-" + industry, idx)
    http_url = "http://" + host.split("://", 1)[1] + "/insecure"
    urls = [host + "/", http_url]
    nav = _nav([(urls[0], "Home"), (urls[1], "Legacy")])
    t = lambda s: _title(industry + " " + s, idx)
    d = lambda s: _desc(industry + " " + s, idx)
    home = _page(urls[0], t("home"), d("home"), _body(f"sec:home:{idx}", 3), nav=nav)
    legacy = _page(urls[1], t("legacy"), d("legacy"), _body(f"sec:http:{idx}", 3), nav=nav)
    return Site("security-" + industry, industry, urls[0], [
        # HTTPS home served without HSTS or baseline security headers (headers={}
        # opts out of the default-secure injection).
        GP(url=urls[0], html=home, headers={},
           expected={"missing_hsts", "missing_security_headers"}),
        # A reachable HTTP URL that returns 200 without redirecting to HTTPS.
        GP(url=urls[1], html=legacy, expected={"http_not_redirected_to_https"}),
    ])


# Weighted template roster. Pagination is heavy (22 pages/site), so it is used sparingly.
TEMPLATES = [
    clean_site, title_meta_site, headings_site, canonical_site, indexability_site,
    media_access_site, content_site, duplicates_site, keyword_site, jsonld_site,
    status_site, graph_site, soft_meta_viewport_site, hreflang_site, trailing_slash_site,
    security_site,
]


def _apply_default_security(sites: list[Site]) -> list[Site]:
    """Give each site's start page baseline secure headers unless it authored its own.

    Host-level security headers are the same across a host, so the corpus models them
    once on the start page; a site opts out by setting its home ``headers`` explicitly.
    """
    for site in sites:
        if site.pages and site.pages[0].headers is None:
            site.pages[0].headers = dict(SECURE_HEADERS)
    return sites


def base_sites() -> list[Site]:
    """One instance of every distinct template plus one pagination site (for tests)."""
    sites = [tmpl(0, INDUSTRIES[i % len(INDUSTRIES)]) for i, tmpl in enumerate(TEMPLATES)]
    sites.append(pagination_site(0, "bookstore"))
    return _apply_default_security(sites)


def build_corpus(count: int = 100, seed: int = 20251227) -> list[Site]:
    """Deterministically expand the templates across industries to ``count`` sites."""
    rng = random.Random(seed)
    sites: list[Site] = []
    # Guarantee each template appears at least once up front.
    for i, tmpl in enumerate(TEMPLATES):
        sites.append(tmpl(i, INDUSTRIES[i % len(INDUSTRIES)]))
    # One pagination site per corpus (expensive), unless count is tiny.
    if count > len(sites):
        sites.append(pagination_site(0, "outfitter"))
    i = len(sites)
    while len(sites) < count:
        tmpl = TEMPLATES[rng.randrange(len(TEMPLATES))]
        sites.append(tmpl(i, INDUSTRIES[i % len(INDUSTRIES)]))
        i += 1
    return _apply_default_security(sites[:count])
