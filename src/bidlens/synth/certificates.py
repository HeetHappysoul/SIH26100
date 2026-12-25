"""Turns one bidder's facts into PDFs, in varied layouts.

The layouts are our own. They don't copy official certificate designs, and carry no
emblem, seal, signature or QR code.
"""

from dataclasses import dataclass, field
from datetime import date
from random import Random

from bidlens.schemas import (
    BidderDocument,
    DocType,
    Extracted,
    ExtractedId,
    GSTCertificate,
    PANCard,
    TurnoverCertificate,
    UdyamCertificate,
    YearAmount,
)

from .companies import Company
from .sheet import AMOUNT_STYLES, DATE_STYLES, Sheet, show_amount, show_date

_STYLES = ("inline", "table", "stacked")
PROSE_NAME = "We certify the turnover of {name} from its audited accounts."
PROSE_PAN = "The company holds PAN {pan}."
PROSE_YEAR = "For FY {year}, the turnover was {amount} and net profit {profit}."
_CA_NAMES = ["M. Iyer", "R. Sathe", "P. Banerjee", "S. Kulkarni", "D. Reddy"]


@dataclass
class Facts:
    """What the documents will SAY. Planting a fault means editing these."""

    gst_name: str
    gstin: str
    constitution: str
    gst_address: str
    gst_since: date
    pan_name: str
    pan: str
    incorporated: date
    udyam_name: str
    udyam: str
    udyam_type: str
    udyam_year: str
    activity: str
    udyam_address: str
    nic: str
    nic_text: str
    udyam_since: date
    turnover_name: str
    turnover_pan: str
    turnover: dict[str, int]
    extra_turnover_note: str = ""
    include: list[DocType] = field(default_factory=lambda: list(DocType))

    @classmethod
    def of(cls, c: Company) -> "Facts":
        return cls(
            gst_name=c.name,
            gstin=c.gstin,
            constitution=c.constitution,
            gst_address=c.address,
            gst_since=c.gst_since,
            pan_name=c.name,
            pan=c.pan,
            incorporated=c.incorporated,
            udyam_name=c.name,
            udyam=c.udyam,
            udyam_type=c.enterprise_type,
            udyam_year="2026-27",
            activity=c.activity,
            udyam_address=c.address,
            nic=c.nic,
            nic_text=c.nic_text,
            udyam_since=c.udyam_since,
            turnover_name=c.name,
            turnover_pan=c.pan,
            turnover=dict(c.turnover),
        )


@dataclass
class Rendered:
    pdf: bytes
    document: BidderDocument


def _id(sheet: Sheet, key: str) -> ExtractedId:
    return ExtractedId(**sheet.found[key].model_dump())


def _title(rng: Random, labels: dict[str, str], titles: list[str]) -> str:
    title = rng.choice(titles)
    return labels.get(title, title)


def _get(sheet: Sheet, key: str) -> Extracted:
    return sheet.found.get(key, Extracted())


def _gst(f: Facts, rng: Random, labels: dict[str, str]) -> Rendered:
    s = Sheet(rng, rng.choice([10, 11]), labels)
    style, dates = rng.choice(_STYLES), rng.choice(DATE_STYLES)
    since = show_date(f.gst_since, dates)
    s.title_line(
        _title(
            rng,
            labels,
            ["Goods and Services Tax: Registration Record", "GST Registration Details"],
        )
    )
    number_label = rng.choice(["Registration Number", "GSTIN", "GST Identification No"])
    s.pair(number_label, f.gstin, "gstin", style)
    s.pair("Legal Name", f.gst_name.upper(), "legal_name", style)
    if rng.random() < 0.6:
        trade = " ".join(f.gst_name.split()[:2]).upper()
        s.pair("Trade Name, if any", trade, "trade_name", style)
    s.pair("Constitution of Business", f.constitution, "constitution", style)
    s.pair("Address of Principal Place of Business", f.gst_address, "address", style)
    s.pair("Date of Liability", since, "date_of_liability", style)
    s.pair("Valid Until", "Not Applicable", "valid_to", style)
    s.pair("Type of Registration", "Regular", "registration_type", style)
    s.add_page()
    s.title_line("Annexure A: Additional Places of Business")
    s.line_of("Total number of additional places of business in the State: 0")
    s.title_line("Annexure B: Persons in Charge")
    s.pair("Name", rng.choice(["A. Raghavan", "K. Desai", "N. Menon"]), None, style)
    s.pair("Resident of State", f.gst_address.split(", ")[-2], None, style)
    return Rendered(
        s.to_bytes(),
        GSTCertificate(
            source_file="",
            page_count=s.page_no(),
            gstin=_id(s, "gstin"),
            legal_name=_get(s, "legal_name"),
            trade_name=_get(s, "trade_name"),
            constitution=_get(s, "constitution"),
            address=_get(s, "address"),
            date_of_liability=_get(s, "date_of_liability"),
            valid_to=_get(s, "valid_to"),
            registration_type=_get(s, "registration_type"),
        ),
    )


def _pan(f: Facts, rng: Random, labels: dict[str, str]) -> Rendered:
    s = Sheet(rng, 12, labels)
    style, dates = rng.choice(_STYLES), rng.choice(DATE_STYLES)
    s.title_line(
        _title(rng, labels, ["Permanent Account Number Card", "Income Tax: PAN Card"])
    )
    rows = [
        ("Name", f.pan_name.upper(), "name"),
        (
            rng.choice(["Date of Incorporation / Formation", "Date of Formation"]),
            show_date(f.incorporated, dates),
            "date",
        ),
        (rng.choice(["Permanent Account Number", "PAN"]), f.pan, "pan"),
    ]
    if rng.random() < 0.5:
        rows.reverse()
    for label, value, key in rows:
        s.pair(label, value, key, style)
    return Rendered(
        s.to_bytes(),
        PANCard(
            source_file="",
            page_count=s.page_no(),
            pan=_id(s, "pan"),
            name=_get(s, "name"),
            date_of_incorporation=_get(s, "date"),
        ),
    )


def _udyam(f: Facts, rng: Random, labels: dict[str, str]) -> Rendered:
    s = Sheet(rng, rng.choice([10, 11]), labels)
    style, dates = rng.choice(_STYLES), rng.choice(DATE_STYLES)
    s.title_line(
        _title(rng, labels, ["Udyam Registration Record", "MSME: Udyam Details"])
    )
    s.pair("Udyam Registration Number", f.udyam, "udyam", style)
    s.pair("Name of Enterprise", f.udyam_name.upper(), "name", style)
    s.line_of("Classification of the enterprise by year:")
    widths = [50, 50]
    heads = ["Classification Year", "Enterprise Type"]
    s.row([labels.get(head, head) for head in heads], widths, bold=True)
    s.row([f.udyam_year, f.udyam_type], widths)
    quote = f"{f.udyam_year} {f.udyam_type}"
    s.remember("year", f.udyam_year, quote)
    s.remember("type", f.udyam_type, quote)
    s.ln(3)
    s.pair("Major Activity", f.activity.upper(), "activity", style)
    s.pair("Official Address of Enterprise", f.udyam_address, "address", style)
    s.pair("Date of Udyam Registration", show_date(f.udyam_since, dates), "date", style)
    s.add_page()
    s.title_line("National Industry Classification Code(s)")
    s.line_of(f"{f.nic} {f.nic_text}", "nic", f.nic)
    return Rendered(
        s.to_bytes(),
        UdyamCertificate(
            source_file="",
            page_count=s.page_no(),
            udyam_number=_id(s, "udyam"),
            enterprise_name=_get(s, "name"),
            enterprise_type=_get(s, "type"),
            classification_year=_get(s, "year"),
            major_activity=_get(s, "activity"),
            address=_get(s, "address"),
            nic_code=_get(s, "nic"),
            date_of_registration=_get(s, "date"),
        ),
    )


def _turnover(f: Facts, rng: Random, labels: dict[str, str]) -> Rendered:
    s = Sheet(rng, 11, labels)
    amounts, dates = rng.choice(AMOUNT_STYLES), rng.choice(DATE_STYLES)
    ca, member = rng.choice(_CA_NAMES), f"{rng.randrange(100_000, 999_999)}"
    code = "".join(rng.choices("ABCDEFGHJKLMNPQRSTUVWXYZ", k=6))
    udin = f"26{member}{code}{rng.randrange(10_000):04d}"
    issued = show_date(date(2026, rng.randrange(8, 12), rng.randrange(1, 29)), dates)
    s.title_line(
        _title(rng, labels, ["Turnover Certificate", "To Whom It May Concern"])
    )
    prose = rng.random() < 0.5
    if prose:
        s.line_of(
            labels.get("prose name", PROSE_NAME).format(name=f.turnover_name),
            "name",
            f.turnover_name,
        )
        pan_line = labels.get("prose pan", PROSE_PAN).format(pan=f.turnover_pan)
        s.line_of(pan_line, "pan", f.turnover_pan)
    else:
        s.pair("Name of the Entity", f.turnover_name, "name", "inline")
        s.pair("PAN", f.turnover_pan, "pan", "inline")
    s.ln(3)
    years: list[YearAmount] = []
    profit = round(max(f.turnover.values()) * 0.07)
    widths = [45, 60, 60]
    if not prose:
        heads = ["Financial Year", "Turnover", "Net Profit"]
        s.row([labels.get(head, head) for head in heads], widths, bold=True)
    for year, amount in f.turnover.items():
        shown, gain = show_amount(amount, amounts), show_amount(profit, amounts)
        if prose:
            quote = labels.get("prose year", PROSE_YEAR).format(
                year=year, amount=shown, profit=gain
            )
            s.line_of(quote)
        else:
            s.row([year, shown, gain], widths)
            quote = f"{year} {shown}"
        page = s.page_no()
        years.append(
            YearAmount(
                financial_year=Extracted(value=year, page=page, quote=quote),
                amount=Extracted(value=shown, page=page, quote=quote),
            )
        )
    s.ln(3)
    if f.extra_turnover_note:
        s.line_of(f.extra_turnover_note)
    s.pair("UDIN", udin, "udin", "inline")
    s.line_of(f"Chartered Accountant: CA {ca}, Membership No. {member}")
    signed = f"Chartered Accountant: CA {ca}, Membership No. {member}"
    s.remember("ca", ca, signed)
    s.remember("member", member, signed)
    s.pair("Date of Issue", issued, "date", "inline")
    return Rendered(
        s.to_bytes(),
        TurnoverCertificate(
            source_file="",
            page_count=s.page_no(),
            company_name=_get(s, "name"),
            pan=_id(s, "pan"),
            turnover_by_year=years,
            udin=_id(s, "udin"),
            ca_name=_get(s, "ca"),
            ca_membership_no=_id(s, "member"),
            date_of_issue=_get(s, "date"),
        ),
    )


def brochure(name: str, rng: Random) -> bytes:
    s = Sheet(rng, 11)
    s.title_line("Company Brochure")
    s.line_of(f"{name} serves industrial customers across India.")
    s.line_of("Our team offers design support, fast delivery and local service.")
    return s.to_bytes()


_RENDERERS = {
    DocType.GST_CERTIFICATE: _gst,
    DocType.PAN_CARD: _pan,
    DocType.UDYAM_CERTIFICATE: _udyam,
    DocType.TURNOVER_CERTIFICATE: _turnover,
}


# Wording that appears only in the test split. Whoever tunes a prompt or a regex on
# the development split has never seen it, as would happen with real documents.
NEW_WORDING = {
    "Registration Number": "GST Reg. No.",
    "GSTIN": "GST Reg. No.",
    "GST Identification No": "GST Reg. No.",
    "Legal Name": "Registered Name of the Taxpayer",
    "Constitution of Business": "Type of Entity",
    "Address of Principal Place of Business": "Main Business Premises",
    "Date of Liability": "Registration Effective From",
    "Name": "Name of the Holder",
    "Date of Incorporation / Formation": "Incorporated On",
    "Date of Formation": "Incorporated On",
    "Permanent Account Number": "PAN No.",
    "Udyam Registration Number": "Udyam No.",
    "Name of Enterprise": "Enterprise",
    "Major Activity": "Nature of Activity",
    "Official Address of Enterprise": "Location of Unit",
    "Date of Udyam Registration": "Registered On",
    "Name of the Entity": "Client",
    "Date of Issue": "Certified On",
}


def render(
    doc_type: DocType, facts: Facts, rng: Random, labels: dict[str, str] | None = None
) -> Rendered:
    return _RENDERERS[doc_type](facts, rng, labels or {})
