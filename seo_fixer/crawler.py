"""Back-compat shim: moved to seo_fixer.crawl.crawler.

Kept so existing `seo_fixer.crawler` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.crawl.crawler import *  # noqa: F401,F403
