"""Invented companies. Any match with a real business or ID is accidental."""

import string
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random

from bidlens.ids import gstin_check_digit

YEARS = ("2023-24", "2024-25", "2025-26")
LAKH = 100_000

_STARTS = "Kelv Nir Tar Vel Zor Mith Ard Sul Prav Bhav Hem Rud Yash Oj Dhar Ish".split()
_ENDS = "eri onika amba ashtra entu ovya undra ilesh arun evika".split()
_TRADES = [
    ("Flowtech", "28132", "Manufacture of pumps, compressors, taps and valves"),
    ("Engineering", "28299", "Manufacture of other special-purpose machinery"),
    ("Industries", "25999", "Manufacture of other fabricated metal products"),
    ("Electricals", "27320", "Manufacture of other electronic and electric wires"),
    ("Safety Products", "32909", "Other manufacturing"),
    ("Sealing Systems", "22199", "Manufacture of other rubber products"),
]
_PLACES = [
    # state code, Udyam code, city, state, area, PIN
    ("33", "TN-02", "Chennai", "Tamil Nadu", "SIDCO Industrial Estate", "600098"),
    ("33", "TN-03", "Coimbatore", "Tamil Nadu", "SITRA Industrial Estate", "641014"),
    ("27", "MH-18", "Mumbai", "Maharashtra", "MIDC Industrial Area", "400093"),
    ("27", "MH-26", "Pune", "Maharashtra", "Bhosari Industrial Area", "411026"),
    ("24", "GJ-01", "Ahmedabad", "Gujarat", "GIDC Industrial Estate", "382445"),
    ("29", "KR-03", "Bengaluru", "Karnataka", "Peenya Industrial Area", "560058"),
    ("36", "TS-09", "Hyderabad", "Telangana", "Balanagar Industrial Area", "500037"),
    ("19", "WB-10", "Kolkata", "West Bengal", "Tangra Industrial Estate", "700046"),
]
_FORMS = [
    ("Private Limited", "Private Limited Company", "C"),
    ("Private Limited", "Private Limited Company", "C"),
    ("Limited", "Public Limited Company", "C"),
    ("LLP", "Limited Liability Partnership", "F"),
]


@dataclass
class Company:
    core: str
    form: str
    constitution: str
    pan: str
    gstin: str
    udyam: str
    plot: str
    area: str
    city: str
    state: str
    pin: str
    nic: str
    nic_text: str
    incorporated: date
    gst_since: date
    udyam_since: date
    enterprise_type: str
    activity: str = "Manufacturing"
    turnover: dict[str, int] = field(default_factory=dict)

    @property
    def name(self) -> str:
        return f"{self.core} {self.form}"

    @property
    def address(self) -> str:
        return f"Plot {self.plot}, {self.area}, {self.city}, {self.state}, {self.pin}"


def some_date(rng: Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randrange((end - start).days))


def make_gstin(state_code: str, pan: str) -> str:
    first_14 = f"{state_code}{pan}1Z"
    return first_14 + gstin_check_digit(first_14)


def turnover_around(rng: Random, average: int) -> dict[str, int]:
    """Three growing years whose average is close to the target, in whole lakhs."""
    spread = rng.uniform(0.05, 0.2)
    factors = (1 - spread, 1.0, 1 + spread)
    return {
        year: round(average * factor / LAKH) * LAKH
        for year, factor in zip(YEARS, factors, strict=True)
    }


class CompanyFactory:
    def __init__(self, rng: Random):
        self._rng = rng
        cores = [start + end for start in _STARTS for end in _ENDS]
        rng.shuffle(cores)
        self._cores = cores
        self._pans: set[str] = set()

    def pan(self, holder: str, initial: str) -> str:
        rng = self._rng
        while True:
            letters = "".join(rng.choices(string.ascii_uppercase, k=3))
            digits = f"{rng.randrange(1, 10_000):04d}"
            last = rng.choice(string.ascii_uppercase)
            pan = f"{letters}{holder}{initial}{digits}{last}"
            if pan not in self._pans:
                self._pans.add(pan)
                return pan

    def make(self, average_turnover: int, core: str | None = None) -> Company:
        rng = self._rng
        trade, nic, nic_text = rng.choice(_TRADES)
        core = core or f"{self._cores.pop()} {trade}"
        form, constitution, holder = rng.choice(_FORMS)
        state_code, udyam_code, city, state, area, pin = rng.choice(_PLACES)
        pan = self.pan(holder, core[0].upper())
        incorporated = some_date(rng, date(2004, 1, 1), date(2019, 12, 31))
        return Company(
            core=core,
            form=form,
            constitution=constitution,
            pan=pan,
            gstin=make_gstin(state_code, pan),
            udyam=f"UDYAM-{udyam_code}-{rng.randrange(1, 10_000_000):07d}",
            plot=f"{rng.randrange(1, 190)}{rng.choice(['', '', 'A', 'B'])}",
            area=area,
            city=city,
            state=state,
            pin=pin,
            nic=nic,
            nic_text=nic_text,
            incorporated=incorporated,
            gst_since=max(incorporated, date(2017, 7, 1)),
            udyam_since=some_date(rng, date(2020, 7, 1), date(2023, 3, 31)),
            enterprise_type="Micro" if average_turnover < 100 * LAKH else "Small",
            turnover=turnover_around(rng, average_turnover),
        )
