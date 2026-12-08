from ..db import SessionLocal
from .models import Log


def record_failure(user_id, path, address, status):
    with SessionLocal() as db:
        db.add(
            Log(
                user_id=user_id,
                action="文件操作失败",
                target=path[:250],
                ip=address,
                result=f"HTTP {status}",
            )
        )
        db.commit()
