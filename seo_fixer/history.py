"""Back-compat shim: moved to seo_fixer.reporting.history.

Kept so existing `seo_fixer.history` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.reporting.history import *  # noqa: F401,F403
