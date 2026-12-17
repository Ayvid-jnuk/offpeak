from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.admin_action import AdminAction
from app.models.foundation import (
    MerchantVerification, VerificationKind, VerificationStatus,
)
from app.models.restaurant import Restaurant, RestaurantApplication, ApplicationStatus
from app.models.user import User, UserRole
from app.core.security import hash_password
from app.services import authz_service


VERIFICATION_KINDS = (
    VerificationKind.IDENTITY,
    VerificationKind.BRANCH,
    VerificationKind.SETTLEMENT,
)


def ensure_verification_gates(db: Session, application: RestaurantApplication) -> list[MerchantVerification]:
    """Create the three mandatory onboarding verification gates if missing."""
    existing = {
        v.kind: v
        for v in db.query(MerchantVerification)
        .filter(MerchantVerification.application_id == application.id)
        .all()
    }
    gates = []
    for kind in VERIFICATION_KINDS:
        gate = existing.get(kind)
        if gate is None:
            gate = MerchantVerification(
                application_id=application.id,
                kind=kind,
                status=VerificationStatus.PENDING,
            )
            db.add(gate)
            db.flush()
        gates.append(gate)
    return gates


def submit_application(db: Session, data: dict) -> RestaurantApplication:
    # Create (or reuse) the restaurant-role account tied to this application.
    user = db.query(User).filter(User.email == data["account_email"]).first()
    if user is None:
        user = User(
            email=data["account_email"],
            hashed_password=hash_password(data["account_password"]),
            full_name=data["name"],
            role=UserRole.RESTAURANT,
        )
        db.add(user)
        db.flush()

    application = RestaurantApplication(
        applicant_user_id=user.id,
        name=data["name"],
        cuisine=data["cuisine"],
        address=data["address"],
        description=data["description"],
        phone=data["phone"],
        email=data["email"],
        opening_hours=data["opening_hours"],
        seating_capacity=data["seating_capacity"],
        image_url=data.get("image_url"),
        legal_owner_name=data.get("legal_owner_name"),
        registration_ref=data.get("registration_ref"),
        branch_name=data.get("branch_name"),
        settlement_beneficiary=data.get("settlement_beneficiary"),
        settlement_account_ref=data.get("settlement_account_ref"),
        timezone=data.get("timezone") or "Asia/Kathmandu",
        status=ApplicationStatus.PENDING,
    )
    db.add(application)
    db.flush()
    ensure_verification_gates(db, application)
    authz_service.record_audit(
        db,
        actor=user,
        action="APPLICATION_SUBMITTED",
        target_type="restaurant_application",
        target_id=application.id,
        metadata={"name": application.name, "branch_name": application.branch_name},
        actor_role=authz_service.MERCHANT_OWNER,
    )
    db.commit()
    db.refresh(application)
    return application


def list_application_verifications(db: Session, application_id: str) -> list[MerchantVerification]:
    application = db.get(RestaurantApplication, application_id)
    if application is None:
        raise ValueError("Application not found")
    ensure_verification_gates(db, application)
    gates = (
        db.query(MerchantVerification)
        .filter(MerchantVerification.application_id == application_id)
        .all()
    )
    order = {kind: idx for idx, kind in enumerate(VERIFICATION_KINDS)}
    return sorted(gates, key=lambda g: order.get(g.kind, 99))


def review_verification(
    db: Session,
    application_id: str,
    kind: VerificationKind | str,
    admin: User,
    status: VerificationStatus | str,
    notes: str | None = None,
    evidence_ref: str | None = None,
) -> MerchantVerification:
    application = db.get(RestaurantApplication, application_id)
    if application is None:
        raise ValueError("Application not found")
    if application.status != ApplicationStatus.PENDING:
        raise ValueError("Application already reviewed")
    if not isinstance(kind, VerificationKind):
        kind = VerificationKind(kind)
    if not isinstance(status, VerificationStatus):
        status = VerificationStatus(status)
    if status == VerificationStatus.PENDING:
        raise ValueError("Verification review status must be VERIFIED or REJECTED")

    gates = ensure_verification_gates(db, application)
    gate = next(g for g in gates if g.kind == kind)
    before = gate.status.value
    gate.status = status
    gate.reviewed_by_admin_id = admin.id
    gate.reviewed_at = datetime.now(timezone.utc)
    gate.notes = notes
    if evidence_ref is not None:
        gate.evidence_ref = evidence_ref
    authz_service.record_audit(
        db,
        actor=admin,
        action="VERIFICATION_REVIEWED",
        target_type="merchant_verification",
        target_id=gate.id,
        metadata={
            "application_id": application.id,
            "kind": kind.value,
            "before": before,
            "after": status.value,
            "notes": notes,
        },
    )
    db.commit()
    db.refresh(gate)
    return gate


def approve_application(db: Session, application_id: str, admin_id: str, notes: str | None) -> Restaurant:
    application = db.get(RestaurantApplication, application_id)
    if application is None:
        raise ValueError("Application not found")
    if application.status != ApplicationStatus.PENDING:
        raise ValueError("Application already reviewed")

    gates = ensure_verification_gates(db, application)
    by_kind = {g.kind: g for g in gates}
    missing = [
        kind.value for kind in VERIFICATION_KINDS
        if by_kind.get(kind) is None or by_kind[kind].status != VerificationStatus.VERIFIED
    ]
    if missing:
        raise ValueError(
            "Cannot approve: verification gates not verified: " + ", ".join(missing)
        )

    application.status = ApplicationStatus.APPROVED
    application.reviewed_by_admin_id = admin_id
    application.review_notes = notes
    application.reviewed_at = datetime.now(timezone.utc)

    restaurant = Restaurant(
        application_id=application.id,
        owner_user_id=application.applicant_user_id,
        name=application.name,
        cuisine=application.cuisine,
        address=application.address,
        description=application.description,
        phone=application.phone,
        email=application.email,
        opening_hours=application.opening_hours,
        seating_capacity=application.seating_capacity,
        image_url=application.image_url,
        timezone=application.timezone or "Asia/Kathmandu",
    )
    db.add(restaurant)
    db.flush()

    db.add(AdminAction(
        admin_id=admin_id, action="APPROVE_APPLICATION",
        target_type="restaurant_application", target_id=application.id, notes=notes,
    ))
    admin = db.get(User, admin_id)
    authz_service.record_audit(
        db,
        actor=admin,
        action="APPLICATION_APPROVED",
        target_type="restaurant_application",
        target_id=application.id,
        restaurant_id=restaurant.id,
        metadata={"name": application.name, "notes": notes, "verification_gates": ["IDENTITY", "BRANCH", "SETTLEMENT"]},
        actor_role=authz_service.ADMIN if admin is None else None,
    )
    db.commit()
    db.refresh(restaurant)
    return restaurant


def reject_application(db: Session, application_id: str, admin_id: str, notes: str | None) -> RestaurantApplication:
    application = db.get(RestaurantApplication, application_id)
    if application is None:
        raise ValueError("Application not found")
    if application.status != ApplicationStatus.PENDING:
        raise ValueError("Application already reviewed")

    application.status = ApplicationStatus.REJECTED
    application.reviewed_by_admin_id = admin_id
    application.review_notes = notes
    application.reviewed_at = datetime.now(timezone.utc)

    db.add(AdminAction(
        admin_id=admin_id, action="REJECT_APPLICATION",
        target_type="restaurant_application", target_id=application.id, notes=notes,
    ))
    admin = db.get(User, admin_id)
    authz_service.record_audit(
        db,
        actor=admin,
        action="APPLICATION_REJECTED",
        target_type="restaurant_application",
        target_id=application.id,
        metadata={"name": application.name, "notes": notes},
        actor_role=authz_service.ADMIN if admin is None else None,
    )
    db.commit()
    db.refresh(application)
    return application


def get_restaurant_for_owner(db: Session, owner_user_id: str) -> Restaurant | None:
    return db.query(Restaurant).filter(Restaurant.owner_user_id == owner_user_id).first()
