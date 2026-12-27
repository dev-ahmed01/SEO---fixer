"""Back-compat shim: moved to seo_fixer.research.training.

Kept so existing `seo_fixer.training` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.training import *  # noqa: F401,F403
