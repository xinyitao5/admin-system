from alembic import context

from backend.app import models  # noqa: F401 — 加载所有认证表
from backend.app.db import Base, engine
from backend.app.drive import models as drive_models  # noqa: F401
from backend.app.intelligence import models as intelligence_models  # noqa: F401
from backend.app.reporting import models as reporting_models  # noqa: F401

with engine.connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=engine.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()
