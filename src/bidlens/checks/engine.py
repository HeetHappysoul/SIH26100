"""Every pass-or-flag decision. Plain code: no AI is called from here.

Each check returns one of four answers. "Unable to verify" is used whenever
something is missing or a portal is silent, so a gap can never turn green.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date

from bidlens import ids
from bidlens.portals import PortalReply, PortalResult, Portals, UdyamRecord
from bidlens.schemas import (
    BidderFolder,
    CheckResult,
    DocType,
    Evidence,
    Extracted,
    GSTCertificate,
    PANCard,
    Severity,
    Status,
    TenderRules,
    TurnoverCertificate,
    UdyamCertificate,
)
from bidlens.visible import Difference

from .parse import (
    NameMatch,
    compare_names,
    financial_year_of,
    parse_amount,
    parse_year,
    same_address,
    show_rupees,
)

MSE_TYPES = ("MICRO", "SMALL")
YEARS_OF_GRACE = 3  # S.O. 4926(E), 18 October 2022


_MOST_SHOWN = 5  # differences quoted for one file


@dataclass
class Case:
    """Everything the checks may look at for one bidder."""

    folder: BidderFolder
    rules: TenderRules
    portals: Portals
    as_of: date
    rule_problems: list[str] = field(default_factory=list)
    unreadable_files: list[str] = field(default_factory=list)
    scanned_files: list[str] = field(default_factory=list)
    unclear_files: list[str] = field(default_factory=list)
    differences: list[Difference] = field(default_factory=list)

    @property
    def gst(self) -> list[GSTCertificate]:
        return self.folder.of_type(DocType.GST_CERTIFICATE)

    @property
    def pan_cards(self) -> list[PANCard]:
        return self.folder.of_type(DocType.PAN_CARD)

    @property
    def udyam(self) -> list[UdyamCertificate]:
        return self.folder.of_type(DocType.UDYAM_CERTIFICATE)

    @property
    def turnover(self) -> list[TurnoverCertificate]:
        return self.folder.of_type(DocType.TURNOVER_CERTIFICATE)

    def stated_pans(self) -> list[tuple[str, Evidence]]:
        """Every PAN the bidder's own documents give, with where it was found."""
        found = []
        for cert in self.gst:
            if _usable(cert.gstin) and ids.is_gstin_shape(cert.gstin.value):
                pan = ids.pan_in_gstin(cert.gstin.value)
                found.append((pan, _cite(cert, cert.gstin)))
        for doc in [*self.pan_cards, *self.turnover]:
            if _usable(doc.pan) and ids.is_pan(doc.pan.value):
                found.append((doc.pan.value, _cite(doc, doc.pan)))
        return found


# --- Small helpers ---


def _usable(value: Extracted) -> bool:
    """A value without a quote and page can't be shown to an officer."""
    return bool(value.found and value.quote and value.quote.strip() and value.page)


def _cite(doc, value: Extracted) -> Evidence:
    return Evidence(source=doc.source_file, page=value.page, quote=value.quote)


def _rule(case: Case, name: str) -> list[Evidence]:
    source = case.rules.sources.get(name)
    if source is None:
        return []
    return [Evidence(source="tender", page=source.page, quote=source.quote)]


def _portal(reply: PortalReply, text: str) -> Evidence:
    return Evidence(source=f"portal:{reply.portal}", quote=text)


def _pass(check: str, message: str, *evidence: Evidence) -> CheckResult:
    return CheckResult(
        check_id=check, status=Status.PASS, message=message, evidence=list(evidence)
    )


def _flag(
    check: str,
    severity: Severity,
    message: str,
    *evidence: Evidence,
    rule: str | None = None,
) -> CheckResult:
    return CheckResult(
        check_id=check,
        status=Status.FLAG,
        severity=severity,
        message=message,
        evidence=list(evidence),
        rule_ref=rule,
    )


def _unable(check: str, message: str, *evidence: Evidence) -> CheckResult:
    return CheckResult(
        check_id=check,
        status=Status.UNABLE_TO_VERIFY,
        message=message,
        evidence=list(evidence),
    )


def _skip(check: str, message: str) -> CheckResult:
    return CheckResult(check_id=check, status=Status.NOT_APPLICABLE, message=message)


def _label(doc_type: DocType) -> str:
    return {
        DocType.GST_CERTIFICATE: "GST certificate",
        DocType.PAN_CARD: "PAN card",
        DocType.UDYAM_CERTIFICATE: "Udyam certificate",
        DocType.TURNOVER_CERTIFICATE: "turnover certificate",
    }[doc_type]


# --- The checks ---


def check_tender_rules(case: Case) -> Iterator[CheckResult]:
    for problem in case.rule_problems:
        yield _unable("tender.rules", problem)


def check_required_documents(case: Case) -> Iterator[CheckResult]:
    check = "documents.required"
    names = [d.source_file for d in case.folder.documents]
    names += case.folder.unrecognised_files
    listing = Evidence(
        source=f"folder:{case.folder.bidder_id}",
        quote="Files received: " + (", ".join(sorted(names)) or "none"),
    )
    others = ""
    if case.folder.unrecognised_files:
        unknown = ", ".join(sorted(case.folder.unrecognised_files))
        others = f" BidLens did not recognise: {unknown}."
    for name in case.unreadable_files:
        yield _unable(check, f"{name} could not be read.", listing)
    for doc_type in case.rules.required_docs:
        found = case.folder.of_type(doc_type)
        rule = _rule(case, "required_docs")
        if found:
            names = ", ".join(d.source_file for d in found)
            message = f"The {_label(doc_type)} was submitted: {names}."
            yield _pass(check, message, listing, *rule)
        elif case.unreadable_files:
            yield _unable(
                check,
                f"No {_label(doc_type)} was recognised, but some files could not be "
                "read.",
                listing,
            )
        else:
            yield _flag(
                check,
                Severity.RED,
                f"The tender asks for a {_label(doc_type)}. None was found.{others}",
                listing,
                *rule,
                rule="required_docs",
            )


def check_id_formats(case: Case) -> Iterator[CheckResult]:
    for cert in case.gst:
        yield _allow_for_scan(case, cert, _gstin_format(cert))
    for doc in [*case.pan_cards, *case.turnover]:
        result = _simple_format("pan.format", "PAN", doc, doc.pan, ids.is_pan)
        yield _allow_for_scan(case, doc, result)
    for cert in case.udyam:
        result = _simple_format(
            "udyam.format", "Udyam number", cert, cert.udyam_number, ids.is_udyam
        )
        yield _allow_for_scan(case, cert, result)


def _allow_for_scan(case: Case, doc, result: CheckResult) -> CheckResult:
    """On a scan, a broken ID may only be a misread one: an I looks like a 1. The
    bidder isn't blamed for that, so a person compares it with the picture."""
    if result.status != Status.FLAG or doc.source_file not in case.scanned_files:
        return result
    message = f"{result.message} The file is a scan, so it may also be misread."
    return _flag(result.check_id, Severity.AMBER, message, *result.evidence)


def check_scans(case: Case) -> Iterator[CheckResult]:
    for name in case.unclear_files:
        yield _unable(
            "documents.scan", f"A number in the scan {name} is unclear. Please read it."
        )


def check_visible_text(case: Case) -> Iterator[CheckResult]:
    """Never green: the officer and BidLens may be looking at different values. A few
    other words only matter where BidLens uses them, as in a company name."""
    used: dict[str, list[str]] = {}
    for doc in case.folder.documents:
        values = [value for _, value in doc if isinstance(value, Extracted)]
        used.setdefault(doc.source_file, []).extend(v.value for v in values if v.value)
    important = [
        d
        for d in case.differences
        if not d.few_words or any(map(d.touches, used.get(d.file, [])))
    ]
    for name in dict.fromkeys(d.file for d in important):
        found = [d for d in important if d.file == name]
        more = f" {len(found) - 1} more like this." if len(found) > 1 else ""
        evidence = [
            Evidence(source=name, page=d.page, quote=d.stored or d.shown)
            for d in found[:_MOST_SHOWN]
        ]
        message = found[0].in_words() + more
        yield _flag("documents.visible", Severity.AMBER, message, *evidence)


def _gstin_format(cert: GSTCertificate) -> CheckResult:
    check, value = "gstin.format", cert.gstin
    if not _usable(value):
        return _unable(check, "The GSTIN could not be read from the certificate.")
    evidence = _cite(cert, value)
    if not ids.is_gstin_shape(value.value):
        message = f"{value.value} is not in GSTIN format."
        return _flag(check, Severity.RED, message, evidence)
    expected = ids.gstin_check_digit(value.value[:14])
    if value.value[14] != expected:
        return _flag(
            check,
            Severity.RED,
            f"The GSTIN ends in {value.value[14]}, but its check digit should be "
            f"{expected}. It was mistyped or altered.",
            evidence,
        )
    return _pass(check, "The GSTIN format and check digit are correct.", evidence)


def _simple_format(check: str, label: str, doc, value: Extracted, rule) -> CheckResult:
    if not _usable(value):
        return _unable(check, f"The {label} could not be read in {doc.source_file}.")
    evidence = _cite(doc, value)
    if rule(value.value):
        return _pass(check, f"The {label} format is correct.", evidence)
    message = f"{value.value} is not in {label} format."
    return _flag(check, Severity.RED, message, evidence)


def check_pans_agree(case: Case) -> Iterator[CheckResult]:
    """The PAN inside the GSTIN must be the PAN on the other documents."""
    check = "pan.gstin_match"
    readable = [
        c for c in case.gst if _usable(c.gstin) and ids.is_gstin_shape(c.gstin.value)
    ]
    others = [*case.pan_cards, *case.turnover]
    if not readable:
        if case.gst and others:
            yield _unable(check, "There is no readable GSTIN to compare PANs with.")
        return
    cert = readable[0]
    expected = ids.pan_in_gstin(cert.gstin.value)
    for doc in others:
        if not _usable(doc.pan):
            yield _unable(check, f"The PAN in {doc.source_file} could not be read.")
            continue
        evidence = [_cite(cert, cert.gstin), _cite(doc, doc.pan)]
        if doc.pan.value == expected:
            message = f"The PAN in {doc.source_file} matches the PAN in the GSTIN."
            yield _pass(check, message, *evidence)
        else:
            yield _flag(
                check,
                Severity.RED,
                f"The GSTIN contains PAN {expected}, but {doc.source_file} shows "
                f"{doc.pan.value}.",
                *evidence,
            )


def names_in(case: Case) -> list[tuple[object, Extracted]]:
    """The company name on each document. The GST certificate comes first."""
    return [
        *((d, d.legal_name) for d in case.gst),
        *((d, d.name) for d in case.pan_cards),
        *((d, d.enterprise_name) for d in case.udyam),
        *((d, d.company_name) for d in case.turnover),
    ]


def check_names_agree(case: Case) -> Iterator[CheckResult]:
    check = "name.match"
    named = names_in(case)
    readable = [(doc, name) for doc, name in named if _usable(name)]
    for doc, name in named:
        if not _usable(name):
            yield _unable(check, f"No company name could be read in {doc.source_file}.")
    if not readable:
        return
    main_doc, main = readable[0]
    for doc, name in readable[1:]:
        evidence = [_cite(main_doc, main), _cite(doc, name)]
        match compare_names(main.value, name.value):
            case NameMatch.SAME:
                message = f"The company name in {doc.source_file} matches."
                yield _pass(check, message, *evidence)
            case NameMatch.SIMILAR:
                yield _flag(
                    check,
                    Severity.AMBER,
                    f'"{main.value}" and "{name.value}" are spelt differently.',
                    *evidence,
                )
            case NameMatch.OTHER_FORM:
                yield _flag(
                    check,
                    Severity.RED,
                    f'"{main.value}" and "{name.value}" have different legal forms, so '
                    "they are separate entities.",
                    *evidence,
                )
            case NameMatch.DIFFERENT:
                yield _flag(
                    check,
                    Severity.RED,
                    f'{doc.source_file} names "{name.value}", not "{main.value}".',
                    *evidence,
                )


def check_addresses_agree(case: Case) -> Iterator[CheckResult]:
    check = "address.match"
    if not case.gst or not case.udyam:
        yield _skip(check, "Needs both a GST and a Udyam certificate.")
        return
    gst, udyam = case.gst[0], case.udyam[0]
    if not _usable(gst.address) or not _usable(udyam.address):
        yield _unable(check, "An address could not be read.")
        return
    evidence = [_cite(gst, gst.address), _cite(udyam, udyam.address)]
    if same_address(gst.address.value, udyam.address.value):
        yield _pass(check, "The GST and Udyam addresses match.", *evidence)
    else:
        yield _flag(
            check,
            Severity.AMBER,
            "The GST and Udyam addresses differ. A company may have several sites.",
            *evidence,
        )


def check_gst_portal(case: Case) -> Iterator[CheckResult]:
    check = "portal.gst"
    for cert in case.gst:
        if not _usable(cert.gstin):
            yield _unable(check, "There is no readable GSTIN to look up.")
            continue
        printed = _cite(cert, cert.gstin)
        reply = case.portals.gst(cert.gstin.value)
        if reply.result == PortalResult.UNAVAILABLE:
            yield _unable(check, "The GST portal did not answer.", printed)
            continue
        if reply.result == PortalResult.NOT_FOUND:
            found = _portal(reply, f"No record for {reply.query}")
            message = "The GST portal has no record of this GSTIN."
            yield _flag(check, Severity.RED, message, printed, found)
            continue
        record = reply.records[0]
        found = _portal(
            reply,
            f"{record.gstin}: {record.legal_name}, {record.status} since "
            f"{record.status_since:%d %b %Y}",
        )
        if record.status.upper() != "ACTIVE":
            yield _flag(
                check,
                Severity.RED,
                f"The certificate looks fine, but the GST portal says the registration "
                f"is {record.status.lower()} since {record.status_since:%d %b %Y}.",
                printed,
                found,
            )
        elif not _usable(cert.legal_name):
            message = "The registered name could not be compared with the certificate."
            yield _unable(check, message, printed, found)
        elif compare_names(record.legal_name, cert.legal_name.value) != NameMatch.SAME:
            yield _flag(
                check,
                Severity.RED,
                f'The GST portal gives this GSTIN to "{record.legal_name}".',
                _cite(cert, cert.legal_name),
                found,
            )
        else:
            message = "The GST registration is active."
            yield _pass(check, message, printed, found)


def _udyam_text(record: UdyamRecord) -> str:
    history = ", ".join(f"{y.year} {y.enterprise_type}" for y in record.classification)
    return (
        f"{record.udyam_number}: {record.enterprise_name}, PAN {record.pan}, "
        f"{record.major_activity}, {history}"
    )


def check_udyam_portal(case: Case) -> Iterator[CheckResult]:
    check = "portal.udyam"
    if not case.udyam:
        yield _skip(check, "No Udyam certificate was submitted.")
    pans = {pan for pan, _ in case.stated_pans()}
    for cert in case.udyam:
        if not _usable(cert.udyam_number):
            yield _unable(check, "There is no readable Udyam number to look up.")
            continue
        printed = _cite(cert, cert.udyam_number)
        reply = case.portals.udyam(cert.udyam_number.value)
        if reply.result == PortalResult.UNAVAILABLE:
            yield _unable(check, "The Udyam portal did not answer.", printed)
            continue
        if reply.result == PortalResult.NOT_FOUND:
            found = _portal(reply, f"No record for {reply.query}")
            message = "The Udyam portal has no record of this number."
            yield _flag(check, Severity.RED, message, printed, found)
            continue
        record = reply.records[0]
        found = _portal(reply, _udyam_text(record))
        if not pans:
            message = "There is no readable PAN to compare with the Udyam record."
            yield _unable(check, message, printed, found)
        elif record.pan not in pans:
            yield _flag(
                check,
                Severity.RED,
                f'This Udyam number belongs to "{record.enterprise_name}", which has a '
                "different PAN.",
                printed,
                found,
            )
        else:
            message = "The Udyam registration belongs to this bidder."
            yield _pass(check, message, printed, found)
            yield _udyam_class(cert, record, found)


def _udyam_class(
    cert: UdyamCertificate, record: UdyamRecord, found: Evidence
) -> CheckResult:
    """Is the size printed on the certificate still the current one?"""
    check = "portal.udyam_class"
    if not _usable(cert.enterprise_type) or not record.classification:
        return _unable(check, "The enterprise size could not be compared.", found)
    printed = _cite(cert, cert.enterprise_type)
    claimed, latest = cert.enterprise_type.value, record.classification[-1]
    if claimed.upper() == latest.enterprise_type.upper():
        return _pass(check, f"The enterprise is {claimed} today.", printed, found)
    if not _usable(cert.classification_year):
        message = "The certificate's classification year could not be read."
        return _unable(check, message, printed, found)
    history = {y.year: y.enterprise_type.upper() for y in record.classification}
    if history.get(cert.classification_year.value) == claimed.upper():
        return _flag(
            check,
            Severity.AMBER,
            f"The certificate is out of date. It says {claimed}, but the enterprise is "
            f"{latest.enterprise_type} for {latest.year}.",
            printed,
            found,
        )
    return _flag(
        check,
        Severity.RED,
        f"The certificate says {claimed}. The Udyam portal never recorded that size "
        "for that year.",
        printed,
        found,
    )


def check_debarment(case: Case) -> Iterator[CheckResult]:
    check = "debarment"
    required = case.rules.check_debarment
    if not required:
        yield _skip(check, "No debarment condition was found in this tender.")
    pans = dict(case.stated_pans())
    if not pans and required:
        yield _unable(check, "There is no readable PAN to search the debarment list.")
    for pan, printed in pans.items():
        reply = case.portals.debarment(pan)
        if reply.result == PortalResult.UNAVAILABLE:
            if required:
                yield _unable(check, "The debarment list did not answer.", printed)
            continue
        active = [r for r in reply.records if r.start <= case.as_of <= r.end]
        if active:
            ban = active[0]
            yield _flag(
                check,
                Severity.RED if required else Severity.AMBER,
                f"Debarred by {ban.authority} until {ban.end:%d %b %Y}."
                + ("" if required else " Check whether this tender allows that."),
                printed,
                _portal(
                    reply,
                    f"{ban.name}, PAN {ban.pan}, {ban.start:%d %b %Y} to "
                    f"{ban.end:%d %b %Y}",
                ),
                *_rule(case, "check_debarment"),
                rule="check_debarment",
            )
            continue
        if not required:
            continue
        past = f" {len(reply.records)} past ban(s) have ended." if reply.records else ""
        found = _portal(reply, f"No ban in force for PAN {pan}.{past}")
        yield _pass(check, f"No debarment is in force.{past}", printed, found)


def check_turnover(case: Case) -> Iterator[CheckResult]:
    check, minimum = "turnover.minimum", case.rules.min_avg_turnover_inr
    if minimum is None:
        yield _skip(check, "This tender sets no minimum turnover.")
        return
    rule = _rule(case, "min_avg_turnover_inr")
    if not case.turnover:
        # A missing required document is flagged by its own check.
        yield _unable(check, "There is no turnover certificate to check.", *rule)
        return
    for cert in case.turnover:
        average, problem, evidence = _average_turnover(cert, case)
        if average is None:
            yield _unable(check, problem, *evidence, *rule)
        elif average >= minimum:
            yield _pass(
                check,
                f"Average turnover is {show_rupees(average)}. The minimum is "
                f"{show_rupees(minimum)}.",
                *evidence,
                *rule,
            )
        else:
            short = (
                f"Average turnover is {show_rupees(average)}, below the minimum of "
                f"{show_rupees(minimum)}."
            )
            yield _below_minimum(case, check, short, [*evidence, *rule])


def _average_turnover(
    cert: TurnoverCertificate, case: Case
) -> tuple[int | None, str, list[Evidence]]:
    amounts: dict[int, int] = {}
    evidence = []
    proof: dict[int, Evidence] = {}
    for row in cert.turnover_by_year:
        if not _usable(row.financial_year) or not _usable(row.amount):
            return None, "A turnover row could not be read.", evidence
        evidence.append(_cite(cert, row.amount))
        year = parse_year(row.financial_year.value)
        amount = parse_amount(row.amount.value)
        if year is None or amount is None:
            unclear = f"{row.financial_year.value}: {row.amount.value}"
            return None, f'The turnover "{unclear}" is unclear.', evidence
        if amounts.get(year, amount) != amount:
            both = [proof[year], _cite(cert, row.amount)]
            text = (
                f"The certificate gives two figures for {row.financial_year.value}: "
                f"{show_rupees(amounts[year])} and {show_rupees(amount)}."
            )
            return None, text, both
        amounts[year], proof[year] = amount, _cite(cert, row.amount)
    last = financial_year_of(case.as_of) - 1
    wanted = [last - i for i in range(case.rules.turnover_years)]
    missing = [y for y in wanted if y not in amounts]
    if missing:
        text = ", ".join(f"{y}-{(y + 1) % 100:02d}" for y in sorted(missing))
        return None, f"The certificate has no turnover for {text}.", evidence
    return sum(amounts[y] for y in wanted) // len(wanted), "", evidence


def _below_minimum(
    case: Case, check: str, short: str, evidence: list[Evidence]
) -> CheckResult:
    exempt, reason, proof = _mse_exemption(case)
    evidence = [*evidence, *proof]
    if exempt is True:
        return _pass(check, f"{short} {reason}", *evidence)
    if exempt is None:
        return _unable(check, f"{short} {reason}", *evidence)
    if case.rules.startup_exempt:
        return _unable(
            check,
            f"{short} {reason} Recognised startups are exempt here, and BidLens can't "
            "check startup status.",
            *evidence,
            *_rule(case, "startup_exempt"),
        )
    if "startup_exempt" in case.rules.changed:
        return _unable(
            check,
            f"{short} {reason} A later clause changes the rule for startups. "
            "Please read it.",
            *evidence,
            *_rule(case, "startup_exempt"),
        )
    return _flag(
        check,
        Severity.RED,
        f"{short} {reason}",
        *evidence,
        rule="min_avg_turnover_inr",
    )


# Code can prove that a yes/no clause is there, but not that the AI understood it. A
# clause that was changed later is the easiest to get wrong, so when it decides the
# result, the officer reads it.
CHANGED_MSE_RULE = "A later clause changes the rule for MSEs. Please read it."


def _mse_exemption(case: Case) -> tuple[bool | None, str, list[Evidence]]:
    """True: exempt. False: not exempt. None: an officer has to look."""
    if not case.rules.mse_exempt:
        rule = _rule(case, "mse_exempt")
        if "mse_exempt" in case.rules.changed:
            return None, CHANGED_MSE_RULE, rule
        return False, "This tender gives MSEs no exemption.", rule
    if not case.udyam or not _usable(case.udyam[0].udyam_number):
        return False, "No Udyam certificate supports an exemption.", []
    reply = case.portals.udyam(case.udyam[0].udyam_number.value)
    if reply.result == PortalResult.UNAVAILABLE:
        return None, "The MSE exemption can't be checked: no portal answer.", []
    if reply.result == PortalResult.NOT_FOUND:
        found = _portal(reply, f"No record for {reply.query}")
        return False, "The Udyam number is not valid, so no exemption applies.", [found]
    record = reply.records[0]
    proof = [_portal(reply, _udyam_text(record)), *_rule(case, "mse_exempt")]
    if record.pan not in {pan for pan, _ in case.stated_pans()}:
        return False, "The Udyam registration belongs to someone else.", proof
    activity = record.major_activity.upper()
    if activity == "TRADING":
        return False, "Traders are outside the MSE procurement policy.", proof
    if activity != "MANUFACTURING":
        return None, f"Major activity is {activity.lower()}, not manufacturing.", proof
    sizes = [y.enterprise_type.upper() for y in record.classification]
    if sizes and sizes[-1] in MSE_TYPES:
        if "mse_exempt" in case.rules.changed:
            return None, CHANGED_MSE_RULE, proof
        return True, "It is exempt as a Micro or Small manufacturer.", proof
    was_mse = any(size in MSE_TYPES for size in sizes[:-1])
    if was_mse and record.moved_up_on:
        until = _years_later(record.moved_up_on, YEARS_OF_GRACE)
        if case.as_of <= until:
            return (
                None,
                f"It is no longer an MSE, but may keep MSE benefits until "
                f"{until:%d %b %Y}.",
                proof,
            )
    return False, "It is not a Micro or Small enterprise.", proof


def _years_later(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February
        return day.replace(year=day.year + years, day=28)


CHECKS = (
    check_tender_rules,
    check_required_documents,
    check_scans,
    check_visible_text,
    check_id_formats,
    check_pans_agree,
    check_names_agree,
    check_addresses_agree,
    check_gst_portal,
    check_udyam_portal,
    check_turnover,
    check_debarment,
)


def run_checks(case: Case) -> list[CheckResult]:
    results: Iterable[Iterator[CheckResult]] = (check(case) for check in CHECKS)
    return [result for group in results for result in group]
