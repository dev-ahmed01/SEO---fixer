"""Back-compat shim: moved to seo_fixer.research.intent.

Kept so existing `seo_fixer.intent` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.intent import *  # noqa: F401,F403
