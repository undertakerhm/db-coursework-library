from decimal import Decimal

import pytest

from library import validators
from library.errors import ValidationError


class TestIsbn:
    def test_valid_isbn13_with_hyphens_is_normalized(self):
        assert validators.normalize_isbn("978-617-679-361-8") == "9786176793618"

    def test_isbn10_is_converted_to_isbn13(self):
        # "1984", Penguin: ISBN-10 0-452-28423-6 відповідає ISBN-13 978-0-452-28423-4
        assert validators.normalize_isbn("0-452-28423-6") == "9780452284234"

    def test_isbn10_with_x_check_digit(self):
        assert validators.normalize_isbn("0-8044-2957-X") == "9780804429573"

    @pytest.mark.parametrize(
        "raw",
        [
            "978-617-679-361-5",  # невірна контрольна цифра
            "0-452-28423-7",  # невірна контрольна цифра ISBN-10
            "977-617-679-361-8",  # неправильний префікс
            "12345",
            "",
            "97861767936AB",
        ],
    )
    def test_invalid_isbn_is_rejected(self, raw):
        with pytest.raises(ValidationError):
            validators.normalize_isbn(raw)

    def test_check_digit_calculation(self):
        assert validators.isbn13_check_digit("978617000001") == 9


class TestText:
    def test_text_is_trimmed(self):
        assert validators.require_text("  Кобзар ", "Назва", 300) == "Кобзар"

    def test_blank_text_is_rejected(self):
        with pytest.raises(ValidationError, match="Назва"):
            validators.require_text("   ", "Назва", 300)

    def test_too_long_text_is_rejected(self):
        with pytest.raises(ValidationError):
            validators.require_text("а" * 11, "Місто", 10)

    def test_optional_text_returns_none_for_blank(self):
        assert validators.optional_text("  ", "Місто", 100) is None


class TestNumbers:
    def test_publication_year_bounds(self):
        validators.validate_publication_year(2027, current_year=2026)
        with pytest.raises(ValidationError):
            validators.validate_publication_year(2028, current_year=2026)
        with pytest.raises(ValidationError):
            validators.validate_publication_year(1300, current_year=2026)

    @pytest.mark.parametrize("pages", [0, -5, 10001])
    def test_page_count_out_of_range(self, pages):
        with pytest.raises(ValidationError):
            validators.validate_page_count(pages)

    @pytest.mark.parametrize("count", [0, 51])
    def test_copies_count_out_of_range(self, count):
        with pytest.raises(ValidationError):
            validators.validate_copies_count(count)

    def test_negative_price_is_rejected(self):
        validators.validate_price(None)
        validators.validate_price(Decimal("0"))
        with pytest.raises(ValidationError):
            validators.validate_price(Decimal("-1"))

    def test_duplicate_ids_are_rejected(self):
        validators.validate_unique_ids([1, 2, 3], "жанрів")
        with pytest.raises(ValidationError, match="повтори"):
            validators.validate_unique_ids([1, 2, 1], "жанрів")
        with pytest.raises(ValidationError):
            validators.validate_unique_ids([0], "жанрів")


class TestContacts:
    def test_email_is_lowercased(self):
        assert validators.normalize_email(" Olena.K@Example.COM ") == "olena.k@example.com"

    @pytest.mark.parametrize("email", ["olena", "olena@", "@example.com", "a b@example.com"])
    def test_invalid_email(self, email):
        with pytest.raises(ValidationError):
            validators.normalize_email(email)

    def test_phone_separators_are_removed(self):
        assert validators.normalize_phone("+38 (067) 123-45-67") == "+380671234567"

    def test_empty_phone_is_allowed(self):
        assert validators.normalize_phone(None) is None
        assert validators.normalize_phone("  ") is None

    def test_short_phone_is_rejected(self):
        with pytest.raises(ValidationError):
            validators.normalize_phone("12345")


class TestMisc:
    def test_language_is_normalized(self):
        assert validators.validate_language(" EN ") == "en"
        with pytest.raises(ValidationError):
            validators.validate_language("ukr")

    def test_unknown_condition(self):
        validators.validate_condition("worn")
        with pytest.raises(ValidationError):
            validators.validate_condition("broken")

    def test_pagination_limits(self):
        validators.validate_pagination(20, 0)
        with pytest.raises(ValidationError):
            validators.validate_pagination(0, 0)
        with pytest.raises(ValidationError):
            validators.validate_pagination(101, 0)
        with pytest.raises(ValidationError):
            validators.validate_pagination(10, -1)
