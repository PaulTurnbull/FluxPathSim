"""fluxpathsim — IPMSM design aid based on a nonlinear magnetic equivalent circuit.

Core engine with no GUI dependency. See the specification and execution plan
for module responsibilities and the work package (WP) that builds each one.
"""

__version__ = "1.1.0"

# Modules of the core engine, in pipeline order (spec fig. 1).
CORE_MODULES = (
    "fluxpathsim.model",
    "fluxpathsim.geometry",
    "fluxpathsim.winding",
    "fluxpathsim.materials",
    "fluxpathsim.mec",
    "fluxpathsim.mec.builder",
    "fluxpathsim.mec.solver",
    "fluxpathsim.fluxmap",
    "fluxpathsim.performance",
    "fluxpathsim.losses",
    "fluxpathsim.api",
    "fluxpathsim.report",
)
