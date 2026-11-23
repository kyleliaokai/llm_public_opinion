import re

ALLOWED = {"SELECT", "SHOW", "DESCRIBE", "DESC"}
_STRING = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`", re.S)
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"(--\s|#)[^\n]*")
_EXECUTABLE_COMMENT = re.compile(r"/\*[!+]")
_LOCKING = re.compile(r"\bFOR\s+(UPDATE|SHARE)\b|\bLOCK\s+IN\s+SHARE\s+MODE\b|\bINTO\s+(OUTFILE|DUMPFILE)\b", re.I)


class ReadOnlyViolation(ValueError):
    pass


def assert_readonly(sql: str) -> None:
    """Allow only a single, non-locking SELECT/SHOW/DESCRIBE statement.

    String literals are blanked first so that quotes cannot hide `;`, `#` or
    comment markers; MySQL executable comments (`/*! ... */`, `/*+ ... */`)
    are rejected outright because the server runs what is inside them.
    """
    raw = sql or ""
    if _EXECUTABLE_COMMENT.search(_STRING.sub("''", raw)):
        raise ReadOnlyViolation("executable comments are not allowed")
    s = _STRING.sub("''", raw)
    s = _LINE_COMMENT.sub(" ", _BLOCK_COMMENT.sub(" ", s)).strip()
    if s.endswith(";"):
        s = s[:-1].rstrip()
    if not s:
        raise ReadOnlyViolation("empty statement")
    if ";" in s:
        raise ReadOnlyViolation("stacked statements are not allowed")
    first = s.split(None, 1)[0].upper()
    if first not in ALLOWED:
        raise ReadOnlyViolation(f"statement type not allowed: {first}")
    if _LOCKING.search(s):
        raise ReadOnlyViolation("locking reads and file output are not allowed")
