from sqlalchemy import func, select
from sqlalchemy.orm import Session

from gfms.analytics import get_rows, metrics
from gfms.database import transaction
from gfms.models import Account, BadgeAward, LeagueEntry, Order, Position, now

BADGES = [
    {
        "code": "first_execution",
        "name": "First execution",
        "xp": 100,
        "description": "Complete your first filled order.",
        "target": 1,
    },
    {
        "code": "position_closed",
        "name": "Full cycle",
        "xp": 150,
        "description": "Complete a sell order after opening a position.",
        "target": 1,
    },
    {
        "code": "consistent_review",
        "name": "Consistent analyst",
        "xp": 250,
        "description": "Save portfolio observations on five different UTC days.",
        "target": 5,
    },
    {
        "code": "diversification",
        "name": "Explore diversification",
        "xp": 200,
        "description": "Hold three different assets in your personal portfolio.",
        "target": 3,
    },
    {
        "code": "limit_execution",
        "name": "Price discipline",
        "xp": 200,
        "description": "Complete a filled limit order in your personal account.",
        "target": 1,
    },
]
LESSONS = {
    "first_execution": (
        (
            "A market order uses the current executable quote. Check quote age and "
            "notional before submitting."
        ),
        "Review a quote and submit a small simulated market order.",
        "overview",
    ),
    "position_closed": (
        (
            "Selling reduces your position and realizes profit or loss on the shares "
            "sold. A partial sale also counts here."
        ),
        "Sell shares you already own; compare execution price with your cost basis.",
        "overview",
    ),
    "consistent_review": (
        (
            "A dated valuation helps track performance. Missing prices can prevent a "
            "complete observation."
        ),
        (
            "Save a valuation in Analytics on five distinct UTC dates. Scheduled "
            "valuations also count."
        ),
        "analytics",
    ),
    "diversification": (
        (
            "Different tickers can still share the same risks. Three holdings is an "
            "exploration milestone, not proof of a diversified portfolio."
        ),
        "Research three different assets and build positions using virtual capital.",
        "overview",
    ),
    "limit_execution": (
        (
            "A buy limit sets the maximum price; a sell limit sets the minimum. An order "
            "can remain open indefinitely."
        ),
        (
            "Select Limit in the order ticket, enter a trigger price, then review its "
            "status in Activity. Only a fill earns the badge."
        ),
        "overview",
    ),
}


def progress(db, account, provider):
    filled = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.account_id == account.id, Order.status == "FILLED")
    )
    sold = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(Order.account_id == account.id, Order.status == "FILLED", Order.side == "SELL")
    )
    holdings = db.scalar(
        select(func.count())
        .select_from(Position)
        .where(Position.account_id == account.id, Position.quantity > 0)
    )
    limits = db.scalar(
        select(func.count())
        .select_from(Order)
        .where(
            Order.account_id == account.id, Order.status == "FILLED", Order.order_type == "LIMIT"
        )
    )
    return [
        min(filled, 1),
        min(sold, 1),
        min(len(get_rows(db, account.id, provider)), 5),
        min(holdings, 3),
        min(limits, 1),
    ]


def evaluate(engine, settings, user_id):
    with transaction(engine) as db:
        account = db.scalar(
            select(Account)
            .where(Account.user_id == user_id, Account.scope == "personal")
            .with_for_update()
        )
        values = progress(db, account, settings.market_provider)
        for badge, value in zip(BADGES, values):
            if value >= badge["target"] and not db.get(BadgeAward, (account.id, badge["code"])):
                db.add(BadgeAward(account_id=account.id, code=badge["code"]))
    return summary(engine, settings, user_id)


def summary(engine, settings, user_id):
    with Session(engine) as db:
        account = db.scalar(
            select(Account).where(Account.user_id == user_id, Account.scope == "personal")
        )
        awards = {
            b.code: b.awarded_at
            for b in db.scalars(select(BadgeAward).where(BadgeAward.account_id == account.id))
        }
        values = progress(db, account, settings.market_provider)
        xp = sum(b["xp"] for b in BADGES if b["code"] in awards)
        entry = db.get(LeagueEntry, account.id)
        return {
            "xp": xp,
            "level": 1 + xp // 250,
            "next_level_xp": (1 + xp // 250) * 250,
            "league_alias": entry.alias if entry else None,
            "badges": [
                {
                    **b,
                    "progress": v,
                    "earned_at": awards.get(b["code"]),
                    "lesson": LESSONS[b["code"]][0],
                    "action": LESSONS[b["code"]][1],
                    "view": LESSONS[b["code"]][2],
                    "feedback": "Badge earned. XP is awarded once."
                    if b["code"] in awards
                    else f"{v} of {b['target']} verified milestones completed.",
                }
                for b, v in zip(BADGES, values)
            ],
        }


def join(engine, user_id):
    with transaction(engine) as db:
        account = db.scalar(
            select(Account)
            .where(Account.user_id == user_id, Account.scope == "personal")
            .with_for_update()
        )
        entry = db.get(LeagueEntry, account.id)
        if not entry:
            entry = LeagueEntry(
                account_id=account.id, alias="Trader-" + account.id.replace("-", "")
            )
            db.add(entry)
        return {"alias": entry.alias}


def leave(engine, user_id):
    with transaction(engine) as db:
        account = db.scalar(
            select(Account)
            .where(Account.user_id == user_id, Account.scope == "personal")
            .with_for_update()
        )
        entry = db.get(LeagueEntry, account.id)
        if entry:
            db.delete(entry)
    return {"joined": False}


def leaderboard(engine, settings, user_id):
    results = []
    with Session(engine) as db:
        own = db.scalar(
            select(Account).where(Account.user_id == user_id, Account.scope == "personal")
        )
        entries = list(db.scalars(select(LeagueEntry).order_by(LeagueEntry.joined_at)))
        for entry in entries:
            rows = get_rows(db, entry.account_id, settings.market_provider)
            stats = metrics(rows, settings.market_provider)
            fresh = bool(rows) and (
                settings.market_provider == "finnhub" or now() - rows[-1].captured_at <= 86400
            )
            results.append(
                {
                    "alias": entry.alias,
                    "is_you": entry.account_id == own.id,
                    "sharpe": stats["sharpe"] if fresh else None,
                    "reason": stats["sharpe_reason"]
                    if fresh
                    else "Latest observation is stale or missing.",
                    "observations": len(rows),
                }
            )
    ranked = sorted([r for r in results if r["sharpe"] is not None], key=lambda r: -r["sharpe"])
    previous_score, rank = None, 0
    for index, row in enumerate(ranked, 1):
        if row["sharpe"] != previous_score:
            rank = index
        row["rank"] = rank
        previous_score = row["sharpe"]
    return {
        "items": ranked + [{**r, "rank": None} for r in results if r["sharpe"] is None],
        "provider": settings.market_provider,
        "description": "Opt-in practice league. Ranking uses observed daily Sharpe; "
        "user-driven sampling is not suitable for graded class competitions.",
    }
