"""Back-compat shim: moved to seo_fixer.research.learning.

Kept so existing `seo_fixer.learning` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.learning import *  # noqa: F401,F403
