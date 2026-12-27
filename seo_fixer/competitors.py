"""Back-compat shim: moved to seo_fixer.research.competitors.

Kept so existing `seo_fixer.competitors` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.competitors import *  # noqa: F401,F403
