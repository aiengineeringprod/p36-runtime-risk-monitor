"""Small robust statistics used by the statistical detectors. No third-party dependency."""

from collections.abc import Sequence


def median(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("median of an empty sequence")
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def median_absolute_deviation(values: Sequence[float]) -> tuple[float, float]:
    centre = median(values)
    return centre, median([abs(value - centre) for value in values])
