import re

ALLOWED = {"SELECT", "SHOW", "DESCRIBE", "DESC"}
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"(--\s|#)[^\n]*")


class ReadOnlyViolation(ValueError):
    pass


def assert_readonly(sql: str) -> None:
    """Reject anything that is not a single SELECT/SHOW/DESCRIBE statement."""
    s = _LINE_COMMENT.sub(" ", _BLOCK_COMMENT.sub(" ", sql or "")).strip()
    if s.endswith(";"):
        s = s[:-1].rstrip()
    if not s:
        raise ReadOnlyViolation("empty statement")
    if ";" in s:
        raise ReadOnlyViolation("stacked statements are not allowed")
    first = s.split(None, 1)[0].upper()
    if first not in ALLOWED:
        raise ReadOnlyViolation(f"statement type not allowed: {first}")
    upper = s.upper()
    if "INTO OUTFILE" in upper or "INTO DUMPFILE" in upper:
        raise ReadOnlyViolation("file output is not allowed")
