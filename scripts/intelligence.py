"""管理员终端工具；先载入服务器环境并完成迁移。不会输出密钥或响应正文。"""

import argparse
import asyncio
import sys

from backend.app.db import SessionLocal, lock_writes
from backend.app.intelligence.config import (
    ACTIVE_SOURCES,
    initialize,
    market_date,
    missing,
)
from backend.app.intelligence.providers import COLLECTORS, FeedError, Gateway
from backend.app.intelligence.scheduler import enqueue, tick
from backend.app.models import now


async def check(source):
    if source not in ACTIVE_SOURCES or source not in COLLECTORS:
        print("该来源已移除或不支持连接检查")
        return 2
    required = missing(source)
    if required:
        print("尚未接入，需要服务器配置：" + "、".join(required))
        return 2
    try:
        result = await COLLECTORS[source](Gateway(), market_date(), {})
        print(
            f"真实连接检查完成：{source}，解析记录 {len(result.items)} 条；不写入业务观测表"
        )
        for warning in sorted(set(result.warnings)):
            print(warning)
        return 0 if not result.warnings else 2
    except FeedError as exc:
        print("连接检查失败：" + str(exc))
        return 1
    except Exception:
        print("连接检查失败：响应格式或本地数据库异常，请确认已迁移")
        return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--check",
        choices=[source for source in ACTIVE_SOURCES if source in COLLECTORS],
        help="实际请求数据源；可能消耗该来源配额，只输出条数，不写业务表",
    )
    group.add_argument(
        "--enqueue", action="store_true", help="向持久队列添加一次手动任务"
    )
    group.add_argument(
        "--worker-once",
        action="store_true",
        help="规划并执行队列中的一个任务，适合独立 worker 运维",
    )
    args = parser.parse_args()
    if args.check:
        return asyncio.run(check(args.check))
    if args.enqueue:
        with SessionLocal() as db:
            lock_writes(db)
            initialize(db)
            row = enqueue(
                db, "manual", market_date(), "manual:" + now().strftime("%Y%m%d%H%M")
            )
            db.commit()
            print(f"任务 #{row.id} 已入队")
        return 0
    asyncio.run(tick())
    return 0


if __name__ == "__main__":
    sys.exit(main())
