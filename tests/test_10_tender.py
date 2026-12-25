import copy

import pytest

from bidlens.ai.fake import FakeProvider
from bidlens.evaluation import World, score_retrieval
from bidlens.pdf_text import read_pages
from bidlens.tender.clauses import split_clauses
from bidlens.tender.rules import TenderAnswer, read_tender, tender_request, verify_rules


@pytest.fixture(scope="module")
def provider(world):
    return FakeProvider.from_file(world / "fake_answers.json")


@pytest.fixture(scope="module")
def pdf(world):
    return world / "tenders" / "tender_1" / "tender.pdf"


@pytest.fixture
def answer(provider, pdf):
    data = provider.ask(tender_request(read_pages(pdf), "whole", provider)).data
    return copy.deepcopy(data)


def rule(answer, name):
    return next(r for r in answer["rules"] if r["name"] == name)


def check(answer, pdf):
    return verify_rules(TenderAnswer.model_validate(answer), read_pages(pdf))


def test_every_clause_is_split_out_with_its_page(world, truth):
    for tender in truth.tenders:
        pages = read_pages(world / "tenders" / tender.tender_id / "tender.pdf")
        clauses = {c.number: c for c in split_clauses(pages)}
        for numbers in tender.gold_clauses.values():
            for number in numbers:
                page, first_line = clauses[number].lines[-1]
                assert first_line in pages[page - 1]


def test_the_amended_figure_wins(provider, pdf):
    reading = read_tender(pdf, provider, "whole")
    assert reading.problems == []
    assert reading.rules.min_avg_turnover_inr == 15_000_000  # first stated as 1.20 Cr
    assert "revised" in reading.rules.sources["min_avg_turnover_inr"].quote


def test_search_sends_far_less_text_than_the_whole_tender(provider, pdf):
    pages = read_pages(pdf)
    whole = tender_request(pages, "whole", provider).content
    searched = tender_request(pages, "bm25", provider).content
    assert len(searched) < len(whole) / 3
    assert "--- PAGE" in searched


def test_keyword_search_finds_the_rules_in_the_development_tenders(world):
    scores = score_retrieval(World.load(world), "dev", "bm25")
    assert scores.clause_misses == []


@pytest.mark.parametrize(
    ("name", "change"),
    [
        ("min_avg_turnover_inr", {"value": "Rs. 1.00 Crore"}),
        ("min_avg_turnover_inr", {"value": "not stated", "evidence": []}),
        ("mse_exempt", {"evidence": []}),
        ("mse_exempt", {"evidence": [{"page": 1, "quote": "MSEs are exempt"}]}),
        ("mse_exempt", {"value": "perhaps"}),
        ("required_docs", {"value": "horoscope"}),
        ("quantity", {"value": "fifty"}),
    ],
)
def test_an_unconfirmed_rule_becomes_a_problem(answer, pdf, name, change):
    rule(answer, name).update(change)
    reading = check(answer, pdf)
    assert len(reading.problems) == 1
    assert name not in reading.rules.sources


def test_a_rule_the_ai_left_out_is_never_dropped_silently(answer, pdf):
    answer["rules"].remove(rule(answer, "check_debarment"))
    assert len(check(answer, pdf).problems) == 1


def amended(name, *answers):
    """Several (value, [quotes]) answers for one rule. Page 1 holds every quote."""
    rows = [
        {"name": name, "value": v, "evidence": [{"page": 1, "quote": q} for q in qs]}
        for v, qs in answers
    ]
    page = "\n".join(q for _, qs in answers for q in qs)
    return verify_rules(TenderAnswer.model_validate({"rules": rows}), [page])


OLD, NEW = "An average of Rs. 2,20,00,000.", "Now an average of Rs. 1,80,00,000."
TURNOVER = "min_avg_turnover_inr"


def test_the_changed_figure_wins_when_the_ai_lists_both():
    first, final = ("Rs. 2,20,00,000", [OLD]), ("Rs. 1,80,00,000", [OLD, NEW])
    for answers in ([first, final], [final, first]):
        rules = amended(TURNOVER, *answers).rules
        assert rules.min_avg_turnover_inr == 18_000_000
        assert rules.changed == [TURNOVER]


def test_two_figures_with_no_link_between_them_stay_unread():
    reading = amended(TURNOVER, ("Rs. 2,20,00,000", [OLD]), ("Rs. 1,80,00,000", [NEW]))
    assert reading.rules.min_avg_turnover_inr is None
    assert any("minimum average turnover" in p for p in reading.problems)


def test_a_change_quoted_before_the_original_still_wins():
    rows = [{"page": 2, "quote": NEW}, {"page": 1, "quote": OLD}]
    rule = {"name": TURNOVER, "value": "Rs. 1,80,00,000", "evidence": rows}
    answer = TenderAnswer.model_validate({"rules": [rule]})
    rules = verify_rules(answer, [OLD, NEW]).rules
    assert rules.min_avg_turnover_inr == 18_000_000
    assert rules.sources[TURNOVER].quote == NEW
