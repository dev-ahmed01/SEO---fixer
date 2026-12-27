"""Back-compat shim: moved to seo_fixer.research.rank_study.

Kept so existing `seo_fixer.rank_study` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.rank_study import *  # noqa: F401,F403
