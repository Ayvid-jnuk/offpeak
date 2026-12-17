"""phase 1 foundation: staff, onboarding gates, menu prices, offer versions, quotes

Revision ID: 7b9c1d2e3f40
Revises: 4f6a2b8c9d10
Create Date: 2026-12-17 12:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '7b9c1d2e3f40'
down_revision: Union[str, Sequence[str], None] = '4f6a2b8c9d10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_ENUMS = {
    'staffrole': ('MANAGER', 'CASHIER'),
    'verificationkind': ('IDENTITY', 'BRANCH', 'SETTLEMENT'),
    'verificationstatus': ('PENDING', 'VERIFIED', 'REJECTED'),
    'offerapprovalstatus': ('DRAFT', 'PENDING_APPROVAL', 'APPROVED', 'REJECTED'),
    'quotestatus': ('ACTIVE', 'BOOKED', 'EXPIRED', 'CANCELLED'),
    'bookingstatus': ('BOOKED', 'VALIDATED', 'EXPIRED', 'CANCELLED'),
}

TS = sa.text('CURRENT_TIMESTAMP')


def _enum(name: str):
    values = NEW_ENUMS[name]
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        return postgresql.ENUM(*values, name=name, create_type=False)
    return sa.Enum(*values, name=name)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'STAFF'")
        for value in ('DRAFT', 'SIMULATED', 'APPROVED', 'SCHEDULED', 'PAUSED', 'ARCHIVED'):
            op.execute(f"ALTER TYPE offerstatus ADD VALUE IF NOT EXISTS '{value}'")
        for name, values in NEW_ENUMS.items():
            postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    # --- Onboarding fields + timezone columns ------------------------------
    for col in (
        sa.Column('legal_owner_name', sa.String(length=255), nullable=True),
        sa.Column('registration_ref', sa.String(length=120), nullable=True),
        sa.Column('branch_name', sa.String(length=255), nullable=True),
        sa.Column('settlement_beneficiary', sa.String(length=255), nullable=True),
        sa.Column('settlement_account_ref', sa.String(length=120), nullable=True),
        sa.Column('timezone', sa.String(length=64), server_default='Asia/Kathmandu', nullable=False),
    ):
        op.add_column('restaurant_applications', col)
    op.add_column(
        'restaurants',
        sa.Column('timezone', sa.String(length=64), server_default='Asia/Kathmandu', nullable=False),
    )
    op.add_column(
        'offers',
        sa.Column('timezone', sa.String(length=64), server_default='Asia/Kathmandu', nullable=False),
    )
    op.add_column('offers', sa.Column('current_version_id', sa.String(length=36), nullable=True))

    # --- Staff & verification gates ---------------------------------------
    op.create_table(
        'merchant_staff',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('role', _enum('staffrole'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_merchant_staff_user'),
        sa.UniqueConstraint('restaurant_id', 'user_id', name='uq_merchant_staff_restaurant_user'),
    )
    op.create_index(op.f('ix_merchant_staff_restaurant_id'), 'merchant_staff', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_merchant_staff_user_id'), 'merchant_staff', ['user_id'], unique=False)

    op.create_table(
        'merchant_verifications',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('application_id', sa.String(length=36), nullable=False),
        sa.Column('kind', _enum('verificationkind'), nullable=False),
        sa.Column('status', _enum('verificationstatus'), nullable=False),
        sa.Column('evidence_ref', sa.Text(), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('reviewed_by_admin_id', sa.String(length=36), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['application_id'], ['restaurant_applications.id']),
        sa.ForeignKeyConstraint(['reviewed_by_admin_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('application_id', 'kind', name='uq_merchant_verification_application_kind'),
    )
    op.create_index(op.f('ix_merchant_verifications_application_id'), 'merchant_verifications', ['application_id'], unique=False)
    op.create_index(op.f('ix_merchant_verifications_status'), 'merchant_verifications', ['status'], unique=False)

    op.create_table(
        'audit_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('actor_role', sa.String(length=32), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('target_type', sa.String(length=100), nullable=False),
        sa.Column('target_id', sa.String(length=36), nullable=False),
        sa.Column('metadata_json', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_audit_events_restaurant_id'), 'audit_events', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_audit_events_action'), 'audit_events', ['action'], unique=False)

    # --- Menu & immutable price versions ----------------------------------
    op.create_table(
        'menu_categories',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('display_order', sa.Integer(), server_default='0', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('restaurant_id', 'name', name='uq_menu_category_restaurant_name'),
    )
    op.create_index(op.f('ix_menu_categories_restaurant_id'), 'menu_categories', ['restaurant_id'], unique=False)

    op.create_table(
        'menu_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('category_id', sa.String(length=36), nullable=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['category_id'], ['menu_categories.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('restaurant_id', 'name', name='uq_menu_item_restaurant_name'),
    )
    op.create_index(op.f('ix_menu_items_restaurant_id'), 'menu_items', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_menu_items_category_id'), 'menu_items', ['category_id'], unique=False)

    op.create_table(
        'menu_price_versions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('menu_item_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('price_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), server_default='NPR', nullable=False),
        sa.Column('effective_from', sa.DateTime(timezone=True), nullable=False),
        sa.Column('effective_to', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('note', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.CheckConstraint('price_cents > 0', name='ck_menu_price_positive'),
        sa.ForeignKeyConstraint(['menu_item_id'], ['menu_items.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('menu_item_id', 'version_no', name='uq_menu_price_item_version'),
    )
    op.create_index(op.f('ix_menu_price_versions_menu_item_id'), 'menu_price_versions', ['menu_item_id'], unique=False)
    op.create_index(op.f('ix_menu_price_versions_restaurant_id'), 'menu_price_versions', ['restaurant_id'], unique=False)

    # --- Offer versions, schedules, capacity, change audit ----------------
    op.create_table(
        'offer_versions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('discount_percent', sa.Integer(), nullable=False),
        sa.Column('discount_type', sa.String(length=32), server_default='PERCENT', nullable=False),
        sa.Column('discount_cap_cents', sa.Integer(), nullable=True),
        sa.Column('min_purchase_cents', sa.Integer(), server_default='0', nullable=False),
        sa.Column('baseline_price_source', sa.String(length=255), nullable=True),
        sa.Column('eligible_item_ids_json', sa.Text(), server_default='[]', nullable=False),
        sa.Column('stacking_policy', sa.String(length=64), server_default='NO_STACKING', nullable=False),
        sa.Column('timezone', sa.String(length=64), server_default='Asia/Kathmandu', nullable=False),
        sa.Column('approval_status', _enum('offerapprovalstatus'), nullable=False),
        sa.Column('content_hash', sa.String(length=128), nullable=True),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('approved_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['approved_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('offer_id', 'version_no', name='uq_offer_version_offer_version'),
    )
    op.create_index(op.f('ix_offer_versions_offer_id'), 'offer_versions', ['offer_id'], unique=False)
    op.create_index(op.f('ix_offer_versions_restaurant_id'), 'offer_versions', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_offer_versions_approval_status'), 'offer_versions', ['approval_status'], unique=False)

    op.create_table(
        'offer_schedules',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('offer_version_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('day_of_week', sa.Integer(), nullable=True),
        sa.Column('start_time', sa.Time(), nullable=False),
        sa.Column('end_time', sa.Time(), nullable=False),
        sa.Column('valid_from', sa.Date(), nullable=False),
        sa.Column('valid_to', sa.Date(), nullable=False),
        sa.Column('timezone', sa.String(length=64), server_default='Asia/Kathmandu', nullable=False),
        sa.Column('capacity_per_slot', sa.Integer(), nullable=False),
        sa.Column('booking_limit_per_diner', sa.Integer(), server_default='1', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['offer_version_id'], ['offer_versions.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_offer_schedules_offer_id'), 'offer_schedules', ['offer_id'], unique=False)
    op.create_index(op.f('ix_offer_schedules_offer_version_id'), 'offer_schedules', ['offer_version_id'], unique=False)
    op.create_index(op.f('ix_offer_schedules_restaurant_id'), 'offer_schedules', ['restaurant_id'], unique=False)

    op.create_table(
        'offer_capacity_reservations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('schedule_id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('slot_date', sa.Date(), nullable=False),
        sa.Column('capacity', sa.Integer(), nullable=False),
        sa.Column('booked_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.CheckConstraint('booked_count >= 0', name='ck_offer_capacity_nonneg'),
        sa.CheckConstraint('booked_count <= capacity', name='ck_offer_capacity_not_over'),
        sa.ForeignKeyConstraint(['schedule_id'], ['offer_schedules.id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('schedule_id', 'slot_date', name='uq_offer_capacity_schedule_date'),
    )
    op.create_index(op.f('ix_offer_capacity_reservations_schedule_id'), 'offer_capacity_reservations', ['schedule_id'], unique=False)
    op.create_index(op.f('ix_offer_capacity_reservations_offer_id'), 'offer_capacity_reservations', ['offer_id'], unique=False)
    op.create_index(op.f('ix_offer_capacity_reservations_slot_date'), 'offer_capacity_reservations', ['slot_date'], unique=False)

    op.create_table(
        'offer_change_audit',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('offer_version_id', sa.String(length=36), nullable=True),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('before_json', sa.Text(), nullable=True),
        sa.Column('after_json', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['offer_version_id'], ['offer_versions.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_offer_change_audit_offer_id'), 'offer_change_audit', ['offer_id'], unique=False)
    op.create_index(op.f('ix_offer_change_audit_restaurant_id'), 'offer_change_audit', ['restaurant_id'], unique=False)

    # --- Quotes & bookings ------------------------------------------------
    op.create_table(
        'offer_quotes',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('quote_ref', sa.String(length=64), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('offer_version_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('schedule_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('slot_date', sa.Date(), nullable=False),
        sa.Column('subtotal_cents', sa.Integer(), nullable=False),
        sa.Column('discount_amount_cents', sa.Integer(), nullable=False),
        sa.Column('total_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), server_default='NPR', nullable=False),
        sa.Column('baseline_snapshot_json', sa.Text(), nullable=False),
        sa.Column('offer_snapshot_json', sa.Text(), nullable=False),
        sa.Column('quote_hash', sa.String(length=128), nullable=False),
        sa.Column('quote_signature', sa.String(length=128), nullable=False),
        sa.Column('status', _enum('quotestatus'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('booked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['offer_version_id'], ['offer_versions.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['schedule_id'], ['offer_schedules.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_offer_quotes_quote_ref'), 'offer_quotes', ['quote_ref'], unique=True)
    for col in ('offer_id', 'offer_version_id', 'restaurant_id', 'schedule_id', 'diner_id', 'slot_date', 'status'):
        op.create_index(op.f(f'ix_offer_quotes_{col}'), 'offer_quotes', [col], unique=False)

    op.create_table(
        'offer_bookings',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('booking_ref', sa.String(length=64), nullable=False),
        sa.Column('booking_code', sa.String(length=32), nullable=False),
        sa.Column('quote_id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('offer_version_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('schedule_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('slot_date', sa.Date(), nullable=False),
        sa.Column('slot_start_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('slot_end_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('subtotal_cents', sa.Integer(), nullable=False),
        sa.Column('discount_amount_cents', sa.Integer(), nullable=False),
        sa.Column('total_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), server_default='NPR', nullable=False),
        sa.Column('status', _enum('bookingstatus'), nullable=False),
        sa.Column('idempotency_key', sa.String(length=160), nullable=True),
        sa.Column('valid_until', sa.DateTime(timezone=True), nullable=False),
        sa.Column('validated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('validated_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['quote_id'], ['offer_quotes.id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['offer_version_id'], ['offer_versions.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['schedule_id'], ['offer_schedules.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['validated_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('quote_id', name='uq_offer_booking_quote'),
        sa.UniqueConstraint('idempotency_key', name='uq_offer_booking_idempotency'),
    )
    op.create_index(op.f('ix_offer_bookings_booking_ref'), 'offer_bookings', ['booking_ref'], unique=True)
    op.create_index(op.f('ix_offer_bookings_booking_code'), 'offer_bookings', ['booking_code'], unique=True)
    for col in (
        'quote_id', 'offer_id', 'offer_version_id', 'restaurant_id',
        'schedule_id', 'diner_id', 'slot_date', 'status',
    ):
        op.create_index(op.f(f'ix_offer_bookings_{col}'), 'offer_bookings', [col], unique=False)


def downgrade() -> None:
    op.drop_table('offer_bookings')
    op.drop_table('offer_quotes')
    op.drop_table('offer_change_audit')
    op.drop_table('offer_capacity_reservations')
    op.drop_table('offer_schedules')
    op.drop_table('offer_versions')
    op.drop_table('menu_price_versions')
    op.drop_table('menu_items')
    op.drop_table('menu_categories')
    op.drop_table('audit_events')
    op.drop_table('merchant_verifications')
    op.drop_table('merchant_staff')

    op.drop_column('offers', 'current_version_id')
    op.drop_column('offers', 'timezone')
    op.drop_column('restaurants', 'timezone')
    for col in (
        'timezone', 'settlement_account_ref', 'settlement_beneficiary',
        'branch_name', 'registration_ref', 'legal_owner_name',
    ):
        op.drop_column('restaurant_applications', col)

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for name in NEW_ENUMS:
            postgresql.ENUM(name=name).drop(bind, checkfirst=True)
        # Values added to existing enums (userrole/offerstatus) are intentionally
        # left in place: PostgreSQL cannot safely remove enum values in-place.
