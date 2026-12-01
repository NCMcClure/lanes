"""finance_project: a forecast worked out on the person's computer, relayed live, never kept on the hub.

The budget is an invented one with round numbers, so every figure below can be checked by hand:

  today 2026-12-10, on-budget balance 5000
  last three full months (Sep, Oct, Nov): income 3000 each; spending not tied to a schedule -2300, -2400,
  -2500 (average -2400); rent of -1000 each month is tied to a schedule, so it comes from the schedule
  scheduled ahead: rent -1000 on the 1st, one insurance bill of -600 on 2027-02-14, one bonus of +1500 on 2027-03-20
"""
import sys
import threading
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "companion"))

from lanes_companion import finance as c_finance  # noqa: E402

from lanes_hub.auth import OWNER  # noqa: E402
from lanes_hub.connectors import finance  # noqa: E402
from test_companion import Wire  # noqa: E402
from test_hub import URL, call, make, stored  # noqa: E402

TODAY = date(2026, 12, 10)


class FixedDate(date):
    @classmethod
    def today(cls):
        return TODAY


def txn(amount, income=False, offbudget=False, scheduled=False):
    return SimpleNamespace(account=SimpleNamespace(offbudget=offbudget), schedule_id="s1" if scheduled else None,
                           category=SimpleNamespace(is_income=1 if income else 0), get_amount=lambda: Decimal(amount))


HISTORY = [txn(3000, income=True) for _ in range(3)] + [txn(-2300), txn(-2400), txn(-2500)] \
    + [txn(-1000, scheduled=True) for _ in range(3)] + [txn(-5000, offbudget=True)]
SCHEDULED = [{"date": date(2027, m, 1), "name": "Rent", "amount": Decimal(-1000)} for m in range(1, 13)] + [
    {"date": date(2027, 2, 14), "name": "Insurance", "amount": Decimal(-600)},
    {"date": date(2027, 3, 20), "name": "Bonus", "amount": Decimal(1500)}]


class ProjectBook(c_finance.Book):
    """The real Book.project and its averaging, with only the reads from Actual replaced."""
    schedules = True

    def __init__(self, settings):
        self.settings = settings

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def _spending(self, start, end=None, **filters):
        assert (start, end) == (date(2026, 9, 1), date(2026, 12, 1))   # the last three full months
        return HISTORY

    def accounts(self):
        return {"budget_total": 5000.0}

    def _scheduled(self, first, last):
        if not self.schedules:
            raise RuntimeError("schedules not reachable")
        return [s for s in SCHEDULED if first <= s["date"] < last], 0


@pytest.fixture
def finance_hub(tmp_path, monkeypatch):
    monkeypatch.setattr(c_finance, "date", FixedDate)
    app, store = make(tmp_path / "hub", auth="none", connectors=[finance.connector])
    with TestClient(app, base_url=URL) as client:
        yield client, store, Wire(client, store.add_device(OWNER, "server"))


def answering(wire, book=ProjectBook):
    def loop():
        ops = wire.post("finance", {"action": "hello", "wait": 10}).get("ops", [])
        if ops:
            c_finance.live(wire, {}, ops, book=book)
    t = threading.Thread(target=loop)
    t.start()
    time.sleep(0.3)
    return t


def months(out):
    return [(m["month"], m["income"], m["spending"], m["net"], m["ending_balance"]) for m in out["months"]]


def test_projection_matches_the_hand_worked_figures(finance_hub):
    client, _, wire = finance_hub
    t = answering(wire)
    out = call(client, "finance_project", {"months": 3})
    t.join(timeout=15)
    assert out["as_of"] == "2026-12-10" and out["starting_balance"] == 5000.0
    assert months(out) == [("2027-01", 3000.0, -3400.0, -400.0, 4600.0),
                           ("2027-02", 3000.0, -4000.0, -1000.0, 3600.0),
                           ("2027-03", 4500.0, -3400.0, 1100.0, 4700.0)]
    assert out["months"][1]["known"] == [{"date": "2027-02-01", "name": "Rent", "amount": -1000.0},
                                         {"date": "2027-02-14", "name": "Insurance", "amount": -600.0}]
    assert out["lowest_point"] == {"month": "2027-02", "balance": 3600.0}
    assert "Scheduled" in out["method"] and out["method"].count(".") == 1
    assert out["assumptions"] and "not a promise" in out["caveat"]


def test_default_is_three_months_and_a_year_is_allowed(finance_hub):
    client, _, wire = finance_hub
    t = answering(wire)
    assert len(call(client, "finance_project")["months"]) == 3
    t.join(timeout=15)
    t = answering(wire)
    out = call(client, "finance_project", {"months": 12})
    t.join(timeout=15)
    assert [m["month"] for m in out["months"]][-1] == "2027-12"   # runs past the year end correctly


def test_without_reachable_schedules_it_falls_back_to_averages_and_says_so(finance_hub):
    class NoSchedules(ProjectBook):
        schedules = False
    client, _, wire = finance_hub
    t = answering(wire, NoSchedules)
    out = call(client, "finance_project", {"months": 2})
    t.join(timeout=15)
    assert "no scheduled transactions were used" in out["method"]
    # the scheduled rent is still in the history (it is no longer taken out), so the averages carry it
    assert months(out)[0] == ("2027-01", 3000.0, -2400.0, 600.0, 5600.0)


@pytest.mark.parametrize("n", [0, 13, -1])
def test_months_out_of_range_is_refused_before_the_computer_is_asked(finance_hub, n):
    client, store, _ = finance_hub
    assert "1 to 12" in call(client, "finance_project", {"months": n})["error"]
    assert store.pending_ops(OWNER, "finance") == []
    # and the computer refuses it too, were a hub to ask anyway
    out = c_finance.answer({}, {"id": 1, "do": "project", "months": 13}, ProjectBook)
    assert out["ok"] is False and "1 to 12" in out["error"]


def test_an_offline_computer_gets_the_standard_error(finance_hub, monkeypatch):
    from lanes_hub import sdk
    real = sdk.Ctx.wait_done

    async def quick(self, op_id, seconds):
        return await real(self, op_id, 0.2)
    monkeypatch.setattr(sdk.Ctx, "wait_done", quick)
    client, store, _ = finance_hub
    out = call(client, "finance_project", {"months": 3})
    assert "their computer is not answering" in out["error"]
    assert store.pending_ops(OWNER, "finance") == []   # nothing left queued to run later


def test_nothing_about_the_projection_is_written_to_the_hub(finance_hub):
    client, store, wire = finance_hub

    def snapshot():
        return [tuple(r) for r in store.run("select user, connector, key from docs order by 1, 2, 3")]
    c_finance.sync(wire, {"allow_changes": False})
    before = snapshot()
    t = answering(wire)
    out = call(client, "finance_project", {"months": 3})
    t.join(timeout=15)
    assert out["lowest_point"]["balance"] == 3600.0
    assert snapshot() == before == [(OWNER, "finance", "seen")]
    assert store.get_doc(OWNER, "finance", "seen").keys() == {"at", "allow_changes"}
    kept = stored(store) + (store.data_dir / "audit.jsonl").read_bytes()
    for figure in [b"3600", b"4700", b"Insurance", b"5000"]:
        assert figure not in kept
    assert store.pending_ops(OWNER, "finance") == []


def test_a_budget_server_failure_never_carries_its_details_to_the_hub(finance_hub):
    class Down(ProjectBook):
        def __enter__(self):
            raise ConnectionError("actual.lan:5006 password=hunter2 refused")
    client, _, wire = finance_hub
    t = answering(wire, Down)
    out = call(client, "finance_project", {"months": 3})
    t.join(timeout=15)
    assert out == {"error": "the budget server could not be read (ConnectionError)"}
    assert "hunter2" not in str(wire.sent)
