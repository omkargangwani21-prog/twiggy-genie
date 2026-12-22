"""Create browser identity, persistent turns, and inference reservations."""

import sqlalchemy as sa
from alembic import op


revision = "0002_web_agent"
down_revision = "0001_commerce"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('inference_accounts',
    sa.Column('id', sa.String(length=40), nullable=False),
    sa.Column('mode', sa.String(length=12), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=False),
    sa.Column('rate_version', sa.String(length=80), nullable=False),
    sa.Column('input_micro_per_million', sa.BigInteger(), nullable=False),
    sa.Column('output_micro_per_million', sa.BigInteger(), nullable=False),
    sa.Column('extra_micro', sa.BigInteger(), nullable=False),
    sa.Column('lifetime_limit_micro', sa.BigInteger(), nullable=False),
    sa.Column('screening_limit_micro', sa.BigInteger(), nullable=False),
    sa.Column('verified_until', sa.BigInteger(), nullable=False),
    sa.Column('no_overage', sa.Boolean(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.CheckConstraint("mode IN ('test', 'live')", name='ck_inference_mode'),
    sa.CheckConstraint('input_micro_per_million >= 0 AND output_micro_per_million >= 0 AND extra_micro >= 0 AND lifetime_limit_micro >= 0 AND screening_limit_micro BETWEEN 0 AND lifetime_limit_micro', name='ck_inference_rates'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('conversations',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('pending', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('shown', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id')
    )
    op.create_table('inference_reservations',
    sa.Column('attempt_id', sa.String(length=32), nullable=False),
    sa.Column('account_id', sa.String(length=40), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('rate_version', sa.String(length=80), nullable=False),
    sa.Column('bucket', sa.String(length=12), nullable=False),
    sa.Column('created_at', sa.BigInteger(), nullable=False),
    sa.Column('input_cap', sa.Integer(), nullable=False),
    sa.Column('output_cap', sa.Integer(), nullable=False),
    sa.Column('input_rate', sa.BigInteger(), nullable=False),
    sa.Column('output_rate', sa.BigInteger(), nullable=False),
    sa.Column('extra_micro', sa.BigInteger(), nullable=False),
    sa.Column('held_micro', sa.BigInteger(), nullable=False),
    sa.Column('settled_micro', sa.BigInteger(), nullable=True),
    sa.Column('input_used', sa.Integer(), nullable=True),
    sa.Column('output_used', sa.Integer(), nullable=True),
    sa.CheckConstraint("bucket IN ('normal', 'screening')", name='ck_inference_bucket'),
    sa.CheckConstraint('held_micro >= 0 AND (settled_micro IS NULL OR settled_micro >= 0)', name='ck_reservation_cost'),
    sa.ForeignKeyConstraint(['account_id'], ['inference_accounts.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('attempt_id')
    )
    op.create_index('ix_reservation_account_user_day', 'inference_reservations', ['account_id', 'user_id', 'created_at'], unique=False)
    op.create_table('order_constraints',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('rules', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('web_credentials',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('login', sa.String(length=254), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id'),
    sa.UniqueConstraint('login')
    )
    op.create_table('web_sessions',
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('csrf_digest', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.BigInteger(), nullable=False),
    sa.Column('revoked_at', sa.BigInteger(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_web_sessions_expires_at'), 'web_sessions', ['expires_at'], unique=False)
    op.create_index(op.f('ix_web_sessions_user_id'), 'web_sessions', ['user_id'], unique=False)
    op.create_table('agent_grants',
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('session_digest', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.BigInteger(), nullable=False),
    sa.ForeignKeyConstraint(['session_digest'], ['web_sessions.digest'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_agent_grants_expires_at'), 'agent_grants', ['expires_at'], unique=False)
    op.create_index(op.f('ix_agent_grants_session_digest'), 'agent_grants', ['session_digest'], unique=False)
    op.create_table('turns',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('conversation_id', sa.String(length=32), nullable=False),
    sa.Column('client_id', sa.String(length=128), nullable=False),
    sa.Column('request_digest', sa.String(length=64), nullable=False),
    sa.Column('session_digest', sa.String(length=64), nullable=False),
    sa.Column('state', sa.String(length=12), nullable=False),
    sa.Column('lease_until', sa.BigInteger(), nullable=False),
    sa.Column('event_seq', sa.Integer(), nullable=False),
    sa.CheckConstraint("state IN ('running', 'done', 'failed')", name='ck_turn_state'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['session_digest'], ['web_sessions.digest'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('conversation_id', 'client_id', name='uq_turn_client_id')
    )
    op.create_index(op.f('ix_turns_session_digest'), 'turns', ['session_digest'], unique=False)
    op.create_index('uq_running_turn', 'turns', ['conversation_id'], unique=True, sqlite_where=sa.text("state = 'running'"), postgresql_where=sa.text("state = 'running'"))
    op.create_table('turn_events',
    sa.Column('turn_id', sa.String(length=32), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=24), nullable=False),
    sa.Column('payload', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['turn_id'], ['turns.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('turn_id', 'sequence')
    )


def downgrade():
    op.drop_table('turn_events')
    op.drop_index('uq_running_turn', table_name='turns', sqlite_where=sa.text("state = 'running'"), postgresql_where=sa.text("state = 'running'"))
    op.drop_index(op.f('ix_turns_session_digest'), table_name='turns')
    op.drop_table('turns')
    op.drop_index(op.f('ix_agent_grants_session_digest'), table_name='agent_grants')
    op.drop_index(op.f('ix_agent_grants_expires_at'), table_name='agent_grants')
    op.drop_table('agent_grants')
    op.drop_index(op.f('ix_web_sessions_user_id'), table_name='web_sessions')
    op.drop_index(op.f('ix_web_sessions_expires_at'), table_name='web_sessions')
    op.drop_table('web_sessions')
    op.drop_table('web_credentials')
    op.drop_table('order_constraints')
    op.drop_index('ix_reservation_account_user_day', table_name='inference_reservations')
    op.drop_table('inference_reservations')
    op.drop_table('conversations')
    op.drop_table('inference_accounts')
