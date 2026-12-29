"""Coverage for zero-filled published-day forecast inputs, not sparse saved rows."""
from bisect import bisect_left, bisect_right
from datetime import date

from app.core.date_ranges import latest_three_years
from app.dicts.volume_keywords import canonical_keyword


def keyword_coverage(first_seen, published_days, fallback):
    days = sorted({day if isinstance(day, date) else date.fromisoformat(str(day)[:10])
                   for day in published_days})
    if not days:
        return {'query_start': None, 'query_end': None, 'items': []}
    start, end = latest_three_years(days[-1], fallback)
    visible = days[bisect_left(days, start):bisect_right(days, end)]
    items = []
    earliest = {}
    for raw_keyword, raw_first in first_seen.items():
        keyword = canonical_keyword(raw_keyword)
        if not keyword:
            continue
        first = raw_first if isinstance(raw_first, date) else date.fromisoformat(str(raw_first)[:10])
        earliest[keyword] = min(first, earliest.get(keyword, first))
    for keyword, first in sorted(earliest.items()):
        index = bisect_left(visible, max(start, first))
        if index < len(visible):
            items.append({'keyword': keyword, 'recorded_days': len(visible)-index,
                          'first_record': visible[index].isoformat(), 'last_record': visible[-1].isoformat()})
    return {'query_start': start.isoformat(), 'query_end': end.isoformat(), 'items': items}
