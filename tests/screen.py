"""Lets a test use the officer's review screen, which is drawn by review.js.

The tests don't run JavaScript. They read what the screen is given, and send the same
message the browser sends when someone clicks.
"""

import json

from streamlit.proto.WidgetStates_pb2 import WidgetStates


def _screen(app):
    return next(x for x in app.get("bidi_component"))


def given(app) -> dict:
    """What the page gave the screen to draw."""
    return json.loads(_screen(app).proto.json)


def send(app, kind, **details):
    """One click on the screen. Streamlit's test tool has no public way to do this."""
    states = WidgetStates()
    widget = states.widgets.add()
    widget.id = f"$$STREAMLIT_INTERNAL_KEY_{_screen(app).proto.id}__events"
    action = {"event": "action", "value": {"kind": kind, **details}}
    widget.json_trigger_value = json.dumps([action])
    app = app._run(states)
    assert not app.exception
    assert not [e for e in app.error if "Something went wrong" in e.value]
    return app


def open_bidder(app, bidder_id, finding=None, place=0):
    bidder = next(b for b in given(app)["bidders"] if b["id"] == bidder_id)
    finding = bidder["start"] if finding is None else finding
    where = {"bidder": bidder_id, "finding": finding, "place": place}
    return send(app, "open", **where)
