"""Helper for not-yet-implemented functionality.

Every placeholder raises NotImplementedError naming the work package that
will implement it, so a missing piece is never silent.
"""


def not_yet(wp: str, what: str) -> NotImplementedError:
    """Return a NotImplementedError naming the work package responsible."""
    return NotImplementedError(f"{what} is not implemented yet (planned in {wp}).")
