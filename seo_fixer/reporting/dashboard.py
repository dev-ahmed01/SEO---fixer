"""Local, read-only Streamlit report browser. Run via seo-fixer dashboard."""
from __future__ import annotations

import json
import os
from pathlib import Path


def main() -> None:
    try:
        import streamlit as st
        import pandas as pd
    except ImportError as exc:
        raise RuntimeError("Install dashboard support: pip install 'seo-fixer[dashboard]'") from exc

    st.set_page_config(page_title="SEO Fixer Analytics", page_icon="🔎", layout="wide")
    st.title("SEO Fixer")
    st.caption("Technical, content, performance & mobile audits · Local read-only dashboard")
    base = Path(os.environ.get("SEO_FIXER_REPORT_DIR", "reports")).resolve()
    candidates = sorted(base.rglob("summary.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:150] if base.is_dir() else []
    if not candidates:
        st.info(f"No audit reports under {base}. Run seo-fixer crawl with --output first.")
        return
    labels = {str(p.parent.relative_to(base)): p for p in candidates}
    selected = st.sidebar.selectbox("Audit snapshot", list(labels))
    path = labels[selected]
    summary = json.loads(path.read_text(encoding="utf-8"))
    graph = _json_file(path.parent / "graph.json", {"nodes": [], "edges": []})
    performance = _json_file(path.parent / "performance.json", [])
    mobile = _json_file(path.parent / "mobile.json", [])
    st.subheader(summary.get("start_url", "Website"))
    metrics = st.columns(4)
    metrics[0].metric("Pages visited", summary.get("total_pages", 0))
    metrics[1].metric("Findings", summary.get("total_issues", 0))
    metrics[2].metric("Analyzed content pages", summary.get("content_pages", 0))
    metrics[3].metric("Performance samples", len(performance))
    tabs = st.tabs(["Issues", "Pages & links", "Performance", "Mobile", "Trends", "Site map"])
    with tabs[0]:
        issues = pd.DataFrame(summary.get("issues", []))
        if issues.empty:
            st.success("No issues reported in this snapshot.")
        else:
            sev = st.multiselect("Severity", sorted(issues["severity"].dropna().unique().tolist()),
                                 default=sorted(issues["severity"].dropna().unique().tolist()))
            codes = st.multiselect("Issue type", sorted(issues["code"].dropna().unique().tolist()),
                                   default=sorted(issues["code"].dropna().unique().tolist()))
            query = st.text_input("Search issue URL or description").casefold()
            issues = issues[issues["severity"].isin(sev) & issues["code"].isin(codes)]
            if query:
                issues = issues[issues["url"].str.casefold().str.contains(query, regex=False)
                                | issues["message"].str.casefold().str.contains(query, regex=False)]
            st.dataframe(issues, use_container_width=True, hide_index=True)
            if not issues.empty:
                st.bar_chart(issues["code"].value_counts())
    with tabs[1]:
        pages = pd.DataFrame([
            {"url": p["url"], "status": p.get("status", 0),
             "section": _section(p["url"]),
             "quality_score": (p.get("content") or {}).get("quality_score")}
            for p in summary.get("pages", [])
        ])
        if not pages.empty:
            section = st.selectbox("URL section", ["All", *sorted(pages["section"].unique())])
            if section != "All":
                pages = pages[pages["section"] == section]
            st.dataframe(pages, use_container_width=True, hide_index=True)
        nodes = pd.DataFrame(graph.get("nodes", []))
        if not nodes.empty:
            st.caption("Link flow is graph centrality on the visited sample, not Google PageRank.")
            st.dataframe(nodes.sort_values("link_flow", ascending=False),
                         use_container_width=True, hide_index=True)
    with tabs[2]:
        df = pd.DataFrame(performance)
        if df.empty:
            st.info("No PageSpeed samples. Add --pagespeed to a crawl.")
        else:
            st.dataframe(df.drop(columns=["opportunities"], errors="ignore"),
                         use_container_width=True, hide_index=True)
            if "lab_score" in df:
                chart = df[df["lab_score"].notna()].copy()
                if not chart.empty:
                    st.bar_chart(chart.set_index("url")["lab_score"])
            st.caption("Field INP/LCP/CLS (CrUX) and Lighthouse lab scores are separate measurements.")
    with tabs[3]:
        df = pd.DataFrame(mobile)
        if df.empty:
            st.info("No mobile parity samples. Add --mobile-check to a crawl.")
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.caption("Heuristic viewport and content parity checks; not Google's retired Mobile-Friendly Test.")
    with tabs[4]:
        history = Path(os.environ.get("SEO_FIXER_HISTORY_DB", "")).expanduser()
        if os.environ.get("SEO_FIXER_HISTORY_DB", "") and history.is_file():
            from seo_fixer.reporting.history import load_runs
            rows = load_runs(history, summary.get("start_url"))
            df = pd.DataFrame(rows)
            if len(df) > 0:
                st.caption("Crawl volume and audit issue counts")
                st.line_chart(df.set_index("created_at")[["total_issues", "total_pages"]])
                score_columns = [
                    col for col in ("average_content_score", "average_performance_score",
                                    "average_mobile_score")
                    if col in df.columns and df[col].notna().any()
                ]
                if score_columns:
                    st.caption("Separate content heuristic, Lighthouse lab and mobile heuristic scales")
                    st.line_chart(df.set_index("created_at")[score_columns])
                if "average_mobile_parity" in df and df["average_mobile_parity"].notna().any():
                    st.caption("Mobile text parity ratio (0 to 1)")
                    st.line_chart(df.set_index("created_at")[["average_mobile_parity"]])
                st.dataframe(df.drop(columns=["findings_json"]), hide_index=True)
            else:
                st.info("No history for this site.")
        else:
            st.info("For trendlines, add --history-db PATH when crawling and --history-db PATH to dashboard.")
    with tabs[5]:
        map_file = path.parent / "graph.html"
        if map_file.exists():
            st.components.v1.html(map_file.read_text(encoding="utf-8"), height=700, scrolling=True)
        else:
            st.info("This audit does not include a graph.html file.")


def _section(url: str) -> str:
    from urllib.parse import urlsplit
    parts = urlsplit(url).path.strip("/").split("/", 1)
    return parts[0] or "home"


def _json_file(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


if __name__ == "__main__":
    main()
