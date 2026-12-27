"""Runs inside the container, in CI: docker exec -i bidlens python - < this file

A healthy server can still show a broken page, so this uses the page itself.
"""

import json
import os
from pathlib import Path

from streamlit.proto.WidgetStates_pb2 import WidgetStates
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


def screen(app: AppTest):
    """The review screen, which gets its data as JSON (see tests/screen.py)."""
    return next(iter(app.get("bidi_component"))).proto


shown = json.loads(screen(app).json)
assert len(shown["bidders"]) == 12
first = shown["bidders"][0]
place = {"bidder": first["id"], "finding": first["start"], "place": 0}
click = WidgetStates()
widget = click.widgets.add()
widget.id = f"$$STREAMLIT_INTERNAL_KEY_{screen(app).id}__events"
sent = [{"event": "action", "value": {"kind": "open", **place}}]
widget.json_trigger_value = json.dumps(sent)
app = app._run(click)
assert not app.exception and not app.error
assert json.loads(screen(app).json)["page"]["marks"], "the document did not open"
print("The page works inside the container.")
