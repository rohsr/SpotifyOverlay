"""Strict, dependency-free validation for persisted and imported settings."""
import math
import re


def number(value, default, lo, hi):
    try:
        n = float(value)
        if not math.isfinite(n):
            return default
        n = max(lo, min(hi, n))
        return int(n) if isinstance(default, int) else n
    except (ValueError, TypeError, OverflowError):
        return default


def typed(value, default):
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, str):
        return value[:1000] if isinstance(value, str) else default
    return value


def color(value, default):
    return value if isinstance(value, str) and (value == 'accent' or re.fullmatch(r'#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?', value)) else default


def mapping(raw, defaults, limits=None):
    raw = raw if isinstance(raw, dict) else {}
    out = dict(defaults)
    for key, default in defaults.items():
        value = raw.get(key, default)
        if isinstance(default, (int, float)) and not isinstance(default, bool):
            lo, hi = (limits or {}).get(key, (-100000, 100000))
            out[key] = number(value, default, lo, hi)
        else:
            out[key] = typed(value, default)
    return out
