from app.core.config import settings
from app.services.errors import PaymentSimulationDisabledError


def simulation_enabled() -> bool:
    """Return True only when the staging-only simulation guard permits movement.

    Production is always fail-closed: there is no real PSP adapter here, so a
    production environment must never create simulated financial success.
    """
    env = (settings.ENV or "").strip().lower()
    return (
        bool(settings.PAYMENT_SIMULATION_ENABLED)
        and env in [e.strip().lower() for e in settings.PAYMENT_SIMULATION_ALLOWED_ENVS]
        and env != "production"
    )


def assert_simulation_allowed() -> None:
    if not simulation_enabled():
        raise PaymentSimulationDisabledError(
            "Simulated payment/reward loop is disabled in this environment. "
            "No real payment provider is configured; failing closed. Phase 0 remains BLOCKED."
        )


def simulation_status() -> dict:
    enabled = simulation_enabled()
    return {
        "simulation_enabled": enabled,
        "environment": settings.ENV,
        "payment_provider": "SIMULATED",
        "is_simulated": True,
        "simulation_label": settings.SIMULATION_LABEL,
        "real_money_movement": False,
        "phase_0_status": "BLOCKED",
        "notice": (
            "STAGING SIMULATION ONLY — no real payment processing, settlement, payouts, "
            "or rewards. A01–A04 Phase 0 remains BLOCKED with zero verified external evidence."
        ),
    }
