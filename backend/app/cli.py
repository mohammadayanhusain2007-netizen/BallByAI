import argparse
import asyncio
import getpass
import hmac
import sys

from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import AdminAuditLog, User


async def bootstrap_admin(email: str, supplied_token: str) -> None:
    if not settings.admin_bootstrap_token:
        raise RuntimeError("Set ADMIN_BOOTSTRAP_TOKEN before running admin bootstrap.")
    if not hmac.compare_digest(supplied_token, settings.admin_bootstrap_token):
        raise RuntimeError("Bootstrap token did not match.")
    async with SessionLocal() as db:
        existing_admin = await db.scalar(select(User.id).where(User.role == "admin").limit(1))
        if existing_admin:
            raise RuntimeError("An admin account already exists; bootstrap is a one-time operation.")
        user = await db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            raise RuntimeError("Create the account through normal signup before bootstrapping it.")
        user.role = "admin"
        db.add(AdminAuditLog(
            actor_id=user.id,
            action="admin.bootstrap.completed",
            entity_type="user",
            entity_id=user.id,
            detail="One-time CLI bootstrap",
        ))
        await db.commit()
        print(f"Admin role granted to {user.email}. Remove ADMIN_BOOTSTRAP_TOKEN from the environment.")


def main() -> None:
    parser = argparse.ArgumentParser(description="BallByAI administrative maintenance commands")
    parser.add_argument("command", choices=["bootstrap-admin"])
    parser.add_argument("email")
    args = parser.parse_args()
    token = getpass.getpass("One-time admin bootstrap token: ")
    try:
        asyncio.run(bootstrap_admin(args.email, token))
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
