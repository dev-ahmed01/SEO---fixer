"""Back-compat shim: moved to seo_fixer.analyze.links.

Kept so existing `seo_fixer.links` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.analyze.links import *  # noqa: F401,F403
