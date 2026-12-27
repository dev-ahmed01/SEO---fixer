"""Internal link graph, link-flow proxy, and explicitly sample-limited diagnostics."""
from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
import json
import re
from urllib.parse import urlsplit

from .core import Audit, Issue, same_host

PAGINATION = re.compile(r"(?:[?&](?:page|paged|p)=\d+|/page/\d+/?$)", re.I)


def url_section(url: str) -> str:
    path = urlsplit(url).path
    return (path.strip("/").split("/", 1)[0] if path.strip("/") else "home")[:50]


def link_graph(audit: Audit, iterations: int = 30, damping: float = .85) -> dict:
    """Compute a PageRank-like internal link proxy; not Google's PageRank or true link equity."""
    pages = {p.url: p for p in audit.pages}
    urls = sorted(pages)
    edges = set()
    external = Counter()
    for p in audit.pages:
        for link in p.links:
            if same_host(link.url, audit.start_url):
                if link.url in pages and link.url != p.url:
                    edges.add((p.url, link.url))
            else:
                host = urlsplit(link.url).hostname
                if host:
                    external[host] += 1
    incoming = Counter(dst for _, dst in edges)
    outgoing = Counter(src for src, _ in edges)
    neighbors = defaultdict(list)
    for src, dst in sorted(edges):
        neighbors[src].append(dst)
    n = len(urls)
    rank = {url: 1.0 / n for url in urls} if n else {}
    for _ in range(max(0, min(iterations, 100))):
        if not n:
            break
        dangling = sum(rank[u] for u in urls if not neighbors[u])
        new_rank = {u: (1 - damping) / n + damping * dangling / n for u in urls}
        for src, targets in neighbors.items():
            if not targets:
                continue
            flow = damping * rank[src] / len(targets)
            for dst in targets:
                new_rank[dst] += flow
        rank = new_rank
    nodes = []
    for url in urls:
        page = pages[url]
        nodes.append({
            "id": url, "section": url_section(url), "status": page.status,
            "incoming": incoming[url], "outgoing": outgoing[url],
            "link_flow": round(rank.get(url, 0), 7),
            "unlinked_in_sample": url != audit.start_url and incoming[url] == 0,
            "pagination_pattern": bool(PAGINATION.search(url)),
            "redirect_hops": page.redirects,
        })
    return {
        "start_url": audit.start_url, "nodes": nodes,
        "edges": [{"source": a, "target": b} for a, b in sorted(edges)],
        "external_domain_links": dict(external.most_common(100)),
        "disclaimer": (
            "Graph includes only visited URLs; unlinked_in_sample does not establish a true orphan. "
            "link_flow is a normalized graph centrality proxy, not Google's link equity."
        ),
    }


def graph_issues(audit: Audit, graph: dict, enabled: set[str] | None = None) -> list[Issue]:
    rules = {
        "unlinked_in_sample": ("low", "Check sitemap, analytics and navigation before concluding that this page is orphaned."),
        "deep_redirect_chain": ("medium", "Replace links with final destinations and reduce redirect hops."),
        "pagination_depth": ("low", "Review pagination navigation and indexable archives manually."),
        "excessive_pagination": ("low", "Review pagination depth, canonical tags and crawl budget after validating the full site."),
        "noindex_inlinked": ("medium", "Remove internal links to this noindex URL (or make it indexable) so link flow is not wasted."),
    }
    result = []
    paginated = [n for n in graph["nodes"] if n["pagination_pattern"]]
    excessive_sample = len(paginated) >= 20
    # A URL is treated as noindex if any crawled observation of it carries the
    # directive; the robots string is already lower-cased in core.extract_html.
    noindex_urls = {
        p.url for p in audit.pages if "noindex" in p.robots
    } | {
        p.final_url for p in audit.pages if p.final_url and "noindex" in p.robots
    }
    for node in graph["nodes"]:
        signals = []
        if node["unlinked_in_sample"] and node["status"] == 200:
            signals.append(("unlinked_in_sample", "No inbound links within sampled crawled pages."))
        if node["id"] in noindex_urls and node["incoming"] > 0 and node["status"] == 200:
            signals.append(("noindex_inlinked",
                            f"Noindex page receives {node['incoming']} internal link(s) in the crawl sample."))
        if node["redirect_hops"] >= 3:
            signals.append(("deep_redirect_chain", f"{node['redirect_hops']} redirect hops observed."))
        if node["pagination_pattern"] and node["outgoing"] == 0:
            signals.append(("pagination_depth", "Pagination-like URL has no crawled outgoing links."))
        if excessive_sample and node["pagination_pattern"] and node["status"] == 200:
            signals.append(("excessive_pagination", f"{len(paginated)} pagination-like URLs in this crawl sample."))
        for code, message in signals:
            if enabled is not None and code not in enabled:
                continue
            severity, fix = rules[code]
            result.append(Issue(code, severity, node["id"], message, fix))
    return result


def export_graph(graph: dict, directory, max_nodes: int = 800) -> None:
    from pathlib import Path
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")
    # D3 is CDN-loaded by the local visualization; no arbitrary site HTML is injected.
    nodes = graph["nodes"][:max_nodes]
    included = {n["id"] for n in nodes}
    subset = {"nodes": nodes, "edges": [
        e for e in graph["edges"] if e["source"] in included and e["target"] in included
    ]}
    payload = json.dumps(subset, ensure_ascii=False).replace("<", "\\u003c")
    title = escape(graph["start_url"])
    document = """<!doctype html><html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>SEO Fixer · Link map</title>
<style>body{font:14px system-ui;background:#10151f;color:#e6ebf3;margin:0}
header{padding:15px 22px;border-bottom:1px solid #273447}h1{font-size:18px;margin:0}
p{color:#a1aab8;margin:8px 0}#map{height:82vh;width:100%}
.node{cursor:pointer}a{color:#a5c8ff}.panel{padding:0 22px}</style></head>
<body><header><h1>Internal link map</h1><p>""" + title + """ · Sample only; node size approximates normalized link flow.</p></header>
<div class="panel"><p id="selected">Click a node to inspect its URL. Drag and zoom to navigate.</p></div>
<svg id="map" role="img" aria-label="Interactive graph of crawled pages"></svg>
<script id="graph-data" type="application/json">""" + payload + """</script>
<script src="https://cdn.jsdelivr.net/npm/d3@7/dist/d3.min.js"></script>
<script>
if (window.d3) {
const data=JSON.parse(document.getElementById("graph-data").textContent);
const svg=d3.select("#map"), width=window.innerWidth,height=window.innerHeight*.8;
svg.attr("viewBox",[0,0,width,height]);
const layer=svg.append("g");svg.call(d3.zoom().on("zoom",ev=>layer.attr("transform",ev.transform)));
const color=d3.scaleOrdinal(d3.schemeTableau10);
const sim=d3.forceSimulation(data.nodes).force("link",d3.forceLink(data.edges).id(d=>d.id).distance(90))
.force("charge",d3.forceManyBody().strength(-120)).force("center",d3.forceCenter(width/2,height/2));
const links=layer.append("g").attr("stroke","#60708b").attr("stroke-opacity",.4)
.selectAll("line").data(data.edges).join("line");
const circles=layer.append("g").selectAll("circle").data(data.nodes).join("circle")
.attr("class","node").attr("r",d=>4+Math.sqrt(Math.max(0,d.link_flow))*24)
.attr("fill",d=>color(d.section)).attr("stroke","#e6edf5").attr("stroke-width",.6)
.call(d3.drag().on("start",(ev,d)=>{if(!ev.active)sim.alphaTarget(.3).restart();d.fx=d.x;d.fy=d.y;})
.on("drag",(ev,d)=>{d.fx=ev.x;d.fy=ev.y;}).on("end",(ev,d)=>{if(!ev.active)sim.alphaTarget(0);d.fx=null;d.fy=null;}))
.on("click",(ev,d)=>{document.getElementById("selected").textContent=
d.id+" · inbound: "+d.incoming+" · outgoing: "+d.outgoing+" · link-flow proxy: "+d.link_flow;});
circles.append("title").text(d=>d.id);
sim.on("tick",()=>{links.attr("x1",d=>d.source.x).attr("y1",d=>d.source.y)
.attr("x2",d=>d.target.x).attr("y2",d=>d.target.y);
circles.attr("cx",d=>d.x).attr("cy",d=>d.y);});
} else {document.getElementById("selected").textContent="D3 could not load. graph.json remains available.";}
</script></body></html>"""
    (dest / "graph.html").write_text(document, encoding="utf-8")
