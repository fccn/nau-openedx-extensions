"""
Tests for the safe formatter used on course-author controlled certificate strings.
"""

from datetime import date
from decimal import Decimal

from django.test import SimpleTestCase

from nau_openedx_extensions.filters.safe_format import UnsafeFormatError, safe_format


class Secret:
    """Object whose attributes must never be reachable from a template."""

    token = "top-secret"  # nosec

    def __str__(self):
        return "leaked"


class SafeFormatTest(SimpleTestCase):
    """Test safe_format."""

    def setUp(self):
        self.values = {
            "course_percent_grade": 0.853,
            "name": "Ana",
            "count": 3,
            "amount": Decimal("1.5"),
            "when": date(2026, 1, 2),
            "user_certificate": Secret(),
            "x": [1, 2],
        }

    def test_formats_in_use_still_render(self):
        self.assertEqual(safe_format("{course_percent_grade:.0%}", self.values), "85%")
        self.assertEqual(safe_format("{course_percent_grade:.1%}", self.values), "85.3%")
        self.assertEqual(
            safe_format("Hi {name}, {count} {amount} {when:%Y-%m-%d}", self.values), "Hi Ana, 3 1.5 2026-01-02"
        )
        self.assertEqual(safe_format("{{literal}} {name!r}", self.values), "{literal} 'Ana'")

    def test_attribute_access_is_refused(self):
        templates = ("{user_certificate.__class__}", "{x.y}", "{name.__class__.__mro__}", "{user_certificate.token}")
        for template in templates:
            with self.subTest(template=template), self.assertRaises(UnsafeFormatError):
                safe_format(template, self.values)

    def test_index_access_is_refused(self):
        for template in ("{x[0]}", "{name[0]}", "{user_certificate[token]}"):
            with self.subTest(template=template), self.assertRaises(UnsafeFormatError):
                safe_format(template, self.values)

    def test_positional_fields_are_refused(self):
        for template in ("{}", "{0}", "{0.__class__}"):
            with self.subTest(template=template), self.assertRaises(UnsafeFormatError):
                safe_format(template, self.values)

    def test_non_simple_values_are_refused(self):
        for template in ("{user_certificate}", "{x}"):
            with self.subTest(template=template), self.assertRaises(UnsafeFormatError):
                safe_format(template, self.values)

    def test_nested_format_spec_is_checked(self):
        with self.assertRaises(UnsafeFormatError):
            safe_format("{name:{user_certificate.token}}", self.values)

    def test_missing_field_raises_key_error(self):
        with self.assertRaises(KeyError):
            safe_format("{missing}", self.values)

    def test_template_key_in_values_does_not_clash(self):
        self.assertEqual(safe_format("{template}", {"template": "ok"}), "ok")

    def test_none_values_render(self):
        self.assertEqual(safe_format("{a} {b}", {"a": None, "b": "x"}), "None x")

    def test_huge_format_spec_is_refused(self):
        for template in ("{course_percent_grade:.999999999f}", "{name:>1000000000}", "{name:{count}}{name:>9999}"):
            with self.subTest(template=template), self.assertRaises(UnsafeFormatError):
                safe_format(template, {**self.values, "count": 5})

    def test_nested_huge_format_spec_is_refused(self):
        with self.assertRaises(UnsafeFormatError):
            safe_format("{name:>{big}}", {"name": "Ana", "big": 1000000000})

    def test_reasonable_format_spec_still_renders(self):
        self.assertEqual(safe_format("{name:>5}|{course_percent_grade:.3f}", self.values), "  Ana|0.853")
