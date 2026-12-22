"""Create the evaluator catalogue and commerce tables."""

import sqlalchemy as sa
from alembic import op


revision = "0001_commerce"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('eval_limits',
    sa.Column('client', sa.String(length=64), nullable=False),
    sa.Column('window_start', sa.Integer(), nullable=False),
    sa.Column('count', sa.Integer(), nullable=False),
    sa.PrimaryKeyConstraint('client', 'window_start')
    )
    op.create_index(op.f('ix_eval_limits_window_start'), 'eval_limits', ['window_start'], unique=False)
    op.create_table('restaurants',
    sa.Column('id', sa.String(length=4), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('city', sa.String(length=16), nullable=False),
    sa.Column('cuisine', sa.String(length=40), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('lat', sa.Float(), nullable=False),
    sa.Column('lng', sa.Float(), nullable=False),
    sa.Column('rating', sa.Float(), nullable=False),
    sa.Column('open_hours', sa.String(length=32), nullable=False),
    sa.Column('is_open', sa.Boolean(), nullable=False),
    sa.Column('price_band', sa.Integer(), nullable=False),
    sa.CheckConstraint('price_band BETWEEN 1 AND 4', name='ck_price_band'),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name='ck_restaurant_rating'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_restaurant_city_open', 'restaurants', ['city', 'is_open'], unique=False)
    op.create_table('users',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('account_kind', sa.String(length=8), nullable=False),
    sa.Column('created_at', sa.Integer(), nullable=False),
    sa.CheckConstraint("account_kind IN ('eval', 'web')", name='ck_account_kind'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('addresses',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('label', sa.String(length=64), nullable=False),
    sa.Column('lat', sa.Float(), nullable=False),
    sa.Column('lng', sa.Float(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('api_tokens',
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('scope', sa.String(length=24), nullable=False),
    sa.Column('expires_at', sa.Integer(), nullable=False),
    sa.Column('revoked_at', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_api_tokens_expires_at'), 'api_tokens', ['expires_at'], unique=False)
    op.create_index(op.f('ix_api_tokens_user_id'), 'api_tokens', ['user_id'], unique=False)
    op.create_table('cart_requests',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('request_id', sa.String(length=128), nullable=False),
    sa.Column('arguments', sa.JSON(), nullable=False),
    sa.Column('result', sa.JSON(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'request_id')
    )
    op.create_table('carts',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('restaurant_id', sa.String(length=4), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('closed_at', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_active_cart', 'carts', ['user_id'], unique=True, sqlite_where=sa.text('closed_at IS NULL'), postgresql_where=sa.text('closed_at IS NULL'))
    op.create_table('dishes',
    sa.Column('id', sa.String(length=5), nullable=False),
    sa.Column('restaurant_id', sa.String(length=4), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('veg_type', sa.String(length=8), nullable=False),
    sa.Column('jain_friendly', sa.Boolean(), nullable=False),
    sa.Column('allergens', sa.JSON(), nullable=False),
    sa.Column('spice_level', sa.Integer(), nullable=False),
    sa.Column('price_paise', sa.Integer(), nullable=False),
    sa.Column('prep_minutes', sa.Integer(), nullable=False),
    sa.Column('rating', sa.Float(), nullable=False),
    sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name='ck_dish_diet'),
    sa.CheckConstraint('price_paise > 0 AND prep_minutes >= 0', name='ck_price_prep'),
    sa.CheckConstraint('rating BETWEEN 0 AND 5', name='ck_dish_rating'),
    sa.CheckConstraint('spice_level BETWEEN 0 AND 5', name='ck_spice'),
    sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_dish_restaurant_price', 'dishes', ['restaurant_id', 'price_paise'], unique=False)
    op.create_table('profiles',
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('city', sa.String(length=16), nullable=False),
    sa.Column('diet', sa.String(length=16), nullable=False),
    sa.Column('allergens', sa.JSON(), nullable=False),
    sa.Column('budget_paise', sa.Integer(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name='ck_profile_diet'),
    sa.CheckConstraint('budget_paise >= 0', name='ck_budget'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('cart_items',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('cart_id', sa.String(length=32), nullable=False),
    sa.Column('dish_id', sa.String(length=5), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.CheckConstraint('quantity BETWEEN 1 AND 99', name='ck_quantity'),
    sa.ForeignKeyConstraint(['cart_id'], ['carts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dish_id'], ['dishes.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('cart_id', 'dish_id', name='uq_cart_dish')
    )
    op.create_table('confirmations',
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('cart_id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('cart_version', sa.Integer(), nullable=False),
    sa.Column('profile_version', sa.Integer(), nullable=False),
    sa.Column('address_version', sa.Integer(), nullable=False),
    sa.Column('snapshot', sa.JSON(), nullable=False),
    sa.Column('expires_at', sa.Integer(), nullable=False),
    sa.Column('extra_nonce', sa.String(length=64), nullable=True),
    sa.Column('extra_expires_at', sa.Integer(), nullable=True),
    sa.Column('superseded_at', sa.Integer(), nullable=True),
    sa.Column('consumed_at', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['cart_id'], ['carts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_confirmations_cart_id'), 'confirmations', ['cart_id'], unique=False)
    op.create_index(op.f('ix_confirmations_user_id'), 'confirmations', ['user_id'], unique=False)
    op.create_index('uq_live_quote', 'confirmations', ['cart_id'], unique=True, sqlite_where=sa.text('consumed_at IS NULL AND superseded_at IS NULL'), postgresql_where=sa.text('consumed_at IS NULL AND superseded_at IS NULL'))
    op.create_table('orders',
    sa.Column('id', sa.String(length=32), nullable=False),
    sa.Column('user_id', sa.String(length=32), nullable=False),
    sa.Column('cart_id', sa.String(length=32), nullable=False),
    sa.Column('confirmation_digest', sa.String(length=64), nullable=False),
    sa.Column('total_paise', sa.Integer(), nullable=False),
    sa.Column('eta_minutes', sa.Integer(), nullable=False),
    sa.Column('destination', sa.String(length=64), nullable=False),
    sa.Column('placed_at', sa.Integer(), nullable=False),
    sa.Column('cancelled_at', sa.Integer(), nullable=True),
    sa.Column('cancel_reason', sa.String(length=300), nullable=True),
    sa.ForeignKeyConstraint(['cart_id'], ['carts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['confirmation_digest'], ['confirmations.digest'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('cart_id'),
    sa.UniqueConstraint('confirmation_digest')
    )
    op.create_index(op.f('ix_orders_user_id'), 'orders', ['user_id'], unique=False)
    op.create_table('order_events',
    sa.Column('order_id', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('at', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'status')
    )
    op.create_table('order_items',
    sa.Column('order_id', sa.String(length=32), nullable=False),
    sa.Column('dish_id', sa.String(length=5), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('unit_price_paise', sa.Integer(), nullable=False),
    sa.Column('quantity', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['dish_id'], ['dishes.id'], ),
    sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('order_id', 'dish_id')
    )



def downgrade():
    op.drop_table('order_items')
    op.drop_table('order_events')
    op.drop_index(op.f('ix_orders_user_id'), table_name='orders')
    op.drop_table('orders')
    op.drop_index('uq_live_quote', table_name='confirmations', sqlite_where=sa.text('consumed_at IS NULL AND superseded_at IS NULL'), postgresql_where=sa.text('consumed_at IS NULL AND superseded_at IS NULL'))
    op.drop_index(op.f('ix_confirmations_user_id'), table_name='confirmations')
    op.drop_index(op.f('ix_confirmations_cart_id'), table_name='confirmations')
    op.drop_table('confirmations')
    op.drop_table('cart_items')
    op.drop_table('profiles')
    op.drop_index('ix_dish_restaurant_price', table_name='dishes')
    op.drop_table('dishes')
    op.drop_index('uq_active_cart', table_name='carts', sqlite_where=sa.text('closed_at IS NULL'), postgresql_where=sa.text('closed_at IS NULL'))
    op.drop_table('carts')
    op.drop_table('cart_requests')
    op.drop_index(op.f('ix_api_tokens_user_id'), table_name='api_tokens')
    op.drop_index(op.f('ix_api_tokens_expires_at'), table_name='api_tokens')
    op.drop_table('api_tokens')
    op.drop_table('addresses')
    op.drop_table('users')
    op.drop_index('ix_restaurant_city_open', table_name='restaurants')
    op.drop_table('restaurants')
    op.drop_index(op.f('ix_eval_limits_window_start'), table_name='eval_limits')
    op.drop_table('eval_limits')
