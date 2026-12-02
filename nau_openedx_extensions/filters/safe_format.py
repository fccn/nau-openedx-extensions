"""
Safe string formatting for course-author controlled templates.

`str.format` lets the template read attributes and items of every object passed to it
(e.g. ``{user_certificate.__class__}``), which exposes server internals such as settings.
`SafeFormatter` only allows plain field names that resolve to simple values (str, numbers, dates, None).
"""

import re
import string
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Mapping

_FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SIMPLE_TYPES = (str, int, float, Decimal, date, datetime, time, type(None))
# Width/precision of 4 or more digits (e.g. ``{x:.999999999f}``) can exhaust memory.
_MAX_SPEC_DIGITS_RE = re.compile(r"\d{4,}")


class UnsafeFormatError(ValueError):
    """Raised when a template tries to access something other than a simple value."""


class SafeFormatter(string.Formatter):
    """
    Formatter that refuses attribute access, indexing, positional fields, non simple values and huge format specs.

    Format specs (e.g. ``{grade:.0%}``) and the ``!s``, ``!r`` and ``!a`` conversions keep working
    for the allowed value types.
    """

    def get_field(self, field_name: str, args, kwargs) -> tuple[Any, str]:
        if not _FIELD_NAME_RE.match(field_name):
            raise UnsafeFormatError(f"Unsupported field name: {field_name!r}")
        value = kwargs[field_name]
        if not isinstance(value, _SIMPLE_TYPES):
            raise UnsafeFormatError(f"Field {field_name!r} is not a simple value")
        return value, field_name

    def format_field(self, value: Any, format_spec: str) -> str:
        if _MAX_SPEC_DIGITS_RE.search(format_spec):
            raise UnsafeFormatError(f"Format spec too large: {format_spec!r}")
        return super().format_field(value, format_spec)


def safe_format(template: str, values: Mapping[str, Any]) -> str:
    """
    Format `template` with `values`, allowing only plain fields with simple values.

    Raises:
        UnsafeFormatError: if the template uses attribute/index access, positional fields,
            or references a value that is not a str, int, float, Decimal, date/time or None, or if a
            format spec has a width/precision of 4 or more digits.
        KeyError: if a field is missing from `values`.
        ValueError: if the template is malformed.
    """
    return SafeFormatter().vformat(template, (), dict(values))
