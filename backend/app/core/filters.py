from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Filters:
    pathogens: tuple[str, ...]  # empty = all enabled pathogens
    country: str | None  # ISO3
    province: str | None  # 6-digit province code, only meaningful when country == "CHN"
    start: date
    end: date
