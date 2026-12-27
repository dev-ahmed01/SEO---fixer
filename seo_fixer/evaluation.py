"""Back-compat shim: moved to seo_fixer.quality.evaluation.

Kept so existing `seo_fixer.evaluation` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.quality.evaluation import *  # noqa: F401,F403
