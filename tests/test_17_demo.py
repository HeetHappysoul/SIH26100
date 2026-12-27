"""The public demo must stay safe whatever the host is set to."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import streamlit as st
from screen import given, open_bidder, send
from streamlit.testing.v1 import AppTest

import bidlens.web.app as app_module
from bidlens.page_image import page_with_highlight
from bidlens.settings import load_settings

DEMO = Path(__file__).parent.parent / "streamlit_app.py"


@pytest.fixture
def demo(world, tmp_path, monkeypatch):
    """The demo, on a host where someone set a key and turned everything on."""
    monkeypatch.setattr(app_module, "WORLD", world)
    monkeypatch.setattr(app_module, "HARD", tmp_path / "hard")
    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setenv("BIDLENS_AI", "gemini")
    monkeypatch.setenv("BIDLENS_UPLOADS", "on")
    monkeypatch.setenv("GEMINI_API_KEY", "abc-not-real")
    monkeypatch.chdir(tmp_path)
    st.cache_resource.clear()
    st.cache_data.clear()
    return AppTest.from_file(str(DEMO), default_timeout=30).run()


def press(app, label):
    app = next(b for b in app.button if b.label == label).click().run()
    assert not app.exception and not app.error
    return app


def test_the_demo_ignores_the_hosts_key_and_uploads(demo):
    settings = load_settings()
    assert (settings.ai, settings.uploads) == ("fake", "off")
    assert settings.gemini_api_key.get_secret_value() == ""
    assert not demo.file_uploader and not demo.exception and not demo.error


def test_a_demo_visitor_can_review_a_bidder_but_not_leave_a_name(demo):
    app = open_bidder(press(demo, "Try with sample tender"), "false_correction")
    assert given(app)["demo"]  # the screen shows a warning, and no name box
    # Even if the browser sends a name and a very long reason, neither is kept.
    details = {"choice": "Ask the bidder to clarify", "reason": "x" * 5000}
    app = send(app, "record", bidder="false_correction", name="A Person", **details)
    bidders = given(app)["bidders"]
    [decision] = next(b for b in bidders if b["id"] == "false_correction")["decisions"]
    assert decision["by"] == "" and len(decision["reason"]) == 1000


def test_many_visitors_can_open_documents_at_once(world):
    pdf = world / "tenders" / "tender_1" / "tender.pdf"
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(page_with_highlight, pdf, 1, ["Bid"]) for _ in range(24)]
        assert len({job.result() for job in jobs}) == 1
