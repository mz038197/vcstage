"""The order of the one list of step 2 (docs/adr/0013): the number on the platform. What the project needs, and what is
not in the Space, comes first. The state and the pages do not count, so a row stays in its place.

It works with the rows of project_agents_list. row["place"] is the number of its agent in this Space, or None.
"""

from __future__ import annotations


def ordered(rows: list[dict]) -> list[dict]:
    """The files come before the connected agents. With the same number, or without one, the file and the name decide."""
    def key(row: dict) -> tuple:
        only_app = row["place"] is None and row["agent_id"] is None and row["app_id"] is not None and row["state"] != "gone"
        group = 2 if only_app else 0 if row["place"] is None else 1   # only_app: it is there, but nobody knows its number
        return (group, row["place"] or 0, row["file"] is None, row["file"] or "", row["app_id"] or 0, row["name"])
    return sorted(rows, key=key)
