"""Plain-code stand-ins for the AI tasks whose input can't be known in advance.

They serve the fake AI, and "plan_lookup" is also the simple planner that the AI
investigation is compared with.
"""


def plan_lookup(question: dict) -> dict:
    """Follow the registry from the odd name out until nothing new turns up."""
    done = {entry["argument"] for entry in question["lookups_so_far"]}
    ids = [v for v in question["known_values"] if any(c.isdigit() for c in v)]
    names = [v for v in question["known_values"] if v not in ids]
    for name in [n for n in names if n != question["main_name"]]:
        if name not in done:
            return {
                "action": "lookup",
                "tool": "registry",
                "argument": name,
                "reason": "The registry shows whether this name was changed.",
            }
    return {"action": "stop", "reason": "There are no more names to look up."}


def explain(question: dict) -> dict:
    return {
        "sentences": [
            {"text": problem["message"], "check_ids": [problem["check_id"]]}
            for problem in question["problems"]
        ]
    }


def look_again(question: dict) -> dict:
    """The fixed answers are complete, so there is never anything more to find."""
    return {"documents": []}


SCRIPTS = {
    "investigate": plan_lookup,
    "explain": explain,
    "second_look": look_again,
}
