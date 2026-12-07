from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import DATABASE_URL

sqlite = DATABASE_URL.startswith("sqlite")
options = (
    {"connect_args": {"check_same_thread": False, "timeout": 30}}
    if sqlite
    else {"isolation_level": "READ COMMITTED", "pool_pre_ping": True}
)
engine = create_engine(DATABASE_URL, **options)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


if sqlite:

    @event.listens_for(engine, "connect")
    def configure_sqlite(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")


class Base(DeclarativeBase):
    pass


def database():
    with SessionLocal() as db:
        yield db


def lock_writes(db):
    if sqlite:
        db.execute(text("BEGIN IMMEDIATE"))
    else:
        # 单行锁串行化身份变更、限流和首次初始化。该行由迁移创建。
        db.execute(text("SELECT id FROM auth_guard WHERE id = 1 FOR UPDATE")).one()
