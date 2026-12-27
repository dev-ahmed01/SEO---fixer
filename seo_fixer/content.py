"""Back-compat shim: moved to seo_fixer.analyze.content.

Kept so existing `seo_fixer.content` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.analyze.content import *  # noqa: F401,F403
