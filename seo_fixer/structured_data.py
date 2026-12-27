"""Back-compat shim: moved to seo_fixer.foundation.structured_data.

Kept so existing `seo_fixer.structured_data` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.foundation.structured_data import *  # noqa: F401,F403
