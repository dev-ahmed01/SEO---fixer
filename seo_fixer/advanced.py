"""Back-compat shim: moved to seo_fixer.detect.advanced.

Kept so existing `seo_fixer.advanced` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.detect.advanced import *  # noqa: F401,F403
