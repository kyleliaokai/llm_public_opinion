"""Fake RDS source for sync tests; row shape mirrors the real tables."""


def _row(i, keyword, country, province, pub_time, scope="d", headline=None):
    return {
        "id": i, "_id": f"_{scope}{i}", "doc_id": f"{scope}doc{i}", "headline": headline or f"标题{i} {keyword}",
        "content": f"正文{i} 关于{keyword}的讨论，发热、咳嗽。", "summry": None, "keyword": keyword,
        "province": province, "city": None, "country": country, "source": "新浪微博" if scope == "d" else "Twitter",
        "pub_type": "微博", "pub_time": pub_time, "doc_url": f"https://example.org/{scope}{i}",
        "like_cnt": 1, "forward_cnt": 0, "reply_cnt": 0, "view_cnt": 10,
    }


# A Foshan-style outbreak: Guangdong chikungunya posts appear from 2025-07-18 onwards.
OUTBREAK = [_row(1000 + i, "基孔肯雅", "中国大陆", "广东省", f"2025-07-{d:02d} 10:{i % 60:02d}:00", scope="g")
            for i, d in enumerate([18] * 40 + [19] * 60 + [20] * 80)]

DOMESTIC = [
    _row(1, "基孔肯雅", "中国大陆", "广东省", "2025-07-26 09:54:02",
         headline="【#防范基孔肯雅热灭蚊防蚊是关键#】佛山市5个区已累计报告基孔肯雅热确诊病例超过4000例"),
    {**_row(2, "甲流", "中国大陆", "山东省", "2026-02-12 09:51:25", headline="防范甲流健康同行"),
     "doc_url": "javascript:alert(1)"},
    _row(3, None, "中国大陆", "北京市", "2026-03-01 10:00:00"),
    _row(4, "新冠", "中国大陆", "四川省", "坏时间"),
]
OVERSEAS = [
    _row(1, "covid-19", "美国", None, "2025-01-01 00:00:00", scope="o"),
    _row(2, "gripe;influenza;vsr;covid-19", "巴西", None, "2026-09-11 13:05:55", scope="o"),
    _row(3, "influenza", "火星", None, "2026-05-01 08:00:00", scope="o"),
    _row(4, "covid-19;sars;unknown", "美国", None, "2026-06-01 12:00:00", scope="o"),
]


def _warn(i, record_type, forecast_type, week, horizon, actual, predicted, is_alarm, level_name):
    return {
        "id": i, "region_code": "South", "region_name": "南方", "record_type": record_type,
        "forecast_type": forecast_type, "year": 2026, "week": week,
        "start_date": "2026-09-07 00:00:00", "end_date": "2026-09-13 23:59:59",
        "origin_year": 2026, "origin_week": 36 if record_type == "forecast" else 0,
        "forecast_origin_date": "2026-09-06 00:00:00" if record_type == "forecast" else None,
        "horizon": horizon, "actual_rate": actual, "predicted_rate": predicted, "threshold_rate": 0.2398,
        "level_code": 3 if is_alarm else 1, "level_name": level_name, "is_alarm": is_alarm, "risk_score": 0.1,
        "model_version": "广东疾控_P70_2025W52:ILI:254cb57c67c5", "rule_version": "p70-chart-v1",
        "source_metadata": '{"source_dataset": "ILI"}',
    }


WARNING = [
    _warn(1, "history", "none", 36, 0, 0.21, None, 0, "常态"),
    _warn(2, "forecast", "clinical", 37, 1, None, 0.25, 1, "预警"),
    _warn(3, "forecast", "clinical_opinion", 37, 1, None, 0.22, 0, "常态"),
]


class FakeSource:
    def __init__(self, domestic, overseas, warning, fail_on: str | None = None, daily_count_rows: int = 0):
        self.rows = {"domestic": domestic, "overseas": overseas}
        self.warning = warning
        self.fail_on = fail_on
        self.daily_count_rows = daily_count_rows

    def fetch_opinions(self, scope):
        for i, r in enumerate(self.rows[scope]):
            if self.fail_on == scope and i == len(self.rows[scope]) // 2:
                raise ConnectionError("RDS connection lost")
            yield dict(r)

    def fetch_flu_warning(self):
        if self.fail_on == "warning":
            raise ConnectionError("RDS connection lost")
        return [dict(r) for r in self.warning]

    def count_daily_count(self):
        return self.daily_count_rows

    def fetch_daily_count(self):
        for index in range(self.daily_count_rows):
            yield {"id": index + 1, "stat_date": "2026-09-11", "scope": "domestic",
                   "country": "中国", "keyword": "甲流", "opinion_count": 1}
