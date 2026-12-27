"""Back-compat shim: moved to seo_fixer.reporting.report.

Kept so existing `seo_fixer.report` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.reporting.report import *  # noqa: F401,F403
