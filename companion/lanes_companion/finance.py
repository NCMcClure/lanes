"""Answer the hub's questions about a budget kept in Actual Budget (actualbudget.org).

Needs the `actualpy` package (`pip install lanes-companion[finance]`). The server password
stays in this computer's settings file. Nothing is pushed to the hub ahead of time: each answer
is produced when asked, and the hub keeps none of them.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal


class BudgetError(Exception):
    pass


def money(value) -> float:
    return float(round(Decimal(value or 0), 2))


CENT = Decimal("0.01")


def month_start(day: date, back: int = 0) -> date:
    """First day of the month `back` months from day's month (negative is earlier)."""
    index = day.year * 12 + day.month - 1 + back
    return date(index // 12, index % 12 + 1, 1)


def projection(today: date, balance: Decimal, baseline: dict, scheduled: list, months: int, schedules_read: bool,
               skipped: int = 0) -> dict:
    """Roll the on-budget balance forward `months` whole months, starting next month.

    baseline: {"income": Decimal, "spending": Decimal (negative)}, a month's typical amounts for what
    no schedule covers. scheduled: [{"date": date, "name": str, "amount": Decimal (signed)}]. Pure
    arithmetic, no budget access, so it can be checked by hand."""
    rows, low, running = [], None, Decimal(balance)
    for i in range(1, months + 1):
        first, after = month_start(today, i), month_start(today, i + 1)
        known = sorted((s for s in scheduled if first <= s["date"] < after), key=lambda s: (s["date"], s["name"]))
        income = baseline["income"] + sum((s["amount"] for s in known if s["amount"] > 0), Decimal(0))
        spending = baseline["spending"] + sum((s["amount"] for s in known if s["amount"] < 0), Decimal(0))
        running += income + spending
        rows.append({"month": first.strftime("%Y-%m"), "income": money(income), "spending": money(spending),
                     "net": money(income + spending), "ending_balance": money(running),
                     "known": [{"date": s["date"].isoformat(), "name": s["name"], "amount": money(s["amount"])} for s in known]})
        if low is None or running < low[1]:
            low = (rows[-1]["month"], running)
    if schedules_read:
        method = ("Scheduled transactions from Actual, plus the average of the last three full months for everything "
                  "not tied to a schedule.")
    else:
        method = "Average of the last three full months of income and spending; no scheduled transactions were used."
    assumptions = [
        "Starts from today's balance across on-budget accounts; what is left to happen in the rest of this month is not modelled.",
        "Income and spending not tied to a schedule repeat at the average of the last three full months, "
        "with transfers between the person's own accounts left out.",
    ]
    if schedules_read:
        assumptions.append("Each scheduled item lands on its scheduled date at its scheduled amount (the middle of a range, "
                           "for a schedule set to a range); the amounts of past transactions linked to schedules are "
                           "taken out of the averages so they are not counted twice.")
    if skipped:
        assumptions.append(f"{skipped} schedule(s) could not be read and are not included.")
    return {"as_of": today.isoformat(), "method": method, "starting_balance": money(balance), "months": rows,
            "lowest_point": {"month": low[0], "balance": money(low[1])} if low else None, "assumptions": assumptions,
            "caveat": "A projection from past months, not a promise."}


class Book:
    """One open budget. Use as a context manager; changes reach the server only on commit()."""

    def __init__(self, settings: dict):
        self.s = settings
        if not (settings.get("server_url") and settings.get("password") and settings.get("budget")):
            raise SystemExit("[finance] needs server_url, password and budget (the budget's name or sync id).")

    def __enter__(self):
        try:
            from actual import Actual
        except ImportError:
            raise SystemExit("The finance source needs the actualpy package: pip install 'lanes-companion[finance]'") from None
        self.actual = Actual(base_url=self.s["server_url"], password=self.s["password"],
                             encryption_password=self.s.get("encryption_password") or None)
        self.actual.__enter__()
        try:
            wanted = self.s["budget"]
            files = [f for f in self.actual.list_user_files().data if not getattr(f, "deleted", False)]
            match = [f for f in files if wanted in (f.name, f.group_id, f.file_id)]
            if len(match) != 1:
                raise BudgetError(f"expected one budget called {wanted!r} on the server, found {len(match)}")
            self.actual.set_file(match[0])
            self.actual.download_budget(self.s.get("encryption_password") or None)
        except Exception:
            self.actual.__exit__(None, None, None)
            raise
        self.session = self.actual.session
        return self

    def __exit__(self, *exc):
        self.actual.__exit__(*exc)

    # -- reading
    def accounts(self) -> dict:
        from actual.queries import get_accounts
        rows = [{"name": a.name, "balance": money(a.balance), "counts_toward_budget": not a.offbudget}
                for a in get_accounts(self.session, closed=False)]
        return {"accounts": rows, "budget_total": money(sum(Decimal(str(r["balance"])) for r in rows if r["counts_toward_budget"])),
                "off_budget_total": money(sum(Decimal(str(r["balance"])) for r in rows if not r["counts_toward_budget"]))}

    @staticmethod
    def _shape(t) -> dict:
        return {"id": t.id, "date": t.get_date().isoformat(), "amount": money(t.get_amount()), "account": t.account.name if t.account else None,
                "payee": t.payee.name if t.payee else None, "category": t.category.name if t.category else None,
                "notes": (t.notes or "")[:160] or None, "cleared": bool(t.cleared)}

    def _spending(self, start: date, end: date | None = None, **filters) -> list:
        """Real money in and out: no transfers between the person's own accounts, no split parents."""
        from actual.queries import get_transactions
        return [t for t in get_transactions(self.session, start_date=start, end_date=end, **filters)
                if not t.transferred_id and not t.is_parent]

    def transactions(self, since: str = "", account: str = "", search: str = "", uncategorized: bool = False, limit: int = 50) -> dict:
        start = date.fromisoformat(since) if since else date.today() - timedelta(days=30)
        rows = self._spending(start, **({"account": account} if account else {}))
        if search:
            words = search.lower().split()
            rows = [t for t in rows if all(w in f"{t.payee.name if t.payee else ''} {t.notes or ''} {t.imported_description or ''}".lower() for w in words)]
        if uncategorized:
            rows = [t for t in rows if t.category is None and not (t.account and t.account.offbudget)]
        rows.sort(key=lambda t: (t.get_date(), t.sort_order or 0), reverse=True)
        return {"since": start.isoformat(), "count": len(rows), "transactions": [self._shape(t) for t in rows[:limit]]}

    def month(self, month: str) -> dict:
        from actual.queries import get_accumulated_budgeted_balance, get_budgets, get_category_groups
        start = date.fromisoformat(month + "-01")
        end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
        budgeted = {b.category_id: b.get_amount() for b in get_budgets(self.session, start)}
        spent: dict = {}
        for t in self._spending(start, end):
            if t.category_id and not (t.account and t.account.offbudget):
                spent[t.category_id] = spent.get(t.category_id, Decimal(0)) + t.get_amount()
        groups, income, totals = [], Decimal(0), {"budgeted": Decimal(0), "spent": Decimal(0)}
        for g in get_category_groups(self.session):
            cats = [c for c in g.categories if not c.tombstone and not c.hidden]
            if g.is_income:
                income += sum((spent.get(c.id, Decimal(0)) for c in cats), Decimal(0))
                continue
            rows = []
            for c in cats:
                b, s = budgeted.get(c.id, Decimal(0)), spent.get(c.id, Decimal(0))
                if not b and not s:
                    continue
                rows.append({"category": c.name, "budgeted": money(b), "spent": money(-s),
                             "left": money(get_accumulated_budgeted_balance(self.session, start, c))})
                totals["budgeted"] += b
                totals["spent"] += -s
            if rows:
                groups.append({"group": g.name, "categories": rows})
        return {"month": month, "income": money(income), "budgeted": money(totals["budgeted"]), "spent": money(totals["spent"]),
                "groups": groups, "note": "left includes what carried over from earlier months"}

    def categories(self) -> dict:
        from actual.queries import get_category_groups
        return {"groups": [{"group": g.name, "income": bool(g.is_income),
                            "categories": [c.name for c in g.categories if not c.tombstone and not c.hidden]}
                           for g in get_category_groups(self.session) if not g.hidden]}

    def _scheduled(self, first: date, last: date) -> tuple[list, int]:
        """Occurrences of the person's schedules in [first, last), skipping any that cannot be read. Returns
        (occurrences, number of schedules skipped)."""
        from actual.database import Accounts, Payees
        from actual.queries import get_schedules
        from actual.rules import Condition
        from actual.schedules import Schedule
        found, skipped = [], 0
        for sch in get_schedules(self.session):
            try:
                if not sch.rule or not sch.rule.conditions:
                    raise ValueError("no rule")
                conds = {c["field"]: Condition.model_validate(c) for c in json.loads(sch.rule.conditions)
                         if c.get("field") in ("date", "amount", "acct", "description")}
                when, amount = conds["date"].get_value(), conds["amount"]
                value = amount.get_value()
                if hasattr(value, "num_1"):
                    cents = (Decimal(value.num_1) + Decimal(value.num_2)) / 2
                else:
                    cents = Decimal(int(value))
                acct = self.session.get(Accounts, conds["acct"].value) if conds.get("acct") and conds["acct"].value else None
                payee = self.session.get(Payees, conds["description"].value) if conds.get("description") and conds["description"].value else None
                if acct is not None and acct.offbudget:
                    continue
                if payee is not None and payee.transfer_acct:
                    other = self.session.get(Accounts, payee.transfer_acct)
                    if other is not None and not other.offbudget and (acct is None or not acct.offbudget):
                        continue   # between two of their own on-budget accounts: moves no money
                if isinstance(when, Schedule):
                    days = [d for d in when.xafter(first, 400) if d < last]
                else:
                    days = [when] if first <= when < last else []
                name = (sch.name or (payee.name if payee is not None else None) or "scheduled")[:80]
                found += [{"date": d, "name": name, "amount": cents / 100} for d in days]
            except Exception:  # noqa: BLE001  (a rule form this code does not understand: leave it out, and say so)
                skipped += 1
        return found, skipped

    def _project_inputs(self, today: date) -> dict:
        """Everything the projection needs, read from the budget: balance, the average of the last three full
        months for what no schedule covers, and the scheduled items for the next twelve months."""
        start, end = month_start(today, -3), month_start(today)
        income = spending = Decimal(0)
        for t in self._spending(start, end):
            if t.account and t.account.offbudget:
                continue
            if t.schedule_id:
                continue   # a scheduled item is projected from its schedule instead
            amount = t.get_amount()
            if t.category is not None and t.category.is_income or (t.category is None and amount > 0):
                income += amount
            else:
                spending += amount
        scheduled, skipped, read = [], 0, True
        try:
            scheduled, skipped = self._scheduled(month_start(today, 1), month_start(today, 13))
        except Exception:  # noqa: BLE001  (schedules not reachable at all: fall back to the averages)
            read = False
        return {"balance": Decimal(str(self.accounts()["budget_total"])),
                "baseline": {"income": (income / 3).quantize(CENT), "spending": (spending / 3).quantize(CENT)},
                "scheduled": scheduled, "schedules_read": read, "skipped": skipped}

    def project(self, months: int = 3) -> dict:
        today = date.today()
        return projection(today, months=months, **self._project_inputs(today))

    # -- the two changes
    def _category(self, name: str):
        from actual.queries import get_categories
        found = [c for c in get_categories(self.session) if c.name.lower() == name.strip().lower()]
        if len(found) != 1:
            raise BudgetError(f"no single category called {name!r}; finance_categories lists them")
        return found[0]

    def set_budget(self, month: str, category: str, amount: float, dry_run: bool) -> dict:
        from actual.queries import create_budget, get_budgets
        cat, start = self._category(category), date.fromisoformat(month + "-01")
        before = next((money(b.get_amount()) for b in get_budgets(self.session, start, cat)), 0.0)
        change = {"month": month, "category": cat.name, "from": before, "to": money(amount)}
        if dry_run:
            return {"would_set": change}
        create_budget(self.session, start, cat, Decimal(str(amount)))
        self.actual.commit()
        return {"set": change}

    def categorize(self, transaction_id: str, category: str, dry_run: bool) -> dict:
        from actual.database import Transactions
        cat, t = self._category(category), self.session.get(Transactions, transaction_id)
        if t is None or t.tombstone:
            raise BudgetError("no transaction with that id; finance_transactions lists them")
        change = {**self._shape(t), "category_from": t.category.name if t.category else None, "category_to": cat.name}
        if dry_run:
            return {"would_categorize": change}
        t.category_id = cat.id
        self.actual.commit()
        return {"categorized": change}


READS = ("accounts", "transactions", "month", "categories", "project")
CHANGES = ("set_budget", "categorize")


def answer(settings: dict, op: dict, book=Book) -> dict:
    """One relayed question, as the ack the hub is waiting for."""
    do = op.get("do")
    args = {k: v for k, v in op.items() if k not in ("id", "do")}
    try:
        if do not in READS + CHANGES:
            raise BudgetError("unknown request")
        if do in CHANGES and settings.get("allow_changes") is not True:
            raise BudgetError("changes to the budget are switched off on this computer")
        if do == "project" and not (isinstance(args.get("months"), int) and 1 <= args["months"] <= 12):
            raise BudgetError("months is a whole number from 1 to 12")
        with book(settings) as b:
            return {"id": op["id"], "ok": True, "result": getattr(b, do)(**args)}
    except BudgetError as e:
        return {"id": op.get("id"), "ok": False, "error": str(e)[:300]}
    except Exception as e:  # noqa: BLE001  (library and network errors of many kinds; never their details)
        return {"id": op.get("id"), "ok": False, "error": f"the budget server could not be read ({type(e).__name__})"}


def sync(hub, settings: dict, log=print) -> dict:
    """Nothing is pushed: this only tells the hub the budget is reachable and whether changes are allowed."""
    hub.post("finance", {"action": "present", "allow_changes": settings.get("allow_changes") is True})
    return {"present": 1}


def live(hub, settings: dict, ops: list, log=print, book=Book) -> None:
    hub.post("finance", {"action": "hello", "acks": [answer(settings, op, book) for op in ops]})
