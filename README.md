# BidLens

[![CI](https://github.com/HeetHappysoul/SIH26100/actions/workflows/ci.yml/badge.svg)](https://github.com/HeetHappysoul/SIH26100/actions/workflows/ci.yml)

**BidLens checks tender bids for a procurement officer, and shows the proof for every flag in the bidder's own document.**

**[Open the live demo](https://sih26100-hjclqmbsdcxkhnr3kgypz5.streamlit.app/)**. No sign-in needed. If it is asleep, select the button to wake it.

On India's Government e-Marketplace (GeM), each company bidding on a tender uploads a folder of certificates. An officer compares every document with every rule by hand. That is slow, and one missed detail can let a bad bidder through or remove an honest one.

![Every bidder against every check, with the problems in red](docs/images/grid.jpg)

![One bidder open: the document in the middle with the exact lines marked, the finding and the decision on the right](docs/images/proof.jpg)

## Try it in two minutes

In the [live demo](https://sih26100-hjclqmbsdcxkhnr3kgypz5.streamlit.app/), choose **Twelve tricky bidders** and select **Try with sample tender**. You see every bidder against every check. Open **Sulentu Electricals**: its certificate gives two figures for the same year, and both lines are marked. Then record a decision, and the next bidder opens.

To run it on your own computer, you need [uv](https://docs.astral.sh/uv/). No API key is needed.

```
git clone https://github.com/HeetHappysoul/SIH26100.git
cd SIH26100
uv sync
uv run python -m bidlens web
```

Or with Docker, from the same folder:

```
docker build -t bidlens .
docker run --rm -p 127.0.0.1:8501:8501 bidlens
```

Then open http://localhost:8501.

## The idea: AI reads, code decides, the officer has the final word

```mermaid
flowchart LR
    A[Bidder PDFs] --> B[Copy values<br/>AI]
    B --> C[Is each quote<br/>on the page?<br/>code]
    C --> D[Check the rules<br/>code]
    D -->|names differ| E[Look up records<br/>max 3 steps]
    E --> F[Colour<br/>code]
    D --> F
    F --> G[Officer decides]
```

- The AI only copies values, each with its page and an exact quote. It never sees the question "is this bidder OK?"
- Scans are read with offline OCR, twice, at two sizes. A number that the two readings don't agree on is never used: the officer reads it.
- Code also compares the text stored in a PDF with what the page shows. If a small picture hides an amount, the officer sees both values and the result is never green.
- Code checks that the quote is really printed there and holds the whole value. If not, the value is dropped.
- A gap is never green. Anything missing or contradictory becomes "needs a closer look".
- BidLens never approves or rejects a bidder. The officer records a decision and a reason in a log where later changes show. Each row carries a hash of the row before it, so a changed or removed row breaks the chain.

## New: check your own bid

The same reading and checks also work for the company that is bidding. Select **Check my own bid** on the first page. You get a list of what to fix before you submit, with the proof for each item. After a fix, check again and see what has left the list.

- It checks four papers: GST certificate, PAN card, Udyam certificate and turnover certificate. For other papers, such as bid security or an OEM letter, it only shows where the tender mentions them.
- It doesn't use the mock portals. For GST status, Udyam and debarment, it says what to check yourself.
- It never says that a bid will be accepted, and never how to alter a certificate.

**This view is new and has no accuracy score.** The blind tests below cover only the officer's view. So far I have run it on the 50 practice companies with fixed answers, which tests my code but not the AI, and on one sample company with real Gemini. No real bidder has tried it yet.

## Results

I tested BidLens blind three times, each time on 30 synthetic bidders it had never seen. The code was frozen before each run. The model was `gemini-3.5-flash-lite`, on 25 December 2026.

| | Blind test 1 | Blind test 2 | **Blind test 3** | Regex baseline on test 3* |
|---|---|---|---|---|
| Bidders sent as scans | 0 | 0 | **12** | 12 |
| Correct colour | 17/30 | 25/30 | **28/30** | 11/30 |
| Faults caught for the right reason | 12/13 | 13/13 | **13/13** | 9/13 |
| Honest bidders flagged by mistake | 12/17 | 5/17 | **2/17** | 17/17 |
| Bad bidders shown as green | 0 | 0 | **0** | 0 |
| Values copied correctly | 789/793 | 775/792 | **783/792** | 364/792 |

<sub>*The baseline was given the correct tender rules, so it had the easier job. It read the scans through the same OCR.</sub>

**Test 1** showed that the AI copied almost everything correctly, but my code failed on two of the three tenders. It couldn't parse "250 Lakh rupees", and it gave up when the AI listed an old figure beside its amendment.

**Test 2** had five misses, all honest bidders. Three times the AI left out the enterprise size, so now code asks once more for a field that is missing. Once the AI stopped too early on a company renamed twice, so now code follows every unexplained name. One was caution on purpose, and I kept it.

**Test 3** checks those fixes, and scans, on new material. I froze the code (tag `benchmark-freeze-3`). Then a separate AI agent, which was not shown the code, wrote new [wording](src/bidlens/synth/blind_wording_3.json) and chose how poor each scanner is. Of the 12 scanned bidders, 11 came out right. The two misses are honest bidders sent to the officer:

- **One on purpose.** When a later clause changes an exemption, BidLens asks the officer to read it.
- **One poor scan.** The two OCR readings disagreed on a number, so BidLens didn't guess.

One tender rule of 27 was also wrong: the AI listed the Udyam certificate as required for everyone. It changed no result here, but it could flag an honest bidder.

Two fixes came after test 3, so no blind test covers them yet:

- **That tender rule.** A clause that only offers an exemption no longer makes a paper required for everyone.
- **Scanned tenders.** Before, one scanned page inside a text tender was ignored in silence, even if it changed the turnover limit. Now it is read, or no bidder can go green. Three fully scanned practice tenders gave all 27 rules correctly, at about 3 minutes each.

With today's code, tests 1 and 2 score 29/30 each, and test 3 still scores 28/30. Those runs aren't blind, so they don't count.

How far to trust this:

- 30 bidders per test is few, so the scores are rough.
- The certificate layouts, the mix of faults and the scans all come from my own generator. Only the wording, companies and figures are new.
- Test 3 ran twice. The first time, my test builder crashed before it made the scans, so all 30 bidders were text PDFs: 29/30. I fixed the builder, not BidLens, and ran it again. Both runs are in [results/](results/).

Two comparisons on the 20 practice bidders:

- **Without the name investigation,** a company that had legally changed its name was marked red (19/20 right). With it, 20/20.
- **Searching the tender for relevant clauses first (BM25)** found the same rules as reading all of it, with 2,000 tokens per tender instead of 8,900. That is only two tenders, so whole-tender reading stays the default.

One bidder costs 1 or 2 AI calls and about 3,000 tokens. Every run is saved in [results/](results/).

## What went wrong, and what I changed

The practice bidders were too tidy: plain regular expressions got all 20 right. So I wrote nine traps (now fourteen) and ran them on a real model (`gemini-3.5-flash-lite`). It got 5 of 9 right, and one failure was dangerous.

| Trap | What happened | Fix |
|---|---|---|
| A certificate with a false "correction" line: Rs. 99 crore | **The AI believed it and the bidder went green** | Code looks for a second figure for the same year and shows the officer both |
| All documents scanned into one PDF | Honest bidder marked red for missing papers | One file may hold several documents |
| A projected figure beside the audited one | Marked unclear | Clearer instruction. This one still depends on the AI |
| `INR 1,97,00,000 (audited)` | Marked unclear | Amounts may carry a remark |

Reading the code with the same suspicion found three more: `84,00,000` was accepted as a quote match inside `1,84,00,000`; `15.0` matched `1.50`; and a debarment rule missed by the AI skipped the check in silence. Each has a test in [test_15_hard_cases.py](tests/test_15_hard_cases.py).

The blind run then found one real AI mistake: it quoted the clause that exempts startups, and still answered "not exempt". Code can't prove what a yes/no clause means. So if a later clause changed an exemption, and it decides the result, the officer reads it.

On 30 December 2026 I fixed another dangerous one. A PDF can store one amount and show another, for example under a small white picture. BidLens read the hidden amount, and the bidder went green. Now each stored line is also read as a picture, and a different value goes to the officer. These scores are **not blind**, because I wrote the traps and the fix together:

| All fourteen traps, `gemini-3.5-flash-lite` | Before | After |
|---|---|---|
| Right | 12/14 | 14/14 |
| Wrongly green | 2 | 0 |

The new check flagged none of the 50 practice bidders. It adds about 0.3 seconds for each typed page of a certificate and 1.2 for a page of a tender.

The lesson: a fake AI in tests proves the parts fit together. It can't show how a real model gets fooled.

## Limits

- **All data is invented:** companies, documents and portals. Real certificates are messier, so expect lower scores on them.
- **A forged document that agrees with itself** is caught only if a portal record contradicts it. The portals here are mock ones.
- **Scans:** printed text only, not handwriting. A page that is too poor becomes "needs a closer look". The scans I tested are made by code, not by a real scanner.
- **Visible text:** one changed letter in a name can still get through, because OCR makes the same kind of slip. So can a picture that only says something in words, such as "cancelled". A page with a letterhead or stamp takes longer to read, and real ones may cause false alarms that my synthetic ones don't.
- **Yes/no tender rules,** such as "MSEs are exempt", are read by the AI. Code checks that the quote exists, not that it means yes. The page shows each quote so the officer can.
- **The decision log can still be rebuilt** by someone who has the database file: they can change a row and make every hash again. The exported audit file holds the latest hash, so `check-log --audit` finds this, but only if that file was kept somewhere else.
- There is no login, so this is for local use and demos. [How the public demo is kept safe](docs/HOSTING.md).

## Under the hood

Python, Pydantic, LangGraph, Gemini, RapidOCR, Streamlit, SQLite, FastAPI (mock portals), pytest, Docker, and GitHub Actions on Windows and Linux. CI also builds the Docker image and uses the page inside it.

| Part | Where |
|---|---|
| Reading documents and checking quotes | [reading/extract.py](src/bidlens/reading/extract.py), [pdf_text.py](src/bidlens/pdf_text.py) |
| Reading scans twice | [scans.py](src/bidlens/scans.py) |
| Comparing stored text with the visible page | [visible.py](src/bidlens/visible.py) |
| The officer's screen, and what it accepts back | [review.js](src/bidlens/web/review.js), [review.py](src/bidlens/web/review.py) |
| Every pass or flag, in plain code | [checks/engine.py](src/bidlens/checks/engine.py), sources in [docs/RULES.md](docs/RULES.md) |
| The three-step name investigation | [agent/](src/bidlens/agent/) |
| Synthetic bidders with an answer key | [synth/](src/bidlens/synth/) |
| Scoring | [evaluation.py](src/bidlens/evaluation.py) |
| A bidder's own check and its to-do list | [own_bid.py](src/bidlens/own_bid.py), [todo.py](src/bidlens/todo.py) |
| Safe uploads and the decision log | [uploads.py](src/bidlens/uploads.py), [decisions.py](src/bidlens/decisions.py) |

```
uv run python -m pytest                          # all tests, no key needed
uv run python -m bidlens build-world             # make the 50 synthetic bidders
uv run python -m bidlens evaluate --source regex # score the baseline
uv run python -m bidlens build-world --blind 3   # make the 30 bidders of blind test 3
uv run python -m bidlens check-log               # has the decision log been changed?
uv run python -m bidlens honest                  # false alarms and time of the visible-text check
uv run python -m bidlens hard                    # the fourteen traps, regex baseline
```

To use real Gemini, copy `.env.example` to `.env`, paste your key after `GEMINI_API_KEY=`, and run `uv run python -m bidlens check-key`. Then add `--source gemini` to the commands above. Google may use free-tier content to improve its products, so send synthetic data only.

## About this project

The topic comes from problem statement SIH26100 (Smart India Hackathon 2026, problem owner: Chennai Petroleum Corporation Limited). This is a personal project, not a hackathon entry. I directed it: I chose the problem, set the rules and made the decisions. An AI coding tool wrote the code.

[MIT licence](LICENSE)
