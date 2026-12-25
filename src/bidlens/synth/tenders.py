"""Five long tender packs, each with a later clause that changes an earlier rule."""

from dataclasses import dataclass
from random import Random

from bidlens.schemas import DocType, Extracted, RuleSource, TenderRules

from .companies import LAKH
from .sheet import Sheet
from .tender_text import BOILERPLATE, SCHEDULES

GST, PAN = DocType.GST_CERTIFICATE, DocType.PAN_CARD
UDYAM, TURNOVER = DocType.UDYAM_CERTIFICATE, DocType.TURNOVER_CERTIFICATE


@dataclass
class TenderSpec:
    tender_id: str
    split: str
    bid_number: str
    item: str
    quantity: int
    min_turnover: int
    mse_exempt: bool
    startup_exempt: bool
    required: list[DocType]
    turnover_clause: str
    mse_clause: str
    startup_clause: str
    docs_clause: str
    debarment_clause: str
    amends: str
    amendment: str


# Each clause is (title, text). `amends` names the rule the later clause changes.
SPECS = [
    TenderSpec(
        tender_id="tender_1",
        split="dev",
        bid_number="GEM/2026/B/7100001",
        item="Gate Valves, Cast Steel, 6 inch, Class 300",
        quantity=50,
        min_turnover=150 * LAKH,
        mse_exempt=True,
        startup_exempt=False,
        required=[GST, PAN, TURNOVER],
        turnover_clause="The Bidder's average annual turnover over the last three "
        "financial years shall not be less than Rs. 1.20 Crore.",
        mse_clause="Micro and Small Enterprises holding a valid Udyam registration are "
        "exempt from the turnover condition, provided they make the offered goods.",
        startup_clause="No relaxation of the turnover condition is given to startups.",
        docs_clause="The offer shall include the GST registration certificate, the PAN "
        "card and a turnover certificate from a Chartered Accountant.",
        debarment_clause="A Bidder that is debarred or blacklisted by any government "
        "body on the closing date is not eligible.",
        amends="min_avg_turnover_inr",
        amendment="The minimum average annual turnover stated in the eligibility "
        "section is revised to Rs. 1.50 Crore. All else in that section stands.",
    ),
    TenderSpec(
        tender_id="tender_2",
        split="dev",
        bid_number="GEM/2026/B/7100002",
        item="Centrifugal Pump Sets, 30 kW",
        quantity=12,
        min_turnover=300 * LAKH,
        mse_exempt=False,
        startup_exempt=False,
        required=[GST, PAN, TURNOVER, UDYAM],
        turnover_clause="Bidders must show a mean yearly turnover of at least INR "
        "3,00,00,000 across the three financial years before this bid.",
        mse_clause="The turnover condition applies in full to Micro and Small "
        "Enterprises. No relaxation is given.",
        startup_clause="The turnover condition applies in full to startups as well.",
        docs_clause="Upload these with the offer: GST certificate, PAN card, and the "
        "CA's certificate of turnover.",
        debarment_clause="Offers from firms under a current holiday listing, "
        "suspension or ban by a public authority shall not be considered.",
        amends="required_docs",
        amendment="In addition to the papers listed earlier, every Bidder shall upload "
        "its Udyam registration certificate with the offer.",
    ),
    TenderSpec(
        tender_id="tender_3",
        split="test",
        bid_number="GEM/2026/B/7100003",
        item="Armoured Power Cable, 3.5 Core, 95 sq mm",
        quantity=4000,
        min_turnover=250 * LAKH,
        mse_exempt=True,
        startup_exempt=True,
        required=[GST, PAN, TURNOVER],
        turnover_clause="Financial capacity: annual sales, averaged over the preceding "
        "three financial years, shall be 250 Lakh rupees or more.",
        mse_clause="A Micro or Small Enterprise that manufactures the item and holds "
        "Udyam registration need not meet the financial capacity condition.",
        startup_clause="Startups shall meet the financial capacity condition like any "
        "other Bidder.",
        docs_clause="Each offer shall carry proof of GST registration, a copy of the "
        "PAN card, and a Chartered Accountant's statement of annual sales.",
        debarment_clause="The Bidder shall not be on any list of banned firms kept by "
        "a Ministry or public sector company when bids close.",
        amends="startup_exempt",
        amendment="The earlier position on startups is withdrawn. Startups recognised "
        "by DPIIT are exempt from the financial capacity condition.",
    ),
    TenderSpec(
        tender_id="tender_4",
        split="test",
        bid_number="GEM/2026/B/7100004",
        item="Industrial Safety Helmets with Ratchet Harness",
        quantity=2500,
        min_turnover=80 * LAKH,
        mse_exempt=True,
        startup_exempt=False,
        required=[GST, PAN, TURNOVER],
        turnover_clause="To qualify, a firm needs an average turnover of 80 Lakh or "
        "above in the last three completed financial years.",
        mse_clause="All firms, including Micro and Small Enterprises, shall satisfy "
        "the turnover condition.",
        startup_clause="Startup status does not relax the turnover condition.",
        docs_clause="Documents to submit: (a) GST certificate; (b) PAN card; (c) "
        "turnover certificate issued by a CA.",
        debarment_clause="Firms currently blacklisted by the Central Government, a "
        "State Government or a public undertaking cannot take part.",
        amends="mse_exempt",
        amendment="The clause applying the turnover condition to all firms is replaced. "
        "Micro and Small Enterprises that manufacture the item are now exempt from it.",
    ),
    TenderSpec(
        tender_id="tender_5",
        split="test",
        bid_number="GEM/2026/B/7100005",
        item="Spiral Wound Gaskets, Assorted Sizes",
        quantity=1800,
        min_turnover=180 * LAKH,
        mse_exempt=False,
        startup_exempt=False,
        required=[GST, PAN, TURNOVER],
        turnover_clause="The average of the Bidder's turnover for the three most recent "
        "financial years shall be Rs. 2,20,00,000 or higher.",
        mse_clause="Micro and Small Enterprises receive no exemption from the turnover "
        "condition in this bid.",
        startup_clause="Startups receive no exemption from the turnover condition in "
        "this bid.",
        docs_clause="The Bidder shall attach its GST registration certificate, PAN "
        "card, and turnover certificate signed by a Chartered Accountant.",
        debarment_clause="Participation is barred for any firm whose debarment by a "
        "government department is in force on the closing date.",
        amends="min_avg_turnover_inr",
        amendment="After pre-bid queries, the turnover figure is lowered. Bidders now "
        "need an average of Rs. 1,80,00,000 instead of the figure given earlier.",
    ),
]


@dataclass
class RenderedTender:
    pdf: bytes
    page_count: int
    rules: TenderRules
    gold_clauses: dict[str, list[str]]  # rule -> clause numbers that settle it


def render_tender(spec: TenderSpec, rng: Random) -> RenderedTender:
    s = Sheet(rng, 11)
    s.font_name = "Helvetica"
    sources: dict[str, Extracted] = {}
    clause_of: dict[str, list[str]] = {}

    def clause(number: str, title: str, text: str, rule: str | None = None) -> None:
        s.keep_together(24)
        s.body_font(bold=True)
        s.multi_cell(0, 7, f"{number} {title}", new_x="LMARGIN", new_y="NEXT")
        s.line_of(text)
        s.ln(4)
        if rule:
            sources[rule] = Extracted(value=text, page=s.page_no(), quote=text)
            clause_of.setdefault(rule, []).append(number)

    s.title_line("Bid Document")
    bid_line = f"Bid Number: {spec.bid_number}"
    item_line = f"Item: {spec.item}"
    quantity_line = f"Total Quantity: {spec.quantity}"
    clause("1.1", "Bid identity", bid_line, "bid_number")
    clause("1.2", "Goods required", item_line, "item")
    clause("1.3", "Quantity", quantity_line, "quantity")
    clause("1.4", "Closing date", "Bids close on 1 December 2026 at 15:00 hours.")

    hidden = [
        ("Financial standing", spec.turnover_clause, "min_avg_turnover_inr"),
        ("Position of MSEs", spec.mse_clause, "mse_exempt"),
        ("Position of startups", spec.startup_clause, "startup_exempt"),
        ("Papers to be uploaded", spec.docs_clause, "required_docs"),
        ("Integrity of bidders", spec.debarment_clause, "check_debarment"),
    ]
    sections = [
        (name, [(title, text, None) for title, text in clauses])
        for name, clauses in BOILERPLATE.items()
    ]
    rng.shuffle(sections)
    # Spread the five rules through different sections.
    for (_, clauses), rule in zip(sections, hidden, strict=False):
        clauses.insert(rng.randrange(1, len(clauses) + 1), rule)
    for number, (name, clauses) in enumerate(sections, start=2):
        s.add_page()
        s.title_line(f"Section {number}: {name}")
        for i, (title, text, rule) in enumerate(clauses, start=1):
            clause(f"{number}.{i}", title, text, rule)

    for title, labels, rows in SCHEDULES:
        s.add_page()
        s.title_line(title)
        widths = [16, 62, 52, 44]
        s.row(["Line", "Particular", "Requirement", "Remarks"], widths, bold=True)
        for line in range(1, rows + rng.randrange(0, 20)):
            need = f"{rng.randrange(2, 900)} {rng.choice(['mm', 'bar', 'nos', 'kg'])}"
            remark = rng.choice(["Mandatory", "Preferred", "As per drawing"])
            s.row([str(line), rng.choice(labels), need, remark], widths)

    last = len(sections) + 2
    s.add_page()
    s.title_line(f"Section {last}: Buyer Added Terms")
    added = [
        ("Drawings", "One set of approved drawings shall accompany each lot.", None),
        ("Amendment", spec.amendment, spec.amends),
        ("Contact", "Queries shall be raised on the portal and not by phone.", None),
    ]
    for i, (title, text, rule) in enumerate(added, start=1):
        clause(f"{last}.{i}", title, text, rule)

    rules = TenderRules(
        bid_number=spec.bid_number,
        item=spec.item,
        quantity=spec.quantity,
        required_docs=spec.required,
        min_avg_turnover_inr=spec.min_turnover,
        turnover_years=3,
        mse_exempt=spec.mse_exempt,
        startup_exempt=spec.startup_exempt,
        check_debarment=True,
        sources={
            rule: RuleSource(page=found.page, quote=found.quote)
            for rule, found in sources.items()
        },
    )
    return RenderedTender(s.to_bytes(), s.page_no(), rules, clause_of)
