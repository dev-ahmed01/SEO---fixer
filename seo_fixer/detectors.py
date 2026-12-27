"""Back-compat shim: moved to seo_fixer.detect.detectors.

Kept so existing `seo_fixer.detectors` imports keep working after the
layered restructure. New code should import from the layer path."""
from seo_fixer.detect.detectors import *  # noqa: F401,F403
