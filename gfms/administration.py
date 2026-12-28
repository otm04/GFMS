"""Instructor controls. Roles can only be granted by the local operator CLI."""

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from gfms.database import transaction
from gfms.models import AdminAudit, Asset, User
from gfms.trading import DomainError


class ActiveChange(BaseModel):
    active: bool


def register_administration(app, engine, user_dependency):
    def administrator(user_id: str = user_dependency):
        with Session(engine) as db:
            user = db.get(User, user_id)
            if not user or not user.is_active or not user.is_admin:
                raise DomainError("ADMIN_REQUIRED", 403)
        return user_id

    dependency = Depends(administrator)

    @app.get("/api/admin/users", tags=["Administration"])
    def users(offset: int = Query(0, ge=0), actor: str = dependency):
        with Session(engine) as db:
            return [
                {"id": u.id, "email": u.email, "active": u.is_active, "is_admin": u.is_admin}
                for u in db.scalars(
                    select(User).order_by(User.created_at, User.id).offset(offset).limit(100)
                )
            ]

    @app.patch("/api/admin/users/{user_id}", tags=["Administration"])
    def update_user(user_id: str, body: ActiveChange, actor: str = dependency):
        with transaction(engine) as db:
            user = db.scalar(select(User).where(User.id == user_id).with_for_update())
            if not user:
                raise DomainError("USER_NOT_FOUND", 404)
            # Administrator lifecycle is an operator action; prevents accidental lockouts.
            if user.is_admin and not body.active:
                raise DomainError("CANNOT_DISABLE_ADMIN", 409)
            user.is_active = body.active
            db.add(
                AdminAudit(
                    actor_id=actor,
                    action="user.enable" if body.active else "user.disable",
                    target=user_id,
                )
            )
        return {"id": user_id, "active": body.active}

    @app.get("/api/admin/assets", tags=["Administration"])
    def assets(offset: int = Query(0, ge=0), actor: str = dependency):
        with Session(engine) as db:
            return [
                {"symbol": a.symbol, "name": a.name, "active": a.enabled}
                for a in db.scalars(select(Asset).order_by(Asset.symbol).offset(offset).limit(100))
            ]

    @app.patch("/api/admin/assets/{symbol}", tags=["Administration"])
    def update_asset(symbol: str, body: ActiveChange, actor: str = dependency):
        with transaction(engine) as db:
            asset = db.get(Asset, symbol)
            if not asset:
                raise DomainError("ASSET_NOT_AVAILABLE", 404)
            asset.enabled = body.active
            db.add(
                AdminAudit(
                    actor_id=actor,
                    action="asset.enable" if body.active else "asset.disable",
                    target=symbol,
                )
            )
        return {"symbol": symbol, "active": body.active}

    @app.get("/api/admin/audit", tags=["Administration"])
    def audit(offset: int = Query(0, ge=0), actor: str = dependency):
        with Session(engine) as db:
            return [
                {
                    "actor": r.actor_id,
                    "action": r.action,
                    "target": r.target,
                    "created_at": r.created_at,
                }
                for r in db.scalars(
                    select(AdminAudit)
                    .order_by(AdminAudit.created_at.desc(), AdminAudit.id)
                    .offset(offset)
                    .limit(100)
                )
            ]

    return dependency
