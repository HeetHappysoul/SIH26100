import pytest
from pydantic import ValidationError

from bidlens.schemas import (
    BidderReport,
    CheckResult,
    Evidence,
    Severity,
    Status,
    Verdict,
)

EV = [
    Evidence(
        source="gst_certificate.pdf",
        page=1,
        quote="Registration Number: 33AAKCK4821M1ZB",
    )
]


def ok(cid="gst.checksum"):
    return CheckResult(check_id=cid, status=Status.PASS, message="ok", evidence=EV)


def flag(sev, cid="pan.consistency"):
    return CheckResult(
        check_id=cid, status=Status.FLAG, severity=sev, message="mismatch", evidence=EV
    )


def unable(cid="portal.gst"):
    return CheckResult(
        check_id=cid, status=Status.UNABLE_TO_VERIFY, message="GST portal timed out"
    )


# --- CheckResult rules ---
def test_a_pass_needs_evidence():
    with pytest.raises(ValidationError):
        CheckResult(check_id="x", status=Status.PASS, message="trust me")


def test_a_flag_needs_a_severity():
    with pytest.raises(ValidationError):
        CheckResult(check_id="x", status=Status.FLAG, message="bad", evidence=EV)


def test_only_flags_have_a_severity():
    with pytest.raises(ValidationError):
        CheckResult(
            check_id="x",
            status=Status.PASS,
            severity=Severity.AMBER,
            message="ok",
            evidence=EV,
        )


def test_unable_to_verify_needs_no_evidence():
    assert unable().status == Status.UNABLE_TO_VERIFY


# --- Verdict rules ---
def test_all_pass_is_green():
    assert (
        BidderReport(bidder_id="b", checks=[ok(), ok("pan.format")]).verdict
        == Verdict.GREEN
    )


def test_any_red_flag_is_red():
    assert (
        BidderReport(
            bidder_id="b", checks=[ok(), flag(Severity.AMBER), flag(Severity.RED)]
        ).verdict
        == Verdict.RED
    )


def test_amber_flag_is_amber():
    assert (
        BidderReport(bidder_id="b", checks=[ok(), flag(Severity.AMBER)]).verdict
        == Verdict.AMBER
    )


def test_unable_to_verify_is_never_green():
    assert BidderReport(bidder_id="b", checks=[ok(), unable()]).verdict == Verdict.AMBER


def test_not_applicable_is_ignored():
    na = CheckResult(
        check_id="msme.exemption", status=Status.NOT_APPLICABLE, message="no MSE claim"
    )
    assert BidderReport(bidder_id="b", checks=[ok(), na]).verdict == Verdict.GREEN


def test_no_checks_is_not_green():
    assert BidderReport(bidder_id="b").verdict == Verdict.AMBER


def test_verdict_cannot_be_set_from_outside():
    with pytest.raises(ValidationError):
        BidderReport(bidder_id="b", checks=[flag(Severity.RED)], verdict="green")


def test_only_not_applicable_checks_is_not_green():
    na = CheckResult(check_id="x", status=Status.NOT_APPLICABLE, message="n/a")
    assert BidderReport(bidder_id="b", checks=[na]).verdict == Verdict.AMBER


@pytest.mark.parametrize(
    "blank", [{"source": " ", "quote": "x"}, {"source": "a.pdf", "quote": " "}]
)
def test_blank_evidence_is_rejected(blank):
    with pytest.raises(ValidationError):
        Evidence(**blank)
