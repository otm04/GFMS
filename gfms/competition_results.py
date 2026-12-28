"""Freeze historical standings, never substitute post-deadline market prices."""

from sqlalchemy import select

from gfms.analytics import get_rows, metrics
from gfms.database import transaction
from gfms.models import Account, Competition, CompetitionFinal, now
from gfms.trading import DomainError


def standings(db, competition, provider, cutoff):
    result = []
    accounts = list(
        db.scalars(
            select(Account)
            .where(Account.scope == "competition:" + competition.id)
            .order_by(Account.id)
            .with_for_update()
        )
    )
    for account in accounts:
        rows = [
            r
            for r in get_rows(db, account.id, provider)
            if competition.starts_at <= r.captured_at <= cutoff
        ]
        stats = metrics(rows, provider, cutoff)
        eligible = stats["sharpe"] is not None
        if provider != "finnhub" and (not rows or cutoff - rows[-1].captured_at > 86400):
            eligible = False
        result.append(
            {
                "user_id": account.user_id,
                "alias": "Trader-" + account.id,
                "sharpe": stats["sharpe"] if eligible else None,
                "reason": None
                if eligible
                else stats["sharpe_reason"] or "Latest valuation is stale.",
                "observations": stats["observations"],
            }
        )
    result.sort(
        key=lambda r: (-(r["sharpe"] if r["sharpe"] is not None else float("-inf")), r["alias"])
    )
    previous, rank = None, None
    for index, row in enumerate(result, 1):
        if row["sharpe"] is not None:
            if row["sharpe"] != previous:
                rank = index
            previous = row["sharpe"]
            row["rank"] = rank
        else:
            row["rank"] = None
    return result


def competition_results(engine, settings, competition_id, user_id=None):
    with transaction(engine) as db:
        competition = db.scalar(
            select(Competition).where(Competition.id == competition_id).with_for_update()
        )
        if not competition:
            raise DomainError("COMPETITION_NOT_FOUND", 404)
        timestamp = now()
        final = db.get(CompetitionFinal, competition_id)
        if final is None and timestamp >= competition.ends_at:
            final = CompetitionFinal(
                competition_id=competition_id,
                finalized_at=timestamp,
                cutoff=competition.ends_at,
                provider=settings.market_provider,
                results=standings(db, competition, settings.market_provider, competition.ends_at),
            )
            db.add(final)
            db.flush()
        rows = (
            final.results
            if final
            else standings(db, competition, settings.market_provider, timestamp)
        )
        return [
            {
                **{k: v for k, v in row.items() if k != "user_id"},
                "is_you": row["user_id"] == user_id,
                "final": final is not None,
                "cutoff": final.cutoff if final else None,
                "finalized_at": final.finalized_at if final else None,
            }
            for row in rows
        ]


def finalize_due(engine, settings):
    with transaction(engine) as db:
        ids = list(
            db.scalars(
                select(Competition.id).where(
                    Competition.ends_at <= now(),
                    ~Competition.id.in_(select(CompetitionFinal.competition_id)),
                )
            )
        )
    for competition_id in ids:
        competition_results(engine, settings, competition_id)
