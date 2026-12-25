"""The public demo must stay safe whatever the host is set to."""

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import streamlit as st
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
    app = press(demo, "Try with sample tender")
    app = press(app, "Open bidder 1")
    assert not app.text_input
    assert app.text_area[0].max_chars == 1000
    assert "public demo" in " ".join(str(h.value) for h in app.get("html"))
    app = press(app, "All bidders")
    assert [b for b in app.button if b.label == "Open bidder 9"]


def test_many_visitors_can_open_documents_at_once(world):
    pdf = world / "tenders" / "tender_1" / "tender.pdf"
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(page_with_highlight, pdf, 1, ["Bid"]) for _ in range(24)]
        assert len({job.result() for job in jobs}) == 1
