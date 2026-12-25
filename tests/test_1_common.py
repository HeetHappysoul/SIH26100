import pytest
from pydantic import ValidationError

from bidlens.schemas import Extracted, ExtractedId


def test_ids_are_normalised():
    assert ExtractedId(value=" 33aakck 4821m1zb ").value == "33AAKCK4821M1ZB"


def test_invalid_ids_are_still_accepted():
    assert ExtractedId(value="33AAKCK4821M1Z7").value == "33AAKCK4821M1Z7"


def test_blank_values_become_none():
    assert Extracted(value="   ").found is False


def test_page_numbers_start_at_one():
    with pytest.raises(ValidationError):
        Extracted(value="x", page=0)


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        Extracted(value="x", confidence=0.9)
