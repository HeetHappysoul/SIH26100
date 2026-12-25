# BidLens

[![CI](https://github.com/HeetHappysoul/SIH26100/actions/workflows/ci.yml/badge.svg)](https://github.com/HeetHappysoul/SIH26100/actions/workflows/ci.yml)

**BidLens checks tender bids for a procurement officer, and shows the proof for every flag in the bidder's own document.**

**[Open the live demo](https://sih26100-hjclqmbsdcxkhnr3kgypz5.streamlit.app/)**. No sign-in needed. If it is asleep, select the button to wake it.

On India's Government e-Marketplace (GeM), each company bidding on a tender uploads a folder of certificates. An officer compares every document with every rule by hand. That is slow, and one missed detail can let a bad bidder through or remove an honest one.

![A flag in BidLens with the exact line highlighted in the document](docs/images/proof.jpg)

## Try it in two minutes

In the [live demo](https://sih26100-hjclqmbsdcxkhnr3kgypz5.streamlit.app/), choose **Nine tricky bidders** and select **Try with sample tender**. Open the bidder with "two figures for 2025-26", then select **See it in the document**.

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
- Code checks that the quote is really printed there and holds the whole value. If not, the value is dropped.
- A gap is never green. Anything missing or contradictory becomes "needs a closer look".
- BidLens never approves or rejects a bidder. The officer records a decision and a reason in a log that can't be edited.

## Results

I tested BidLens blind twice, each time on 30 synthetic bidders it had never seen. The code was frozen before each run. The model was `gemini-3.5-flash-lite`, on 25 December 2026.

| | Blind test 1 | **Blind test 2** | Regex baseline on test 2* |
|---|---|---|---|
| Correct colour | 17/30 | **25/30** | 10/30 |
| Faults caught for the right reason | 12/13 | **13/13** | 8/13 |
| Honest bidders flagged by mistake | 12/17 | **5/17** | 17/17 |
| Bad bidders shown as green | 0 | **0** | 0 |
| Values copied correctly | 789/793 | **775/792** | 208/792 |

<sub>*The baseline was given the correct tender rules, so it had the easier job.</sub>

**Test 1** showed that the AI copied almost everything correctly, but my code failed on two of the three tenders. It couldn't parse "250 Lakh rupees", and it gave up when the AI listed an old figure beside its amendment. After fixes, the same 30 bidders scored 29/30. That number isn't blind, so I don't count it.

**Test 2** checks whether those fixes hold on new material. I froze the code (tag `benchmark-freeze-2`). Then a separate AI agent, which was not shown the code, wrote new [tender and certificate wording](src/bidlens/synth/blind_wording.json). The companies and figures are new, and the mix of planted faults is the same. All 27 tender rules were read correctly. The five misses are all honest bidders:

- **Three went amber** because the AI left out the enterprise size.
- **One went amber on purpose.** When a later clause changes an exemption, BidLens asks the officer to read it.
- **One went red.** The company had changed its name twice, and the AI stopped after one lookup.

I haven't fixed these against test 2, so 25/30 stands as measured. With only 30 bidders per test, treat the scores as rough. The certificate layouts also come from the same generator as the practice set, and only their wording is new.

Two comparisons on the 20 practice bidders:

- **Without the name investigation,** a company that had legally changed its name was marked red (19/20 right). With it, 20/20.
- **Searching the tender for relevant clauses first (BM25)** found the same rules as reading all of it, with 2,000 tokens per tender instead of 8,900. That is only two tenders, so whole-tender reading stays the default.

One bidder costs 1 AI call and about 2,900 tokens. Every run is saved in [results/](results/).

## What went wrong, and what I changed

The practice bidders were too tidy: plain regular expressions got all 20 right. So I wrote nine traps and ran them on a real model (`gemini-3.5-flash-lite`). It got 5 of 9 right, and one failure was dangerous.

| Trap | What happened | Fix |
|---|---|---|
| A certificate with a false "correction" line: Rs. 99 crore | **The AI believed it and the bidder went green** | Code looks for a second figure for the same year and shows the officer both |
| All documents scanned into one PDF | Honest bidder marked red for missing papers | One file may hold several documents |
| A projected figure beside the audited one | Marked unclear | Clearer instruction. This one still depends on the AI |
| `INR 1,97,00,000 (audited)` | Marked unclear | Amounts may carry a remark |

Reading the code with the same suspicion found three more: `84,00,000` was accepted as a quote match inside `1,84,00,000`; `15.0` matched `1.50`; and a debarment rule missed by the AI skipped the check in silence. Each has a test in [test_15_hard_cases.py](tests/test_15_hard_cases.py).

The blind run then found one real AI mistake: it quoted the clause that exempts startups, and still answered "not exempt". Code can't prove what a yes/no clause means. So if a later clause changed an exemption, and it decides the result, the officer reads it.

The lesson: a fake AI in tests proves the parts fit together. It can't show how a real model gets fooled.

## Limits

- **All data is invented:** companies, documents and portals. Real certificates are messier, so expect lower scores on them.
- **A forged document that agrees with itself** is caught only if a portal record contradicts it. The portals here are mock ones.
- **Text PDFs only.** A scan becomes "needs a closer look".
- **Yes/no tender rules,** such as "MSEs are exempt", are read by the AI. Code checks that the quote exists, not that it means yes. The page shows each quote so the officer can.
- There is no login, so this is for local use and demos. [How the public demo is kept safe](docs/HOSTING.md).

## Under the hood

Python, Pydantic, LangGraph, Gemini, Streamlit, SQLite, FastAPI (mock portals), pytest, Docker, and GitHub Actions on Windows and Linux. CI also builds the Docker image and uses the page inside it.

| Part | Where |
|---|---|
| Reading documents and checking quotes | [reading/extract.py](src/bidlens/reading/extract.py), [pdf_text.py](src/bidlens/pdf_text.py) |
| Every pass or flag, in plain code | [checks/engine.py](src/bidlens/checks/engine.py), sources in [docs/RULES.md](docs/RULES.md) |
| The three-step name investigation | [agent/](src/bidlens/agent/) |
| Synthetic bidders with an answer key | [synth/](src/bidlens/synth/) |
| Scoring | [evaluation.py](src/bidlens/evaluation.py) |
| Safe uploads and the decision log | [uploads.py](src/bidlens/uploads.py), [decisions.py](src/bidlens/decisions.py) |

```
uv run python -m pytest                          # all tests, no key needed
uv run python -m bidlens build-world             # make the 50 synthetic bidders
uv run python -m bidlens evaluate --source regex # score the baseline
uv run python -m bidlens build-world --blind     # make the 30 bidders of blind test 2
uv run python -m bidlens hard                    # the nine traps, regex baseline
```

To use real Gemini, copy `.env.example` to `.env`, paste your key after `GEMINI_API_KEY=`, and run `uv run python -m bidlens check-key`. Then add `--source gemini` to the commands above. Google may use free-tier content to improve its products, so send synthetic data only.

## About this project

The topic comes from problem statement SIH26100 (Smart India Hackathon 2026, problem owner: Chennai Petroleum Corporation Limited). This is a personal project, not a hackathon entry. I direct the work and make the decisions. An AI coding assistant writes much of the code.

[MIT licence](LICENSE)
