# BidLens

BidLens helps a procurement officer check tender bids: it reads each bidder's documents, tests every claim against the tender's rules, and shows green, amber or red with proof.

**Status: early development.** You can run it on your own computer: a web page checks 10 synthetic bidders against a tender and shows the proof for every flag. For now it uses a fake AI that has fixed answers. The Gemini provider is written but has not been run with a real key, so there are no accuracy results.

## The problem

On India's Government e-Marketplace (GeM), several companies can bid on one tender, and each uploads a folder of documents. An officer then checks every document against every rule. That is slow, and a mistake can pass a bad bidder or remove a good one.

The topic comes from problem statement SIH26100 (Smart India Hackathon 2026, problem owner: Chennai Petroleum Corporation Limited). This is a personal project, not a hackathon entry.

## The design rule

**AI reads. Code decides. The officer has the final word.**

- AI copies values out of documents, each with its page and a quote.
- Plain code checks that each quote is really on that page and contains the value. If not, the value is thrown away.
- Plain code runs every check and calculates the colour.
- BidLens never approves, rejects or disqualifies a bidder.

## What works today

The schemas in `src/bidlens/schemas/` enforce three ideas:

1. **They record what a document says, not what is true.** An invalid GSTIN is a finding to report, not a crash.
2. **No evidence, no result.** A pass or a flag without a source and a quote is refused.
3. **The verdict is calculated.** Nobody can set it, and "could not verify" is never green.

The synthetic world is rebuilt by one command, always with the same result: 5 long tender packs, 50 fictional bidders with PDF documents, 24 planted faults with an answer key, and mock GST, Udyam, company registry and debarment portals.

Every company and ID is invented by code. IDs can pass format checks, but any match with a real one is accidental. Every page is marked as a synthetic specimen.

`evaluate` runs the checks on perfect, already-extracted fields. It tests the check logic only, so its score is **not** an accuracy figure for BidLens. The same goes for `--source fake`, which only shows that the parts fit together. The rules and their sources are in [docs/RULES.md](docs/RULES.md).

## The web page

Start it with `uv run python -m bidlens web`, then choose "Try with sample tender".

- Bidders are listed with problems first. Each has a word, an icon and a colour, plus a one-line reason.
- Each bidder's page shows every check with its document, page and quote.
- The officer chooses a decision and writes a reason. BidLens never pre-selects one.
- Decisions go into a SQLite log that refuses edits and deletes. A change of mind is a new entry.
- The audit record downloads as one JSON file. Each decision carries a fingerprint (SHA-256) of the evidence it was based on.

You can also upload a tender PDF and a ZIP with one folder per bidder. Uploads have size, page and file limits. The code refuses unsafe paths, links and zip bombs, and deletes the files after the check. Without a Gemini key, only the sample files can be read.

There is no login, so the page is for local use and demos. It opens to your own computer only, unless you change `--host`.

## How one bidder is checked

```mermaid
flowchart LR
    A[Bidder PDFs] --> B[Read fields<br/>AI]
    B --> C[Verify quotes<br/>code]
    C --> D[Run checks<br/>code]
    D -->|names don't match| E[Investigate<br/>max 3 lookups]
    E --> F[Verdict<br/>code]
    D --> F
    F --> G[Officer decides]
```

The investigation handles one real problem: a company that changed its name looks like two companies. A planner picks which record to look up, and code clears the flag only if the registry links the names **and** the PANs agree. The planner can be the AI or a few lines of plain code. The plain version already handles the three planted name changes, so the benchmark will show whether the AI adds anything.

## Planned for version 1

- A published benchmark from real Gemini runs: faults caught, false flags, cost
- A public demo

Out of scope: real government portals, scanned documents, price evaluation and login.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.13 or newer. No API key is needed.

```
git clone https://github.com/HeetHappysoul/SIH26100.git
cd SIH26100
uv sync
uv run python -m pytest
uv run python -m bidlens build-world
uv run python -m bidlens evaluate
uv run python -m bidlens evaluate --source fake
uv run python -m bidlens web
uv run python -m bidlens check
uv run python -m bidlens serve-portals
```

## Use a Gemini key

1. Copy `.env.example` to `.env`. Git ignores `.env`.
2. Paste your key after `GEMINI_API_KEY=`.
3. Test it: `uv run python -m bidlens check-key`

Google may use free-tier content to improve its products, so send synthetic data only.

## How it is built

I direct the work and make the decisions. An AI coding assistant writes much of the code.

## Licence

[MIT](LICENSE)
