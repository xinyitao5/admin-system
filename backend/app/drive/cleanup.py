import asyncio
import logging
from datetime import timedelta

from sqlalchemy import delete, select

from ..db import SessionLocal, lock_writes
from ..models import now
from .models import File, Folder, Task
from .storage import storage


def cleanup():
    with SessionLocal() as db:
        lock_writes(db)
        cutoff = now() - timedelta(days=30)
        db.execute(delete(File).where(File.deleted_at < cutoff))
        db.execute(delete(Folder).where(Folder.deleted_at < cutoff))
        db.execute(delete(Task).where(Task.created_at < now() - timedelta(days=7)))
        db.commit()
        # 回收无引用对象时与文件写事务互斥。中断后下轮继续。
        lock_writes(db)
        keys = set(db.scalars(select(File.key)))
        for parts in db.scalars(select(Task.parts)):
            keys.update(p["key"] for p in parts.values())
        provider = storage()
        for key in provider.keys():
            if key not in keys:
                provider.remove(key)


async def periodic():
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(cleanup)
        except Exception:
            logging.exception("云盘清理失败，将在下轮重试")
