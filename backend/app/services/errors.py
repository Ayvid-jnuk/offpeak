class DomainError(ValueError):
    """Expected business-rule violation."""


class PaymentSimulationDisabledError(DomainError):
    """Fail-closed guard: simulated money movement is not allowed in this environment."""


class PaymentConflictError(DomainError):
    """Idempotency conflict, duplicate payment, or mismatched provider data."""


class PaymentStateError(DomainError):
    """Invalid payment-intent state transition."""


class ProviderSignatureError(DomainError):
    """Simulated provider callback failed signature verification."""


class RewardStateError(DomainError):
    """Invalid reward entitlement transition or ownership violation."""
