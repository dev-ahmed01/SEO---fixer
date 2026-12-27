"""Back-compat shim: moved to seo_fixer.research.anomalies.

Kept so existing `seo_fixer.anomalies` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.research.anomalies import *  # noqa: F401,F403
