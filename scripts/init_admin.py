"""从项目根目录执行 python -m scripts.init_admin。"""

import argparse
import getpass
import secrets
from datetime import timedelta

from sqlalchemy import select

from backend.app.db import SessionLocal, lock_writes
from backend.app.models import Ticket, User
from backend.app.security import hasher, issue, revoke


def main():
    parser = argparse.ArgumentParser(description="首次创建管理员 admin")
    parser.add_argument(
        "--invite", action="store_true", help="生成 24 小时有效的一次性密码设置链接"
    )
    args = parser.parse_args()
    password = (
        secrets.token_urlsafe(48)
        if args.invite
        else getpass.getpass("管理员密码（12–128 位）：")
    )
    if not 12 <= len(password) <= 128:
        raise SystemExit("密码长度必须为 12–128 位")
    if not args.invite and password != getpass.getpass("再次输入密码："):
        raise SystemExit("两次密码不一致")
    with SessionLocal() as db:
        lock_writes(db)
        user = db.scalar(select(User).limit(1))
        if user:
            pending = db.scalar(
                select(Ticket).where(Ticket.user_id == user.id, Ticket.kind == "setup")
            )
            if not pending or user.status != "disabled":
                raise SystemExit("系统已初始化")
            revoke(db, user.id)
        else:
            user = User(username="admin", nickname="系统管理员", role="admin")
            db.add(user)
        user.password_hash = hasher.hash(password)
        user.status = "disabled" if args.invite else "active"
        db.flush()
        token = issue(db, user, "setup", timedelta(hours=24)) if args.invite else None
        db.commit()
    print(f"/activate#{token}" if token else "管理员已创建")


if __name__ == "__main__":
    main()
