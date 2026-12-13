"""ORACLE: examples/grades.py with the seeded defect fixed (used only by scripts/bench.py)."""


def parse_percent(text: str) -> float:
    """Parse a percentage written as a number followed by '%'.
    Examples: '45%' -> 45.0, ' 12.5 % ' -> 12.5.
    Raises ValueError if the text is not a number followed by '%', or if the value is
    outside 0..100."""
    stripped = text.strip()
    if not stripped.endswith("%"):
        raise ValueError(f"not a percentage: {text!r}")
    value = float(stripped[:-1].strip())
    if not 0.0 <= value <= 100.0:
        raise ValueError(f"percentage out of range: {text!r}")
    return value


def average(scores: list[float]) -> float:
    """Arithmetic mean of the scores. Raises ValueError for an empty list."""
    if not scores:
        raise ValueError("no scores")
    return sum(scores) / len(scores)


def letter_grade(score: float) -> str:
    """'A' for 90 or more, 'B' for 80 or more, 'C' for 70 or more, otherwise 'F'.
    Examples: 90 -> 'A', 89.9 -> 'B', 69.99 -> 'F'."""
    if score >= 90:
        return "A"
    if score >= 80:
        return "B"
    if score >= 70:
        return "C"
    return "F"
