from datetime import date

import pytest

from bidlens.checks.parse import (
    NameMatch,
    compare_names,
    financial_year_of,
    parse_amount,
    parse_date,
    parse_year,
    same_address,
)


@pytest.mark.parametrize(
    "text",
    ["1.84 Cr", "18400000", "184 Lakh", "Rs. 1.84 Crore", "INR 1,84,00,000", "₹1.84 Cr"]
    + ["184.00 lacs", "Rs.1,84,00,000/-", "184 Lakh rupees"]
    + ["Rupees One Crore Eighty-Four Lakh only", "1 crore 84 lakhs"]
    + ["Rs. 1,84,00,000/- (Rupees One Crore Eighty Four Lakh Only)"],
)
def test_one_amount_written_many_ways(text):
    assert parse_amount(text) == 18_400_000


@pytest.mark.parametrize(
    "text",
    ["184", "1.84", "about 2 Cr", "5 Mn", "", "-5 Cr", "crore", "two crore fifty"]
    + ["Rs. 1.84 Cr (Rupees Two Crore only)", "2,50,000 (in lakhs)"],
)
def test_unclear_amounts_are_refused_not_guessed(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    "text", ["01/07/2017", "01-Jul-2017", "1 July 2017", "01.07.2017", "2017-07-01"]
)
def test_one_date_written_many_ways(text):
    assert parse_date(text) == date(2017, 7, 1)


def test_years():
    assert parse_year("FY 2023-24") == parse_year("2023-2024") == 2023
    assert parse_year("2023-25") is None
    assert financial_year_of(date(2026, 3, 31)) == 2025
    assert financial_year_of(date(2026, 4, 1)) == 2026


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("Kaveri Flowtech Pvt Ltd", "KAVERI FLOWTECH PRIVATE LIMITED", NameMatch.SAME),
        ("M/s. Kaveri Flowtech Pvt. Ltd.", "Kaveri Flowtech Pvt Ltd", NameMatch.SAME),
        ("Rao & Sons LLP", "Rao and Sons LLP", NameMatch.SAME),
        ("Kaveri Flowtech Limited", "Kaveri Flotech Limited", NameMatch.SIMILAR),
        ("Kaveri Flowtech LLP", "Kaveri Flowtech Pvt Ltd", NameMatch.OTHER_FORM),
        ("Kaveri Flowtech Ltd", "Kaveri Flowtech Pvt Ltd", NameMatch.OTHER_FORM),
        ("Kaveri Flowtech Ltd", "Kaveri Traders Ltd", NameMatch.DIFFERENT),
    ],
)
def test_company_names(a, b, expected):
    assert compare_names(a, b) == expected


def test_addresses():
    full = "Plot 14, SIDCO Industrial Estate, Ambattur, Chennai, Tamil Nadu, 600098"
    assert same_address(full, "Plot 14, SIDCO Ind. Estate, Ambattur, Chennai-600098")
    assert not same_address(full, full.replace("600098", "641014"))
