"""Retain historical holds while separating new spending purposes."""
from alembic import op
import sqlalchemy as sa

revision = "0003_spend_purpose"
down_revision = "0002_web_agent"
branch_labels = depends_on = None


def upgrade():
    op.add_column("inference_reservations", sa.Column("purpose", sa.String(16)))


def downgrade():
    op.drop_column("inference_reservations", "purpose")
