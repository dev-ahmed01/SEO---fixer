"""Back-compat shim: moved to seo_fixer.crawl.log_analysis.

Kept so existing `seo_fixer.log_analysis` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.crawl.log_analysis import *  # noqa: F401,F403
