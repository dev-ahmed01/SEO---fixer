"""Back-compat shim: moved to seo_fixer.analyze.mobile.

Kept so existing `seo_fixer.mobile` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.analyze.mobile import *  # noqa: F401,F403
