"""Back-compat shim: moved to seo_fixer.reporting.recommendations.

Kept so existing `seo_fixer.recommendations` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.reporting.recommendations import *  # noqa: F401,F403
