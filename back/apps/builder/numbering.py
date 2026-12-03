"""Record number patterns: literal text plus tokens.

    {seq:5}  the counter, zero-padded to 5 digits ({seq} = no padding); required, exactly once
    {yyyy} {yy} {mm}  year / month of the creation date (server time zone)
    {page}   the page address

    SO-{yyyy}-{seq:5}  ->  SO-2026-00042
"""

import re

TOKEN_RE = re.compile(r"\{([a-z]+)(?::(\d+))?\}")
TOKENS = {"seq", "yyyy", "yy", "mm", "page"}
MAX_PATTERN = 60
MAX_RESULT = 40


class PatternError(ValueError):
    pass


def check_pattern(pattern):
    if not isinstance(pattern, str) or not pattern.strip():
        raise PatternError("Enter a pattern, e.g. {seq:5}.")
    if len(pattern) > MAX_PATTERN:
        raise PatternError(f"Use at most {MAX_PATTERN} characters.")
    tokens = TOKEN_RE.findall(pattern)
    for name, width in tokens:
        if name not in TOKENS:
            raise PatternError(f"Unknown token {{{name}}}. Use {', '.join('{' + t + '}' for t in sorted(TOKENS))}.")
        if width and name != "seq":
            raise PatternError(f"Only {{seq}} takes a width, like {{seq:5}}.")
        if width and not 1 <= int(width) <= 12:
            raise PatternError("The counter width must be 1 to 12.")
    if [n for n, _ in tokens].count("seq") != 1:
        raise PatternError("Use the counter token {seq} (or {seq:5}) exactly once.")
    literal = TOKEN_RE.sub("", pattern)
    if "{" in literal or "}" in literal:
        raise PatternError("Braces are only for tokens like {seq:5}.")
    return pattern.strip()


def period(reset, day):
    """The counter's period key: numbers start again at 1 when it changes."""
    if reset == "yearly":
        return f"{day.year:04d}"
    if reset == "monthly":
        return f"{day.year:04d}-{day.month:02d}"
    return ""


def format_number(pattern, seq, day, page_slug=""):
    def token(match):
        name, width = match.group(1), match.group(2)
        if name == "seq":
            return str(seq).zfill(int(width)) if width else str(seq)  # wider numbers overflow, never truncate
        if name == "yyyy":
            return f"{day.year:04d}"
        if name == "yy":
            return f"{day.year % 100:02d}"
        if name == "mm":
            return f"{day.month:02d}"
        if name == "page":
            return page_slug.upper()
        return match.group(0)

    return TOKEN_RE.sub(token, pattern)[:MAX_RESULT]


def legacy_pattern(prefix):
    """The pattern that numbers records like the old `number_prefix` + 5 digits did."""
    return f"{prefix.replace('{', '').replace('}', '')}{{seq:5}}"
