from datetime import date


def latest_three_years(latest, fallback: date) -> tuple[date, date]:
    """A calendar-year window ending at the latest available publication."""
    end = min(date.fromisoformat(str(latest)[:10]), fallback) if latest else fallback
    try:
        start = end.replace(year=end.year - 3)
    except ValueError:  # February 29 has no counterpart three years earlier.
        start = end.replace(year=end.year - 3, day=28)
    return start, end
