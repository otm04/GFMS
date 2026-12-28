"""Grant the administrator role to one EXISTING login: python scripts/set_admin.py email."""

import argparse

from sqlalchemy import select

from gfms.config import Settings
from gfms.database import make_engine, transaction
from gfms.models import AdminAudit, User


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("email")
    args = parser.parse_args()
    engine = make_engine(Settings().database_url)
    with transaction(engine) as db:
        user = db.scalar(
            select(User).where(User.email == args.email.strip().lower()).with_for_update()
        )
        if not user:
            raise SystemExit("Existing account not found. Register this email in GFMS first.")
        if not user.is_active:
            raise SystemExit("Account disabled; enable it before granting administrator access.")
        if not user.is_admin:
            user.is_admin = True
            db.add(AdminAudit(actor_id=user.id, action="operator.grant_admin", target=user.id))
        print("Administrator role enabled for", user.email)
    engine.dispose()


if __name__ == "__main__":
    main()
