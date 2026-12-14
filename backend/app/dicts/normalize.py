import hashlib
import json
import unicodedata


def fold(s: str) -> str:
    """Accent-strip, lowercase, trim and collapse whitespace."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.lower().split())


class Normalizer:
    def __init__(self, pathogen_alias: dict[str, str], country_alias: dict[str, tuple[str, str | None]],
                 province_alias: dict[str, str]):
        self._pathogen = pathogen_alias
        self._country = country_alias
        self._province = province_alias

    def version(self) -> str:
        value = json.dumps((self._pathogen, self._country, self._province), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(value.encode()).hexdigest()

    def pathogens(self, raw: str | None) -> tuple[list[str], list[str]]:
        codes: list[str] = []
        missed: list[str] = []
        if not raw:
            return codes, missed
        for part in raw.split(";"):
            word = part.strip()
            if not word:
                continue
            code = self._pathogen.get(fold(word))
            if code is None:
                if word not in missed:
                    missed.append(word)
            elif code not in codes:
                codes.append(code)
        return codes, missed

    def region(self, country: str | None, province: str | None) -> tuple[str | None, str | None]:
        iso, pcode = (None, None)
        if country and country.strip():
            iso, pcode = self._country.get(fold(country), (None, None))
        if province and province.strip():
            p = self._province.get(fold(province))
            if p and iso in (None, "CHN"):
                iso, pcode = "CHN", p
        return iso, pcode
