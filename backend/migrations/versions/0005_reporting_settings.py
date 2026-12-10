"""运营填报人民币汇率设置。"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reporting_settings",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("usd_to_cny", sa.Numeric(10, 6), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name="reporting_settings_singleton"),
        sa.CheckConstraint(
            "usd_to_cny > 0 AND usd_to_cny <= 1000", name="reporting_cny_rate_range"
        ),
    )


def downgrade():
    op.drop_table("reporting_settings")
