"""Back-compat shim: moved to seo_fixer.reporting.dashboard.

Kept so existing `seo_fixer.dashboard` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.reporting.dashboard import *  # noqa: F401,F403
