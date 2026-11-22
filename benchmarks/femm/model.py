"""Moved to :mod:`fluxpathsim.femm.model` in WP29 (FEMM export). This name stays so the WP07 / WP25 tooling, the examples
and old scripts work unchanged: it is the same module object, so monkeypatching either name patches both."""
import sys as _sys

from fluxpathsim.femm import model as _m

_sys.modules[__name__] = _m
