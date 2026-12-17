"""phase 2: trust, fraud risk signals/rules/holds and complaint case workflow (F01-F03)

Revision ID: a2e7c9d41b60
Revises: 7b9c1d2e3f40
Create Date: 2026-12-17 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'a2e7c9d41b60'
down_revision: Union[str, Sequence[str], None] = '7b9c1d2e3f40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_ENUMS = {
    'riskseverity': ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'),
    'risksignalstatus': ('OPEN', 'REVIEWED', 'DISMISSED', 'ESCALATED', 'CASE_LINKED'),
    'riskcasestatus': (
        'OPEN', 'TRIAGE', 'EVIDENCE_COLLECTION', 'MERCHANT_RESPONSE', 'DECISION',
        'ACTION', 'NO_ACTION', 'APPEAL', 'FINAL_REVIEW', 'CLOSED',
    ),
    'riskcasetype': ('COMPLAINT', 'FRAUD_INVESTIGATION'),
    'complaintcategory': ('BYPASS', 'UNHONOURED_OFFER', 'PAYMENT', 'REWARD', 'BOOKING', 'OTHER'),
    'riskevidencekind': (
        'NOTE', 'RECEIPT', 'SCREENSHOT', 'LINK', 'SYSTEM_RECORD',
        'MERCHANT_STATEMENT', 'CUSTOMER_STATEMENT', 'ADMIN_NOTE',
    ),
    'appealstatus': ('PENDING', 'UNDER_REVIEW', 'ACCEPTED', 'REJECTED'),
    'riskholdstatus': ('ACTIVE', 'RELEASED'),
    'riskholdscope': ('REWARD_EARNING', 'REWARD_REDEMPTION', 'PAYMENT_SETTLEMENT', 'OFFER_PUBLISHING'),
}

TS = sa.text('CURRENT_TIMESTAMP')


def _enum(name: str):
    values = NEW_ENUMS[name]
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        return postgresql.ENUM(*values, name=name, create_type=False)
    return sa.Enum(*values, name=name)


def _idx(table: str, columns: list[str], *, unique: bool = False) -> None:
    for col in columns:
        op.create_index(op.f(f'ix_{table}_{col}'), table, [col], unique=unique)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for name, values in NEW_ENUMS.items():
            postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.create_table(
        'risk_rule_versions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('rule_code', sa.String(length=100), nullable=False),
        sa.Column('version', sa.String(length=32), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('threat_type', sa.String(length=64), nullable=False),
        sa.Column('deterministic_guard', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('default_severity', _enum('riskseverity'), nullable=False),
        sa.Column('score', sa.Integer(), server_default='10', nullable=False),
        sa.Column('config_json', sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('effective_from', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('rule_code', 'version', name='uq_risk_rule_code_version'),
    )
    _idx('risk_rule_versions', ['rule_code', 'threat_type', 'is_active'])

    op.create_table(
        'fraud_signals',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('signal_ref', sa.String(length=64), nullable=False),
        sa.Column('rule_code', sa.String(length=100), nullable=False),
        sa.Column('rule_version', sa.String(length=32), nullable=False),
        sa.Column('rule_version_id', sa.String(length=36), nullable=True),
        sa.Column('threat_type', sa.String(length=64), nullable=False),
        sa.Column('severity', _enum('riskseverity'), nullable=False),
        sa.Column('score', sa.Integer(), server_default='0', nullable=False),
        sa.Column('status', _enum('risksignalstatus'), nullable=False),
        sa.Column('deterministic_guard', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=True),
        sa.Column('diner_id', sa.String(length=36), nullable=True),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('source_type', sa.String(length=64), nullable=False),
        sa.Column('source_id', sa.String(length=120), nullable=False),
        sa.Column('evidence_json', sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column('provenance_json', sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column('detected_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('reviewed_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('review_notes', sa.Text(), nullable=True),
        sa.CheckConstraint('score >= 0 AND score <= 100', name='ck_fraud_signal_score_range'),
        sa.ForeignKeyConstraint(['rule_version_id'], ['risk_rule_versions.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['reviewed_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_fraud_signals_signal_ref'), 'fraud_signals', ['signal_ref'], unique=True)
    _idx('fraud_signals', [
        'rule_code', 'rule_version_id', 'threat_type', 'severity', 'status',
        'restaurant_id', 'diner_id', 'actor_user_id', 'source_type', 'source_id',
    ])

    op.create_table(
        'risk_decisions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('decision_ref', sa.String(length=64), nullable=False),
        sa.Column('subject_type', sa.String(length=32), nullable=False),
        sa.Column('subject_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=True),
        sa.Column('diner_id', sa.String(length=36), nullable=True),
        sa.Column('risk_score', sa.Integer(), server_default='0', nullable=False),
        sa.Column('signal_ids_json', sa.Text(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column('rule_versions_json', sa.Text(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column('recommendation', sa.String(length=64), server_default='MANUAL_REVIEW', nullable=False),
        sa.Column('applied_action', sa.String(length=64), server_default='NONE', nullable=False),
        sa.Column('rationale', sa.Text(), nullable=False),
        sa.Column('is_advisory', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('requires_human_review', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('decided_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.CheckConstraint('risk_score >= 0 AND risk_score <= 100', name='ck_risk_decision_score_range'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_risk_decisions_decision_ref'), 'risk_decisions', ['decision_ref'], unique=True)
    _idx('risk_decisions', ['subject_type', 'subject_id', 'restaurant_id', 'diner_id'])

    op.create_table(
        'risk_cases',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_ref', sa.String(length=64), nullable=False),
        sa.Column('case_type', _enum('riskcasetype'), nullable=False),
        sa.Column('status', _enum('riskcasestatus'), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=True),
        sa.Column('complainant_user_id', sa.String(length=36), nullable=True),
        sa.Column('subject_diner_id', sa.String(length=36), nullable=True),
        sa.Column('summary', sa.Text(), nullable=False),
        sa.Column('priority', sa.String(length=16), server_default='NORMAL', nullable=False),
        sa.Column('assigned_admin_id', sa.String(length=36), nullable=True),
        sa.Column('related_type', sa.String(length=64), nullable=True),
        sa.Column('related_id', sa.String(length=64), nullable=True),
        sa.Column('resolution_outcome', sa.String(length=64), nullable=True),
        sa.Column('resolution_notes', sa.Text(), nullable=True),
        sa.Column('decided_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.CheckConstraint('version >= 1', name='ck_risk_case_version_positive'),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['complainant_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['subject_diner_id'], ['users.id']),
        sa.ForeignKeyConstraint(['assigned_admin_id'], ['users.id']),
        sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_risk_cases_case_ref'), 'risk_cases', ['case_ref'], unique=True)
    _idx('risk_cases', [
        'case_type', 'status', 'restaurant_id', 'complainant_user_id', 'subject_diner_id',
    ])

    op.create_table(
        'customer_complaints',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('complainant_user_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=False),
        sa.Column('category', _enum('complaintcategory'), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('booking_id', sa.String(length=36), nullable=True),
        sa.Column('claim_id', sa.String(length=36), nullable=True),
        sa.Column('transaction_id', sa.String(length=36), nullable=True),
        sa.Column('offer_id', sa.String(length=36), nullable=True),
        sa.Column('reward_entitlement_id', sa.String(length=36), nullable=True),
        sa.Column('status', sa.String(length=32), server_default='OPEN', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['complainant_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['booking_id'], ['offer_bookings.id']),
        sa.ForeignKeyConstraint(['claim_id'], ['offer_claims.id']),
        sa.ForeignKeyConstraint(['transaction_id'], ['transactions.id']),
        sa.ForeignKeyConstraint(['offer_id'], ['offers.id']),
        sa.ForeignKeyConstraint(['reward_entitlement_id'], ['reward_entitlements.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_customer_complaints_case_id'), 'customer_complaints', ['case_id'], unique=True)
    _idx('customer_complaints', ['complainant_user_id', 'restaurant_id', 'category'])

    op.create_table(
        'risk_evidence',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('submitted_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('submitted_role', sa.String(length=32), nullable=False),
        sa.Column('evidence_type', _enum('riskevidencekind'), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=True),
        sa.Column('content_text', sa.Text(), nullable=False),
        sa.Column('reference_ref', sa.String(length=255), nullable=True),
        sa.Column('content_hash', sa.String(length=128), nullable=False),
        sa.Column('previous_hash', sa.String(length=128), nullable=True),
        sa.Column('chain_hash', sa.String(length=128), nullable=False),
        sa.Column('visibility', sa.String(length=32), server_default='ALL_PARTIES', nullable=False),
        sa.Column('metadata_json', sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['submitted_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    _idx('risk_evidence', ['case_id', 'visibility'])

    op.create_table(
        'case_actions',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('actor_user_id', sa.String(length=36), nullable=True),
        sa.Column('actor_role', sa.String(length=32), nullable=False),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('from_status', sa.String(length=32), nullable=True),
        sa.Column('to_status', sa.String(length=32), nullable=True),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('metadata_json', sa.Text(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    _idx('case_actions', ['case_id', 'action'])

    op.create_table(
        'merchant_appeals',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('appellant_user_id', sa.String(length=36), nullable=False),
        sa.Column('appellant_party', sa.String(length=16), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', _enum('appealstatus'), nullable=False),
        sa.Column('decision_notes', sa.Text(), nullable=True),
        sa.Column('decided_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['appellant_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['decided_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    _idx('merchant_appeals', ['case_id', 'appellant_user_id', 'status'])

    op.create_table(
        'risk_holds',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('hold_ref', sa.String(length=64), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=True),
        sa.Column('signal_id', sa.String(length=36), nullable=True),
        sa.Column('scope', _enum('riskholdscope'), nullable=False),
        sa.Column('target_type', sa.String(length=32), nullable=False),
        sa.Column('target_id', sa.String(length=36), nullable=False),
        sa.Column('restaurant_id', sa.String(length=36), nullable=True),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', _enum('riskholdstatus'), nullable=False),
        sa.Column('is_reversible', sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('released_by_user_id', sa.String(length=36), nullable=True),
        sa.Column('released_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('release_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['signal_id'], ['fraud_signals.id']),
        sa.ForeignKeyConstraint(['restaurant_id'], ['restaurants.id']),
        sa.ForeignKeyConstraint(['created_by_user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['released_by_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_risk_holds_hold_ref'), 'risk_holds', ['hold_ref'], unique=True)
    _idx('risk_holds', ['case_id', 'signal_id', 'scope', 'target_type', 'target_id', 'restaurant_id', 'status'])

    op.create_table(
        'case_notifications',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('case_id', sa.String(length=36), nullable=False),
        sa.Column('recipient_user_id', sa.String(length=36), nullable=False),
        sa.Column('recipient_role', sa.String(length=32), nullable=False),
        sa.Column('channel', sa.String(length=32), server_default='IN_APP', nullable=False),
        sa.Column('event_type', sa.String(length=64), nullable=False),
        sa.Column('title', sa.String(length=255), nullable=False),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('delivery_status', sa.String(length=32), server_default='AVAILABLE_IN_APP', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=TS, nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['case_id'], ['risk_cases.id']),
        sa.ForeignKeyConstraint(['recipient_user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    _idx('case_notifications', ['case_id', 'recipient_user_id', 'event_type'])


def downgrade() -> None:
    op.drop_table('case_notifications')
    op.drop_table('risk_holds')
    op.drop_table('merchant_appeals')
    op.drop_table('case_actions')
    op.drop_table('risk_evidence')
    op.drop_table('customer_complaints')
    op.drop_table('risk_cases')
    op.drop_table('risk_decisions')
    op.drop_table('fraud_signals')
    op.drop_table('risk_rule_versions')

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for name in NEW_ENUMS:
            postgresql.ENUM(name=name).drop(bind, checkfirst=True)
