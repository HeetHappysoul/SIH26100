from datetime import date
from pathlib import Path

import pytest

from bidlens.checks import Case, run_checks
from bidlens.portals import (
    GSTRecord,
    MockPortals,
    PortalData,
    UdyamRecord,
    UdyamYear,
)
from bidlens.schemas import (
    BidderFolder,
    BidderReport,
    DocType,
    Severity,
    Status,
    TenderRules,
    Verdict,
)

EXAMPLES = Path(__file__).parent.parent / "examples"
AS_OF = date(2026, 12, 1)
PAN = "AAKCK4821M"


def load(model, name):
    return model.model_validate_json((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.fixture
def case():
    """The Kaveri example, with portals that agree with its documents."""
    folder = load(BidderFolder, "bidder_01_kaveri.json")
    rules = load(TenderRules, "tender_GEM-2026-B-6123456.json")
    name = "Kaveri Flowtech Private Limited"
    data = PortalData(
        gst={
            f"33{PAN}1ZB": GSTRecord(
                gstin=f"33{PAN}1ZB",
                legal_name=name,
                status="Active",
                status_since=date(2017, 7, 1),
            )
        },
        udyam={
            "UDYAM-TN-02-0012345": UdyamRecord(
                udyam_number="UDYAM-TN-02-0012345",
                enterprise_name=name,
                pan=PAN,
                major_activity="Manufacturing",
                classification=[UdyamYear(year="2026-27", enterprise_type="Small")],
            )
        },
    )
    return Case(folder, rules, MockPortals(data), AS_OF)


def data_of(case) -> PortalData:
    return case.portals._data


def udyam_record(case) -> UdyamRecord:
    return data_of(case).udyam["UDYAM-TN-02-0012345"]


def results(case, check_id):
    return [c for c in run_checks(case) if c.check_id == check_id]


def verdict(case):
    return BidderReport(bidder_id="b", checks=run_checks(case)).verdict


def set_turnover(case, amount):
    for row in case.folder.of_type(DocType.TURNOVER_CERTIFICATE)[0].turnover_by_year:
        row.amount.value = amount


def test_a_clean_bidder_is_green_with_evidence_everywhere(case):
    checks = run_checks(case)
    assert verdict(case) == Verdict.GREEN
    assert all(c.evidence for c in checks if c.status == Status.PASS)


def test_every_unreadable_field_blocks_green(case):
    """Remove one checked value at a time. None may slip through as green."""
    checked = {
        DocType.GST_CERTIFICATE: ["gstin", "legal_name", "address"],
        DocType.PAN_CARD: ["pan", "name"],
        DocType.UDYAM_CERTIFICATE: ["udyam_number", "enterprise_name"]
        + ["enterprise_type", "address"],
        DocType.TURNOVER_CERTIFICATE: ["company_name", "pan"],
    }
    for doc_type, names in checked.items():
        for name in names:
            for part in ("value", "quote"):
                broken = Case(
                    case.folder.model_copy(deep=True), case.rules, case.portals, AS_OF
                )
                [doc] = broken.folder.of_type(doc_type)
                setattr(getattr(doc, name), part, None)
                assert verdict(broken) != Verdict.GREEN, (doc_type, name, part)


@pytest.mark.parametrize("portal", ["gst", "udyam", "debarment"])
def test_a_silent_portal_is_amber(case, portal):
    query = {"gst": f"33{PAN}1ZB", "udyam": "UDYAM-TN-02-0012345", "debarment": PAN}
    data_of(case).timeouts.append(f"{portal}:{query[portal]}")
    assert verdict(case) == Verdict.AMBER


def test_unclear_turnover_is_amber_not_guessed(case):
    set_turnover(case, "184")
    [result] = results(case, "turnover.minimum")
    assert result.status == Status.UNABLE_TO_VERIFY


def test_turnover_needs_the_last_three_years(case):
    [cert] = case.folder.of_type(DocType.TURNOVER_CERTIFICATE)
    cert.turnover_by_year.pop()
    [result] = results(case, "turnover.minimum")
    assert result.status == Status.UNABLE_TO_VERIFY
    assert "2025-26" in result.message


def test_a_small_manufacturer_is_exempt_from_turnover(case):
    set_turnover(case, "50 Lakh")
    [result] = results(case, "turnover.minimum")
    assert result.status == Status.PASS
    assert "exempt" in result.message


def test_a_trader_is_not_exempt(case):
    case.rules.startup_exempt = False
    set_turnover(case, "50 Lakh")
    udyam_record(case).major_activity = "Trading"
    [result] = results(case, "turnover.minimum")
    assert result.severity == Severity.RED


@pytest.mark.parametrize(
    ("moved_up_on", "expected"),
    [(date(2024, 4, 1), Verdict.AMBER), (date(2023, 4, 1), Verdict.RED)],
)
def test_mse_benefits_last_three_years_after_moving_up(case, moved_up_on, expected):
    case.rules.startup_exempt = False
    set_turnover(case, "50 Lakh")
    record = udyam_record(case)
    record.classification = [
        UdyamYear(year="2022-23", enterprise_type="Small"),
        UdyamYear(year="2026-27", enterprise_type="Medium"),
    ]
    record.moved_up_on = moved_up_on
    [cert] = case.folder.of_type(DocType.UDYAM_CERTIFICATE)
    cert.classification_year.value = "2022-23"
    assert verdict(case) == expected


def test_an_unreadable_classification_year_is_amber_not_red(case):
    udyam_record(case).classification[0].enterprise_type = "Medium"
    [cert] = case.folder.of_type(DocType.UDYAM_CERTIFICATE)
    cert.classification_year.value = None
    [result] = results(case, "portal.udyam_class")
    assert result.status == Status.UNABLE_TO_VERIFY


def test_startup_status_is_left_to_the_officer(case):
    case.rules.mse_exempt = False
    set_turnover(case, "50 Lakh")
    [result] = results(case, "turnover.minimum")
    assert result.status == Status.UNABLE_TO_VERIFY


def test_a_problem_reading_the_tender_blocks_green_for_everyone(case):
    case.rule_problems.append("The minimum turnover rule could not be confirmed.")
    assert verdict(case) == Verdict.AMBER


def test_an_unreadable_file_is_not_called_missing(case):
    case.folder.documents = [
        d for d in case.folder.documents if d.doc_type != DocType.PAN_CARD
    ]
    assert verdict(case) == Verdict.RED
    case.unreadable_files.append("pan.pdf")
    assert verdict(case) == Verdict.AMBER


@pytest.mark.parametrize("exempt", [True, False])
def test_a_changed_mse_rule_is_read_by_the_officer(case, exempt):
    case.rules.startup_exempt = False
    case.rules.mse_exempt = exempt
    case.rules.min_avg_turnover_inr = 10**9
    case.rules.changed = ["mse_exempt"]
    [result] = [r for r in run_checks(case) if r.check_id == "turnover.minimum"]
    assert result.status == Status.UNABLE_TO_VERIFY
    assert "later clause" in result.message


def test_a_changed_startup_rule_never_ends_in_red(case):
    case.rules.mse_exempt = case.rules.startup_exempt = False
    case.rules.min_avg_turnover_inr = 10**9
    case.rules.changed = ["startup_exempt"]
    [result] = [r for r in run_checks(case) if r.check_id == "turnover.minimum"]
    assert result.status == Status.UNABLE_TO_VERIFY
