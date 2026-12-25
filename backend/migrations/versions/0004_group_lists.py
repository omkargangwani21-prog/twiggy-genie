"""One expiring invitation per host."""
from alembic import op
import sqlalchemy as sa

revision = "0004_group_lists"
down_revision = "0003_spend_purpose"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "group_lists",
        sa.Column("host", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("cart_id", sa.String(32), sa.ForeignKey("carts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("restaurant_id", sa.String(4), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("choices", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("group_lists")
