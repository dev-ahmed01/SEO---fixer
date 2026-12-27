"""Back-compat shim: moved to seo_fixer.foundation.robots.

Kept so existing `seo_fixer.robots` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.foundation.robots import *  # noqa: F401,F403
