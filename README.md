# BidLens

BidLens helps a procurement officer check tender bids: it reads each bidder's documents, tests every claim against the tender's rules, and shows green, amber or red with proof.

**Status: early development.** Only the data contracts and their tests exist today. BidLens can't check a bid yet, and there are no accuracy results.

## The problem

On India's Government e-Marketplace (GeM), several companies can bid on one tender, and each uploads a folder of documents. An officer then checks every document against every rule. That is slow, and a mistake can pass a bad bidder or remove a good one.

The topic comes from problem statement SIH26100 (Smart India Hackathon 2026, problem owner: Chennai Petroleum Corporation Limited). This is a personal project, not a hackathon entry.

## The design rule

**AI reads. Code decides. The officer has the final word.**

- AI will copy values out of documents, each with its page and a quote.
- Plain code will run every check and calculate the colour.
- BidLens never approves, rejects or disqualifies a bidder.

## What works today

The schemas in `src/bidlens/schemas/` enforce three ideas:

1. **They record what a document says, not what is true.** An invalid GSTIN is a finding to report, not a crash.
2. **No evidence, no result.** A pass or a flag without a source and a quote is refused.
3. **The verdict is calculated.** Nobody can set it, and "could not verify" is never green.

`examples/` holds one tender and one bidder. Both are invented, and any match with a real company or ID is accidental.

## Planned for version 1

- 50 fictional companies with synthetic documents and mock government portals
- Checks on GST, PAN, Udyam, turnover, required documents and debarment
- Document reading with Gemini, plus a benchmark of faults caught and false flags
- A web page for the officer

Out of scope: real government portals, scanned documents, price evaluation and login.

## Run it

You need [uv](https://docs.astral.sh/uv/) and Python 3.13 or newer. No API key is needed.

```
git clone https://github.com/HeetHappysoul/SIH26100.git
cd SIH26100
uv sync
uv run python -m pytest
uv run python -m bidlens
```

## How it is built

I direct the work and make the decisions. An AI coding assistant writes much of the code.

## Licence

[MIT](LICENSE)
