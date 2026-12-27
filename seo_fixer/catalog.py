"""Back-compat shim: moved to seo_fixer.quality.catalog.

Kept so existing `seo_fixer.catalog` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.quality.catalog import *  # noqa: F401,F403
