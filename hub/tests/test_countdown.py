"""The worked example from docs/connector-guide.md. If this file changes, the guide does too."""
from datetime import date, timedelta

from starlette.testclient import TestClient

from lanes_hub.connectors import countdown
from test_hub import URL, call, make


def day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def test_countdowns_are_kept_sorted_and_wake_the_lane_once_a_day(tmp_path):
    app, _ = make(tmp_path, auth="none", connectors=[countdown.connector])
    with TestClient(app, base_url=URL) as client:
        assert call(client, "countdown_add", {"name": "Trip to Lisbon", "on": day(40)})["days_left"] == 40
        assert call(client, "pulse", {"lane": "daily"}) == {"wake": False, "items": []}

        call(client, "countdown_add", {"name": "Concert", "on": day(2)})
        assert [e["name"] for e in call(client, "countdown_upcoming")["events"]] == ["Concert", "Trip to Lisbon"]

        woke = call(client, "pulse", {"lane": "daily"})
        assert woke["wake"] and woke["items"][0]["events"][0]["name"] == "Concert"
        assert call(client, "pulse", {"lane": "daily"})["wake"] is False   # said once today

        assert "passed" in call(client, "countdown_add", {"name": "Old", "on": day(-1)})["error"]
        assert "2027" in call(client, "countdown_add", {"name": "Bad", "on": "next week"})["error"]
        assert call(client, "countdown_remove", {"name": "concert"}) == {"removed": "concert"}
        assert "no countdown" in call(client, "countdown_remove", {"name": "concert"})["error"]
