# Check rules and planted cases

Checked against public guidance on 25 December 2026, mostly through search summaries of the pages below. This is a portfolio project, not legal advice.

| # | Planted case | Check | Expected |
|---|---|---|---|
| F1 | Wrong GSTIN check digit | `gstin.format` | Red |
| F2 | PAN inside the GSTIN differs from the PAN card | `pan.gstin_match` | Red |
| F3 | GST registration cancelled on the portal | `portal.gst` | Red |
| F4 | Udyam number belongs to a sister company | `portal.udyam` | Red |
| F5 | Certificate says Small, portal now says Medium | `portal.udyam_class` | Amber |
| F6 | One document names another company or legal form | `name.match` | Red |
| F7 | Not a fault: "Pvt Ltd" and "Private Limited" | `name.match` | Green |
| F8 | Not a fault: a registered name change | investigation | Green with a note |
| F9 | Turnover below the minimum, no exemption | `turnover.minimum` | Red |
| F10 | Claims the MSE exemption with an invalid Udyam number | `portal.udyam`, `turnover.minimum` | Red |
| F11 | Debarment in force | `debarment` | Red |
| F12 | Required document missing | `documents.required` | Red |
| F13 | A portal does not answer | that portal's check | Amber |

These rules came from testing with a real model, and from adding scans:

- Two different figures for one year on a certificate: `turnover.minimum`, amber, with both quotes.
- A later clause changes an MSE or startup exemption, and that exemption decides the result: `turnover.minimum`, amber.
- The tender's debarment rule could not be read: the list is still searched, and the bidder can't go green.
- A number on a scan is unclear, or the page is too poor to read: `documents.scan` or `documents.required`, never green.
- An ID on a scan has a broken format: amber, not red, because OCR can confuse letters and digits such as I and 1.

Clean bidders include near misses: just above the minimum, below it but genuinely exempt, and a ban that has ended.

## What the guidance changed

- **F5 stays amber, for a better reason.** An enterprise that moves up keeps its old non-tax benefits, including public procurement benefits, for three years ([S.O. 4926(E), 18 October 2022](https://udyamregistration.gov.in/docs/239737.pdf)). So a move to Medium is something to look at, not a failure. After three years the exemption ends.
- **Traders are not exempt.** The MSE procurement policy excludes traders ([DC-MSME FAQ, 2022](https://www.dcmsme.gov.in/NewFAQs01022022.pdf)), so one F9 bidder is a genuine small enterprise that only trades.
- **The turnover exemption is the buyer's choice** ([GeM FAQ](https://gem.gov.in/userFaqs/services)), so it is read from each tender and never assumed.
- **Startups:** BidLens can't check startup recognition. If a tender exempts startups, a low turnover is "unable to verify", not red.

The GSTIN check digit isn't defined in the GST Act or Rules. The method used is the widely documented one, tested against a published example.
