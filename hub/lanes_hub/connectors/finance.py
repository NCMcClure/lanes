"""Finance: read a budget kept in Actual Budget, and make two small changes to it when asked.

Nothing about the person's money is stored on the hub. Every tool is relayed live to the
companion on their own computer, which talks to their Actual server and answers. If that
computer is off, the tools say so. There is no tool that moves money: Actual is a record of
accounts, not a way to pay from them.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime

from ..sdk import READ, WRITE, Connector, Ctx, ToolError

connector = Connector("finance", "Budget", lane="money", about=(
    "Answers questions about your budget by asking the app on your own computer each time; the hub "
    "keeps no figures, only when it last heard from your computer."))
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


@connector.companion
async def sync(ctx: Ctx, payload: dict) -> dict:
    if payload.get("action") in ("hello", "present"):
        if payload.get("action") == "present":
            ctx.put("seen", {"at": time.time(), "allow_changes": payload.get("allow_changes") is True})
        return {}
    raise ToolError("unknown action")


def _month(month: str) -> str:
    month = month or date.today().strftime("%Y-%m")
    if not MONTH.fullmatch(month):
        raise ToolError("month looks like 2026-03")
    return month


def _may_change(ctx: Ctx) -> None:
    if not (ctx.get("seen") or {}).get("allow_changes"):
        raise ToolError("changes to the budget are switched off on their computer (the default). Do not retry; "
                        "tell them what you would have changed so they can do it in Actual, or switch changes on.")


@connector.tool(READ, "Whether a budget is connected, when the person's computer was last seen, and whether changes "
                      "are allowed. Nothing about their money is kept on the hub; every other tool asks their "
                      "computer live.")
async def status(ctx: Ctx) -> dict:
    seen = ctx.get("seen")
    return {"connected": bool(seen), "changes_allowed": bool(seen and seen["allow_changes"]),
            "last_seen": datetime.fromtimestamp(seen["at"]).isoformat(timespec="minutes") if seen else None}


@connector.tool(READ, "Every open account with its balance, whether it counts toward the budget, and totals.")
async def accounts(ctx: Ctx) -> dict:
    return await ctx.ask({"do": "accounts"}, 30)


@connector.tool(READ, "Transactions since a date (YYYY-MM-DD, default 30 days ago), newest first. Narrow with account "
                      "(a name), search (words in the payee or notes), or uncategorized=true. Transfers between the "
                      "person's own accounts are left out. Spending is negative.")
async def transactions(ctx: Ctx, since: str = "", account: str = "", search: str = "", uncategorized: bool = False,
                       limit: int = 50) -> dict:
    if since and not DAY.fullmatch(since):
        raise ToolError("since looks like 2026-03-01")
    return await ctx.ask({"do": "transactions", "since": since, "account": account[:80], "search": search[:80],
                          "uncategorized": bool(uncategorized), "limit": max(1, min(limit, 200))}, 30)


@connector.tool(READ, "One month of the budget (YYYY-MM, default this month): per category what was budgeted, spent "
                      "and is left, grouped, with income and totals.")
async def month(ctx: Ctx, month: str = "") -> dict:  # noqa: A002
    return await ctx.ask({"do": "month", "month": _month(month)}, 30)


@connector.tool(READ, "A rough forecast of the person's money for the next 1 to 12 months (default 3), worked out on their "
                      "computer from their own Actual Budget: today's on-budget balance, their scheduled (recurring) "
                      "transactions, and the average of the last three full months for everything else. Returns per "
                      "month income, spending (negative), net, ending balance and the scheduled items, plus the lowest "
                      "point and the assumptions. It is an estimate from their own history, not a promise: always "
                      "present it with its assumptions and say what it leaves out.")
async def project(ctx: Ctx, months: int = 3) -> dict:
    if not 1 <= months <= 12:
        raise ToolError("months is a whole number from 1 to 12")
    return await ctx.ask({"do": "project", "months": months}, 30)


@connector.tool(READ, "The budget's categories, by group.")
async def categories(ctx: Ctx) -> dict:
    return await ctx.ask({"do": "categories"}, 30)


@connector.tool(WRITE, "Set what is budgeted for one category in one month. Only when the person asks for it.")
async def set_budget(ctx: Ctx, month: str, category: str, amount: float) -> dict:  # noqa: A002
    _may_change(ctx)
    if not 0 <= amount <= 1_000_000:
        raise ToolError("amount must be zero or more")
    op = {"month": _month(month), "category": category[:80], "amount": round(float(amount), 2)}
    return await ctx.ask({"do": "set_budget", **op, "dry_run": ctx.dry_run}, 30)


@connector.tool(WRITE, "Put one transaction in a category, by its id from finance_transactions. Only when the person "
                       "asks for it.")
async def categorize(ctx: Ctx, transaction_id: str, category: str) -> dict:
    _may_change(ctx)
    return await ctx.ask({"do": "categorize", "transaction_id": transaction_id[:64], "category": category[:80],
                          "dry_run": ctx.dry_run}, 30)
