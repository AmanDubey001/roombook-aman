from datetime import datetime


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    """True if the half-open time ranges [a_start, a_end) and [b_start, b_end) overlap."""
    return a_start < b_end and b_start < a_end
