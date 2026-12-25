import csv
import pytest

from seo_fixer.cli import build_parser, read_keyword_map


def test_content_flags_parse():
    parsed = build_parser().parse_args([
        "crawl", "https://example.com/", "--keyword", "coworking",
        "--keyword", "shared workspace", "--nlp", "basic",
        "--competitors-per-keyword", "2", "--serp-file", "serp.csv"
    ])
    assert parsed.keyword == ["coworking", "shared workspace"]
    assert parsed.competitors_per_keyword == 2
    assert parsed.serp_file.name == "serp.csv"


def test_keyword_map(tmp_path):
    path = tmp_path / "keywords.csv"
    path.write_text(
        "url,keyword\nhttps://example.com/?utm_source=x,managed office\n",
        encoding="utf-8"
    )
    assert read_keyword_map(path) == {"https://example.com/": ["managed office"]}


def test_serp_file_and_google_are_mutually_exclusive():
    with pytest.raises(SystemExit):
        build_parser().parse_args([
            "crawl", "https://example.com/", "--serp-file", "file.csv",
            "--legacy-google-serp"
        ])
