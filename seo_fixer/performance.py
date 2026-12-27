"""Back-compat shim: moved to seo_fixer.analyze.performance.

Kept so existing `seo_fixer.performance` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.analyze.performance import *  # noqa: F401,F403
