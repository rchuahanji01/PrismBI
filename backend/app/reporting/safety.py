FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def is_formula_like(value: object) -> bool:
    """Spreadsheet programs may execute text that starts with one of these."""
    return isinstance(value, str) and value.startswith(FORMULA_PREFIXES)
