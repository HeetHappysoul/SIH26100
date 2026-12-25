"""Wording for the synthetic tender packs. Written for this project, not copied.

Several ordinary clauses mention turnover, MSEs or certificates without setting a
bidder rule. They are there to make finding the real rules harder.
"""

BOILERPLATE: dict[str, list[tuple[str, str]]] = {
    "Scope and Interpretation": [
        (
            "Definitions",
            "In this document, Buyer means the refinery that issued the bid, Bidder "
            "means the legal entity that submits an offer, and Seller means the Bidder "
            "whose offer is accepted. Words in the singular include the plural. "
            "Headings are for convenience and do not affect meaning.",
        ),
        (
            "Scope of supply",
            "The Seller shall design, manufacture, test, pack and deliver the goods in "
            "Schedule A. Supply includes test records, manuals and first-fill "
            "consumables. Erection at site is excluded unless a Schedule says "
            "otherwise.",
        ),
        (
            "Order of precedence",
            "If two parts of this document conflict, the Buyer Added Terms prevail "
            "over the general sections, and a later Buyer Added Term prevails over an "
            "earlier one. The Bidder shall point out any conflict before the closing "
            "date.",
        ),
        (
            "Language and units",
            "Offers, drawings and letters shall be in English. Measurements shall use "
            "SI units. Where a drawing shows both SI and imperial units, the SI figure "
            "governs.",
        ),
    ],
    "Commercial Conditions": [
        (
            "Price basis",
            "Prices shall be firm and quoted free on destination, including packing, "
            "forwarding, freight and transit insurance. GST shall be shown separately "
            "at the rate in force on the closing date.",
        ),
        (
            "Bid security",
            "A bid security of two per cent of the estimated value is payable. Micro "
            "and Small Enterprises with a valid Udyam registration are exempt from "
            "paying bid security. This exemption concerns bid security alone and has "
            "no effect on any other condition.",
        ),
        (
            "Performance security",
            "The Seller shall furnish a performance security of five per cent of the "
            "contract value within fifteen days of the order. It remains valid for "
            "sixty days beyond the warranty period.",
        ),
        (
            "Payment",
            "Payment is due within thirty days of acceptance at the consignee's store. "
            "Invoices shall quote the order number and the Seller's GSTIN. The Buyer "
            "may hold back amounts under dispute.",
        ),
        (
            "Price fall",
            "If the Seller offers the same goods to another public buyer at a lower "
            "price during the contract, that lower price applies here from the same "
            "date. The Seller shall certify this with each invoice.",
        ),
        (
            "Turnover discount",
            "Where total orders placed on the Seller in a financial year cross Rs. 5 "
            "Crore, a turnover discount of one per cent applies to later orders in "
            "that year. This clause concerns pricing and not eligibility.",
        ),
    ],
    "Delivery and Logistics": [
        (
            "Delivery period",
            "Goods shall reach the consignee within one hundred and twenty days of the "
            "order. Part delivery is allowed in lots of not less than ten units. Early "
            "delivery needs written consent.",
        ),
        (
            "Packing and marking",
            "Each unit shall be packed for road transport and at least six months of "
            "covered storage. Flange faces and threads shall be capped. Each case shall "
            "show the order number, item code and gross weight.",
        ),
        (
            "Late delivery",
            "Late delivery attracts a deduction of half a per cent of the value of the "
            "delayed goods for each week of delay, up to ten per cent. The Buyer may "
            "then cancel the undelivered part.",
        ),
        (
            "Transit risk",
            "Risk stays with the Seller until the consignee signs the receipt. The "
            "Seller shall replace goods lost or damaged in transit within thirty days "
            "and then pursue its own insurer.",
        ),
    ],
    "Quality and Inspection": [
        (
            "Quality plan",
            "The Seller shall submit an inspection and test plan within ten days of the "
            "order. Work on hold points shall not continue without release by the "
            "inspector.",
        ),
        (
            "Inspection at works",
            "The Buyer or its agency may inspect at the Seller's works at any "
            "reasonable time. Seven days' notice is required. The Seller shall provide "
            "gauges, power and safe access free of charge.",
        ),
        (
            "Material certificates",
            "Each lot shall carry mill certificates traceable by heat number. Copies "
            "without traceability are not accepted. These certificates accompany the "
            "goods and are not part of the offer.",
        ),
        (
            "Rejection and replacement",
            "Goods that fail inspection shall be removed within fifteen days and "
            "replaced without cost. Repeated rejection in the same lot allows the Buyer "
            "to refuse the entire lot.",
        ),
        (
            "Warranty",
            "Goods are warranted for eighteen months from dispatch or twelve months "
            "from use, whichever ends first. Repairs under warranty carry a fresh "
            "warranty of twelve months.",
        ),
    ],
    "Contract Administration": [
        (
            "Variation in quantity",
            "The Buyer may raise or lower the ordered quantity by up to twenty-five per "
            "cent at the same unit rate. A larger change needs the Seller's consent.",
        ),
        (
            "Force majeure",
            "Neither party is liable for delay caused by events beyond its control, "
            "such as flood, war or a government order. The affected party shall give "
            "notice within ten days.",
        ),
        (
            "Confidentiality",
            "Drawings and data supplied by the Buyer stay its property. They shall not "
            "be copied or shown to others except for performing the contract.",
        ),
        (
            "Disputes",
            "The parties shall first try to settle a dispute by discussion between "
            "senior officers. A dispute still open after thirty days goes to "
            "arbitration seated in the Buyer's city.",
        ),
        (
            "Sub-contracting",
            "The Seller shall not sub-contract pressure-bearing parts without written "
            "consent. Consent does not reduce the Seller's duty. A sub-contractor's "
            "registration certificate shall be kept at the works for inspection.",
        ),
        (
            "Termination",
            "The Buyer may end the contract for default after a fifteen-day notice to "
            "correct it. On termination the Seller shall hand over finished goods that "
            "pass inspection.",
        ),
    ],
    "Safety and Environment": [
        (
            "Site safety",
            "Persons entering the refinery shall carry a gate pass and wear approved "
            "protective equipment. Mobile phones are not allowed in hazardous areas. "
            "Safety breaches can lead to removal from site.",
        ),
        (
            "Waste and packaging",
            "The Seller shall use recyclable packing where practical and take back "
            "pallets on request. Hazardous residue shall be handled under the rules in "
            "force.",
        ),
        (
            "Labour laws",
            "The Seller shall follow the laws on wages, working hours and social "
            "security that apply at its works. Records shall be shown when asked.",
        ),
    ],
}

SCHEDULES: list[tuple[str, list[str], int]] = [
    (
        "Schedule A: Technical Particulars",
        ["Body material", "Working pressure", "Test pressure", "End connection"]
        + ["Surface finish", "Operating range", "Design life", "Name plate"]
        + ["Coating", "Noise limit", "Spare set", "Lifting point"],
        92,
    ),
    (
        "Schedule B: Inspection and Test Plan",
        ["Visual check", "Dimensional check", "Chemical analysis", "Hardness test"]
        + ["Hydrostatic test", "Leak test", "Function test", "Paint thickness"],
        118,
    ),
    (
        "Schedule C: Consignee and Lot List",
        ["Main store", "Process unit 1", "Process unit 2", "Utilities", "Jetty"]
        + ["Tank farm", "Workshop"],
        84,
    ),
    (
        "Schedule D: Recommended Spares",
        ["Gasket set", "Fastener set", "Seal kit", "Bearing", "Indicator", "Cover"],
        66,
    ),
    (
        "Schedule E: Deviation Statement",
        ["Technical deviation", "Commercial deviation", "Clarification sought"],
        64,
    ),
]
