"""Back-compat shim: moved to seo_fixer.quality.corpus.

Kept so existing `seo_fixer.corpus` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.quality.corpus import *  # noqa: F401,F403
