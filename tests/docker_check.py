"""Runs inside the container, in CI: docker exec -i bidlens python - < this file

A healthy server can still show a broken page, so this uses the page itself.
"""

import os
from pathlib import Path

from streamlit.testing.v1 import AppTest


def press(app: AppTest, label: str) -> AppTest:
    app = next(b for b in app.button if b.label == label).click().run()
    assert not app.exception and not app.error, label
    return app


assert os.getuid() != 0, "the app must not run as root"
assert not Path(".env").exists(), "a key file got into the image"
assert not os.environ.get("GEMINI_API_KEY"), "a key got into the image"

app = AppTest.from_file("src/bidlens/web/app.py", default_timeout=60).run()
assert not app.exception and not app.error
app = press(app, "Try with sample tender")
assert len([b for b in app.button if b.label.startswith("Open bidder")]) == 12
app = press(app, "Open bidder 1")
press(app, "See it in the document")
print("The page works inside the container.")
