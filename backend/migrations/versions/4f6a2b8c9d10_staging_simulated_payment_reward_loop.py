"""staging simulated payment/reward loop

Revision ID: 4f6a2b8c9d10
Revises: 0e50f057a160
Create Date: 2026-12-17 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '4f6a2b8c9d10'
down_revision: Union[str, Sequence[str], None] = '0e50f057a160'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SIM_LABEL = 'SIMULATED — NO REAL MONEY MOVED'

ENUMS = {
    'merchantplantype': ('PERFORMANCE', 'ANNUAL'),
    'paymentintentstatus': (
        'CREATED', 'PROVIDER_PENDING', 'SUCCEEDED', 'SETTLEMENT_PENDING', 'SETTLED',
        'FAILED', 'CANCELLED', 'EXPIRED', 'UNKNOWN', 'REFUND_PENDING',
        'PARTIALLY_REFUNDED', 'REFUNDED', 'DISPUTED', 'CHARGEBACK',
    ),
    'ledgeraccounttype': ('ASSET', 'LIABILITY', 'REVENUE', 'EXPENSE', 'EQUITY'),
    'ledgerdirection': ('DEBIT', 'CREDIT'),
    'refundstatus': ('COMPLETED', 'FAILED'),
    'loyaltytier': ('NEWCOMER', 'SILVER', 'GOLD', 'PLATINUM'),
    'rewardentitlementstatus': (
        'RESERVED_BUDGET', 'ISSUED', 'CLAIMED', 'REDEEMED', 'EXPIRED', 'CANCELLED',
    ),
    'rewardreservationstatus': ('RESERVED', 'CONSUMED', 'RELEASED', 'EXPIRED'),
}


def _enum(name: str):
    values = ENUMS[name]
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        return postgresql.ENUM(*values, name=name, create_type=False)
    return sa.Enum(*values, name=name)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("ALTER TYPE transactionstatus ADD VALUE IF NOT EXISTS 'PARTIALLY_REFUNDED'")
        for name, values in ENUMS.items():
            postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.create_table(
        'merchant_plan_contracts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('plan_type', _enum('merchantplantype'), nullable=False),
        sa.Column('contract_version', sa.String(length=64), nullable=False),
        sa.Column('commission_rate', sa.String(length=16), nullable=False),
        sa.Column('annual_fee_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('effective_from', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('restaurant_id', 'contract_version', name='uq_merchant_plan_contract_version'),
    )
    op.create_index(op.f('ix_merchant_plan_contracts_restaurant_id'), 'merchant_plan_contracts', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_merchant_plan_contracts_is_active'), 'merchant_plan_contracts', ['is_active'], unique=False)

    op.create_table(
        'payment_intents',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('claim_id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('plan_contract_id', sa.String(length=36), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('provider_intent_ref', sa.String(length=120), nullable=False),
        sa.Column('merchant_idempotency_key', sa.String(length=160), nullable=False),
        sa.Column('amount_original_cents', sa.Integer(), nullable=False),
        sa.Column('discount_percent', sa.Integer(), nullable=False),
        sa.Column('discount_amount_cents', sa.Integer(), nullable=False),
        sa.Column('collected_amount_cents', sa.Integer(), nullable=False),
        sa.Column('platform_commission_cents', sa.Integer(), nullable=False),
        sa.Column('merchant_payable_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('plan_type', sa.String(length=32), nullable=False),
        sa.Column('plan_contract_version', sa.String(length=64), nullable=False),
        sa.Column('status', _enum('paymentintentstatus'), nullable=False),
        sa.Column('refunded_amount_cents', sa.Integer(), nullable=False),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('settled_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['claim_id'], ['offer_claims.id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['plan_contract_id'], ['merchant_plan_contracts.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'merchant_idempotency_key', name='uq_payment_intent_provider_key'),
    )
    for col in ('claim_id', 'offer_id', 'diner_id', 'restaurant_id', 'plan_contract_id', 'status'):
        op.create_index(op.f(f'ix_payment_intents_{col}'), 'payment_intents', [col], unique=False)
    op.create_index(op.f('ix_payment_intents_provider_intent_ref'), 'payment_intents', ['provider_intent_ref'], unique=True)

    op.create_table(
        'provider_events_raw',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('provider_event_id', sa.String(length=160), nullable=False),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column('provider_intent_ref', sa.String(length=120), nullable=False),
        sa.Column('payload', sa.Text(), nullable=False),
        sa.Column('signature_verified', sa.Boolean(), nullable=False),
        sa.Column('processing_result', sa.String(length=64), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'provider_event_id', name='uq_provider_event_dedup'),
    )
    op.create_index(op.f('ix_provider_events_raw_provider_intent_ref'), 'provider_events_raw', ['provider_intent_ref'], unique=False)

    op.create_table(
        'verified_payments',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('payment_intent_id', sa.String(length=36), nullable=False),
        sa.Column('claim_id', sa.String(length=36), nullable=False),
        sa.Column('offer_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('provider', sa.String(length=32), nullable=False),
        sa.Column('provider_transaction_ref', sa.String(length=120), nullable=False),
        sa.Column('amount_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('plan_type', sa.String(length=32), nullable=False),
        sa.Column('plan_contract_version', sa.String(length=64), nullable=False),
        sa.Column('commission_cents', sa.Integer(), nullable=False),
        sa.Column('payable_cents', sa.Integer(), nullable=False),
        sa.Column('refunded_amount_cents', sa.Integer(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('verified_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['payment_intent_id'], ['payment_intents.id']),
        sa.ForeignKeyConstraint(['claim_id'], ['offer_claims.id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('claim_id', name='uq_verified_payment_claim'),
        sa.UniqueConstraint('payment_intent_id', name='uq_verified_payment_intent'),
    )
    for col in ('payment_intent_id', 'claim_id', 'offer_id', 'diner_id', 'restaurant_id'):
        op.create_index(op.f(f'ix_verified_payments_{col}'), 'verified_payments', [col], unique=False)
    op.create_index(op.f('ix_verified_payments_provider_transaction_ref'), 'verified_payments', ['provider_transaction_ref'], unique=True)

    op.create_table(
        'ledger_accounts',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('code', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('account_type', _enum('ledgeraccounttype'), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_ledger_accounts_code'), 'ledger_accounts', ['code'], unique=True)

    op.create_table(
        'ledger_journals',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('journal_key', sa.String(length=160), nullable=False),
        sa.Column('source_type', sa.String(length=64), nullable=False),
        sa.Column('source_id', sa.String(length=36), nullable=False),
        sa.Column('description', sa.String(length=500), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_ledger_journals_journal_key'), 'ledger_journals', ['journal_key'], unique=True)
    op.create_index(op.f('ix_ledger_journals_source_type'), 'ledger_journals', ['source_type'], unique=False)
    op.create_index(op.f('ix_ledger_journals_source_id'), 'ledger_journals', ['source_id'], unique=False)

    op.create_table(
        'ledger_postings',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('journal_id', sa.String(length=36), nullable=False),
        sa.Column('account_id', sa.String(length=36), nullable=False),
        sa.Column('direction', _enum('ledgerdirection'), nullable=False),
        sa.Column('amount_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('amount_cents > 0', name='ck_ledger_posting_positive_amount'),
        sa.ForeignKeyConstraint(['journal_id'], ['ledger_journals.id']),
        sa.ForeignKeyConstraint(['account_id'], ['ledger_accounts.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_ledger_postings_journal_id'), 'ledger_postings', ['journal_id'], unique=False)
    op.create_index(op.f('ix_ledger_postings_account_id'), 'ledger_postings', ['account_id'], unique=False)

    op.create_table(
        'refunds',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('payment_intent_id', sa.String(length=36), nullable=False),
        sa.Column('verified_payment_id', sa.String(length=36), nullable=False),
        sa.Column('amount_cents', sa.Integer(), nullable=False),
        sa.Column('refunded_commission_cents', sa.Integer(), nullable=False),
        sa.Column('reversed_payable_cents', sa.Integer(), nullable=False),
        sa.Column('reason', sa.String(length=255), nullable=True),
        sa.Column('status', _enum('refundstatus'), nullable=False),
        sa.Column('idempotency_key', sa.String(length=160), nullable=False),
        sa.Column('ledger_journal_id', sa.String(length=36), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['payment_intent_id'], ['payment_intents.id']),
        sa.ForeignKeyConstraint(['verified_payment_id'], ['verified_payments.id']),
        sa.ForeignKeyConstraint(['ledger_journal_id'], ['ledger_journals.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('idempotency_key', name='uq_refund_idempotency_key'),
    )
    op.create_index(op.f('ix_refunds_payment_intent_id'), 'refunds', ['payment_intent_id'], unique=False)
    op.create_index(op.f('ix_refunds_verified_payment_id'), 'refunds', ['verified_payment_id'], unique=False)

    op.create_table(
        'loyalty_policy_versions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('version', sa.String(length=64), nullable=False),
        sa.Column('rules_json', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('effective_from', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('restaurant_id', 'version', name='uq_loyalty_policy_restaurant_version'),
    )
    op.create_index(op.f('ix_loyalty_policy_versions_restaurant_id'), 'loyalty_policy_versions', ['restaurant_id'], unique=False)

    op.create_table(
        'reward_budgets',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('approved_budget_cents', sa.Integer(), nullable=False),
        sa.Column('reserved_cents', sa.Integer(), nullable=False),
        sa.Column('consumed_cents', sa.Integer(), nullable=False),
        sa.Column('currency', sa.String(length=3), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('approved_budget_cents >= 0', name='ck_reward_budget_approved_nonneg'),
        sa.CheckConstraint('reserved_cents >= 0', name='ck_reward_budget_reserved_nonneg'),
        sa.CheckConstraint('consumed_cents >= 0', name='ck_reward_budget_consumed_nonneg'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_reward_budgets_restaurant_id'), 'reward_budgets', ['restaurant_id'], unique=True)

    op.create_table(
        'reward_catalog_items',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('tier', _enum('loyaltytier'), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('cost_cents', sa.Integer(), nullable=False),
        sa.Column('stock_total', sa.Integer(), nullable=False),
        sa.Column('stock_remaining', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_reward_catalog_items_restaurant_id'), 'reward_catalog_items', ['restaurant_id'], unique=False)
    op.create_index(op.f('ix_reward_catalog_items_tier'), 'reward_catalog_items', ['tier'], unique=False)

    op.create_table(
        'reward_budget_reservations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('budget_id', sa.String(length=36), nullable=False),
        sa.Column('amount_cents', sa.Integer(), nullable=False),
        sa.Column('status', _enum('rewardreservationstatus'), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['budget_id'], ['reward_budgets.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_reward_budget_reservations_budget_id'), 'reward_budget_reservations', ['budget_id'], unique=False)
    op.create_index(op.f('ix_reward_budget_reservations_status'), 'reward_budget_reservations', ['status'], unique=False)

    op.create_table(
        'reward_entitlements',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('policy_version_id', sa.String(length=36), nullable=False),
        sa.Column('catalog_item_id', sa.String(length=36), nullable=False),
        sa.Column('budget_reservation_id', sa.String(length=36), nullable=False),
        sa.Column('tier', _enum('loyaltytier'), nullable=False),
        sa.Column('benefit_key', sa.String(length=64), nullable=False),
        sa.Column('period', sa.String(length=7), nullable=False),
        sa.Column('cost_cents', sa.Integer(), nullable=False),
        sa.Column('status', _enum('rewardentitlementstatus'), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('redeemed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('redemption_code', sa.String(length=32), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['policy_version_id'], ['loyalty_policy_versions.id']),
        sa.ForeignKeyConstraint(['catalog_item_id'], ['reward_catalog_items.id']),
        sa.ForeignKeyConstraint(['budget_reservation_id'], ['reward_budget_reservations.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('budget_reservation_id'),
        sa.UniqueConstraint(
            'restaurant_id', 'diner_id', 'policy_version_id', 'period', 'benefit_key',
            name='uq_reward_entitlement_period_benefit',
        ),
    )
    for col in ('restaurant_id', 'diner_id', 'period', 'status'):
        op.create_index(op.f(f'ix_reward_entitlements_{col}'), 'reward_entitlements', [col], unique=False)
    op.create_index(op.f('ix_reward_entitlements_redemption_code'), 'reward_entitlements', ['redemption_code'], unique=True)

    op.create_table(
        'reward_redemptions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('entitlement_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('catalog_item_id', sa.String(length=36), nullable=False),
        sa.Column('cost_cents', sa.Integer(), nullable=False),
        sa.Column('redemption_code', sa.String(length=32), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('simulation_label', sa.String(length=160), nullable=False),
        sa.Column('redeemed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['entitlement_id'], ['reward_entitlements.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['catalog_item_id'], ['reward_catalog_items.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('entitlement_id', name='uq_reward_redemption_entitlement'),
    )
    for col in ('entitlement_id', 'restaurant_id', 'diner_id'):
        op.create_index(op.f(f'ix_reward_redemptions_{col}'), 'reward_redemptions', [col], unique=False)

    op.create_table(
        'loyalty_qualification_events',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('diner_id', sa.String(length=36), nullable=False),
        sa.Column('verified_payment_id', sa.String(length=36), nullable=False),
        sa.Column('claim_id', sa.String(length=36), nullable=False),
        sa.Column('policy_version_id', sa.String(length=36), nullable=False),
        sa.Column('qualifying_date', sa.Date(), nullable=False),
        sa.Column('reversed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('reversal_reason', sa.String(length=255), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['verified_payment_id'], ['verified_payments.id']),
        sa.ForeignKeyConstraint(['claim_id'], ['offer_claims.id']),
        sa.ForeignKeyConstraint(['policy_version_id'], ['loyalty_policy_versions.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('verified_payment_id', name='uq_qualification_verified_payment'),
        sa.UniqueConstraint('restaurant_id', 'diner_id', 'qualifying_date', name='uq_qualification_one_per_day'),
    )
    for col in ('restaurant_id', 'diner_id', 'verified_payment_id', 'qualifying_date'):
        op.create_index(op.f(f'ix_loyalty_qualification_events_{col}'), 'loyalty_qualification_events', [col], unique=False)

    op.add_column('transactions', sa.Column('payment_intent_id', sa.String(length=36), nullable=True))
    op.add_column('transactions', sa.Column('verified_payment_id', sa.String(length=36), nullable=True))
    op.add_column('transactions', sa.Column('plan_type', sa.String(length=32), nullable=True))
    op.add_column('transactions', sa.Column('plan_contract_version', sa.String(length=64), nullable=True))
    op.add_column('transactions', sa.Column('is_simulated', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column('transactions', sa.Column('simulation_label', sa.String(length=160), server_default=SIM_LABEL, nullable=False))
    op.alter_column('transactions', 'currency', existing_type=sa.String(length=3), server_default=None)
    op.create_foreign_key('fk_transactions_payment_intent', 'transactions', 'payment_intents', ['payment_intent_id'], ['id'])
    op.create_foreign_key('fk_transactions_verified_payment', 'transactions', 'verified_payments', ['verified_payment_id'], ['id'])
    op.create_index(op.f('ix_transactions_payment_intent_id'), 'transactions', ['payment_intent_id'], unique=False)
    op.create_index(op.f('ix_transactions_verified_payment_id'), 'transactions', ['verified_payment_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_transactions_verified_payment_id'), table_name='transactions')
    op.drop_index(op.f('ix_transactions_payment_intent_id'), table_name='transactions')
    op.drop_constraint('fk_transactions_verified_payment', 'transactions', type_='foreignkey')
    op.drop_constraint('fk_transactions_payment_intent', 'transactions', type_='foreignkey')
    op.drop_column('transactions', 'simulation_label')
    op.drop_column('transactions', 'is_simulated')
    op.drop_column('transactions', 'plan_contract_version')
    op.drop_column('transactions', 'plan_type')
    op.drop_column('transactions', 'verified_payment_id')
    op.drop_column('transactions', 'payment_intent_id')

    op.drop_table('loyalty_qualification_events')
    op.drop_table('reward_redemptions')
    op.drop_table('reward_entitlements')
    op.drop_table('reward_budget_reservations')
    op.drop_table('reward_catalog_items')
    op.drop_table('reward_budgets')
    op.drop_table('loyalty_policy_versions')
    op.drop_table('refunds')
    op.drop_table('ledger_postings')
    op.drop_table('ledger_journals')
    op.drop_table('ledger_accounts')
    op.drop_table('verified_payments')
    op.drop_table('provider_events_raw')
    op.drop_table('payment_intents')
    op.drop_table('merchant_plan_contracts')

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for enum_name in (
            'rewardentitlementstatus', 'rewardreservationstatus', 'loyaltytier',
            'refundstatus', 'ledgerdirection', 'ledgeraccounttype',
            'paymentintentstatus', 'merchantplantype',
        ):
            postgresql.ENUM(name=enum_name).drop(bind, checkfirst=True)
