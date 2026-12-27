"""Back-compat shim: moved to seo_fixer.foundation.core.

Kept so existing `seo_fixer.core` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.foundation.core import *  # noqa: F401,F403
