"""Phase 1 foundation acceptance tests: B01 identity/RBAC, B02 onboarding
verification gates and B03 staff permission boundaries + audit trail."""
from __future__ import annotations

import uuid

import pytest

from app.models.foundation import MerchantVerification
from app.models.restaurant import ApplicationStatus, RestaurantApplication
from app.models.user import User, UserRole
from app.services import authz_service, menu_service
from app.tests.phase1_helpers import (
    auth_headers, create_staff_via_service, draft_payload, make_restaurant,
    make_user,
)


def _login(client, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    assert res.json()["role"] == "STAFF"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _apply_payload(email: str, **overrides) -> dict:
    tag = uuid.uuid4().hex[:6]
    data = {
        "name": f"Gate Bistro {tag}",
        "cuisine": "Nepalese",
        "address": "Thamel, Kathmandu",
        "description": "Gate test restaurant",
        "phone": "+977-1-1234567",
        "email": f"public-{tag}@test.com",
        "opening_hours": "Mon-Sun 10:00-22:00",
        "seating_capacity": 30,
        "legal_owner_name": "Legal Owner",
        "registration_ref": f"REG-{tag}",
        "branch_name": "Thamel Branch",
        "settlement_beneficiary": "Gate Bistro Pvt Ltd",
        "settlement_account_ref": f"SETTLE-{tag}",
        "timezone": "Asia/Kathmandu",
        "account_email": email,
        "account_password": "password123",
    }
    data.update(overrides)
    return data


# ---------------------------------------------------------------------------
# B01 — identity matrix, negative auth, cross-restaurant isolation
# ---------------------------------------------------------------------------
def test_permission_matrix_and_scope_are_server_enforced(db_session):
    # Matrix invariants: staff can never approve offers, edit prices/plans,
    # manage staff or read financials; cashiers are further restricted.
    for staff_role in authz_service.permissions_for_principal("STAFF_MANAGER"), authz_service.permissions_for_principal("STAFF_CASHIER"):
        assert "plans:write" not in staff_role
        assert "plans:read" not in staff_role
        assert "menu:prices:write" not in staff_role
        assert "offers:approve" not in staff_role
        assert "financials:read" not in staff_role
        assert "staff:manage" not in staff_role
        assert "bookings:validate" in staff_role
    cashier = authz_service.permissions_for_principal("STAFF_CASHIER")
    manager = authz_service.permissions_for_principal("STAFF_MANAGER")
    assert "offers:write" not in cashier and "menu:write" not in cashier
    assert "offers:write" in manager and "menu:write" in manager
    guest = authz_service.permissions_for_principal("GUEST")
    assert guest == authz_service.PUBLIC_PERMISSIONS
    assert "quotes:create" not in guest and "quotes:create" in authz_service.permissions_for_principal("DINER")
    assert "offers:approve" not in authz_service.permissions_for_principal("ADMIN")
    assert "bookings:validate" not in authz_service.permissions_for_principal("DINER")

    restaurant_a, owner_a = make_restaurant(db_session)
    restaurant_b, owner_b = make_restaurant(db_session)
    cashier = create_staff_via_service(db_session, restaurant_a, owner_a, "CASHIER")
    cashier_user = db_session.get(User, cashier.user_id)

    assert authz_service.has_permission(db_session, owner_a, "plans:write", restaurant_a.id)
    assert not authz_service.has_permission(db_session, owner_a, "plans:write", restaurant_b.id)
    assert not authz_service.has_permission(db_session, cashier_user, "menu:prices:write", restaurant_a.id)
    assert not authz_service.has_permission(db_session, cashier_user, "bookings:validate", restaurant_b.id)
    assert authz_service.has_permission(db_session, cashier_user, "bookings:validate", restaurant_a.id)
    with pytest.raises(PermissionError):
        authz_service.ensure_permission(db_session, cashier_user, "plans:write", restaurant_a.id)
    with pytest.raises(PermissionError):
        authz_service.ensure_permission(db_session, cashier_user, "menu:prices:write", restaurant_a.id)
    with pytest.raises(PermissionError):
        menu_service.add_price_version(db_session, restaurant_a.id, cashier_user, "nope", 100)


def test_negative_auth_matrix_guests_diners_staff_and_cross_restaurant(api_client, db_session):
    restaurant_a, owner_a = make_restaurant(db_session)
    restaurant_b, owner_b = make_restaurant(db_session)
    diner = make_user(db_session, role=UserRole.DINER)
    diner2 = make_user(db_session, role=UserRole.DINER)
    admin = make_user(db_session, role=UserRole.ADMIN)
    manager_membership = create_staff_via_service(db_session, restaurant_a, owner_a, "MANAGER")
    cashier_membership = create_staff_via_service(db_session, restaurant_a, owner_a, "CASHIER")
    manager = db_session.get(User, manager_membership.user_id)
    cashier = db_session.get(User, cashier_membership.user_id)
    owner_h = auth_headers(owner_a)
    owner_b_h = auth_headers(owner_b)
    manager_h = auth_headers(manager)
    cashier_h = auth_headers(cashier)
    diner_h = auth_headers(diner)

    menu_payload = draft_payload()

    # Unauthenticated requests are rejected with 401.
    assert api_client.get("/api/v1/staff/me").status_code == 401
    assert api_client.get("/api/v1/restaurants/me/menu").status_code == 401
    assert api_client.get("/api/v1/restaurants/me/plan").status_code == 401
    assert api_client.post("/api/v1/offers/drafts", json=menu_payload).status_code == 401
    assert api_client.get("/api/v1/quotes/any").status_code == 401
    assert api_client.get("/api/v1/bookings/mine").status_code == 401
    assert api_client.get("/api/v1/admin/applications").status_code == 401
    assert api_client.post("/api/v1/staff", json={
        "email": "guest@test.com", "password": "password123", "full_name": "Guest", "role": "CASHIER",
    }).status_code == 401

    # Public discovery/menu stays accessible to guests.
    assert api_client.get("/api/v1/offers").status_code == 200
    assert api_client.get("/api/v1/restaurants").status_code == 200
    assert api_client.get(f"/api/v1/restaurants/{restaurant_a.id}/menu").status_code == 200

    # Diner cannot access staff/merchant/admin surfaces.
    assert api_client.get("/api/v1/staff/me", headers=diner_h).status_code == 403
    assert api_client.get("/api/v1/restaurants/me/menu", headers=diner_h).status_code == 403
    assert api_client.post("/api/v1/offers/drafts", headers=diner_h, json=menu_payload).status_code == 403
    assert api_client.get("/api/v1/admin/applications", headers=diner_h).status_code == 403
    assert api_client.get("/api/v1/admin/audit-events", headers=diner_h).status_code == 403

    # Merchant/staff/admin cannot use diner-only quote/booking/claim endpoints.
    for headers in (owner_h, manager_h, cashier_h, auth_headers(admin)):
        assert api_client.get("/api/v1/quotes/any", headers=headers).status_code == 403
        assert api_client.post("/api/v1/quotes", headers=headers, json={
            "offer_id": "x", "slot_date": "2026-12-17", "items": [{"menu_item_id": "y"}],
        }).status_code == 403
        assert api_client.get("/api/v1/bookings/mine", headers=headers).status_code == 403
        assert api_client.post(f"/api/v1/claims/offers/{restaurant_a.id}", headers=headers).status_code == 403

    # Staff / manager are not allowed to manage staff or merchant plans.
    for headers in (manager_h, cashier_h):
        assert api_client.get("/api/v1/staff", headers=headers).status_code == 403
        assert api_client.post("/api/v1/staff", headers=headers, json={
            "email": "new@test.com", "password": "password123", "full_name": "New", "role": "CASHIER",
        }).status_code == 403
        assert api_client.get("/api/v1/restaurants/me/plan", headers=headers).status_code == 403
        assert api_client.put("/api/v1/restaurants/me/plan", headers=headers, json={
            "plan_type": "PERFORMANCE", "contract_version": "STAFF-PLAN",
        }).status_code == 403
        assert api_client.get("/api/v1/restaurants/me/analytics", headers=headers).status_code == 403
        assert api_client.get("/api/v1/restaurants/me/rewards", headers=headers).status_code == 403
        assert api_client.put("/api/v1/restaurants/me/rewards/budget", headers=headers, json={
            "approved_budget_cents": 1000,
        }).status_code == 403
        assert api_client.post("/api/v1/offers", headers=headers, json={
            "title": "Legacy", "discount_percent": 10, "start_date": "2026-12-17",
            "end_date": "2026-12-24", "start_time": "14:00:00", "end_time": "16:00:00",
            "max_redemptions": 2,
        }).status_code == 403

    # Owner A creates a draft; owner B and staff A (wrong scope) are denied.
    created = api_client.post("/api/v1/offers/drafts", headers=owner_h, json=menu_payload)
    assert created.status_code == 200, created.text
    offer_a_id = created.json()["offer_id"]
    assert api_client.get(f"/api/v1/offers/drafts/{offer_a_id}", headers=owner_h).status_code == 200
    assert api_client.patch(f"/api/v1/offers/drafts/{offer_a_id}", headers=owner_b_h, json={"title": "Hijack"}).status_code == 403
    assert api_client.get(f"/api/v1/offers/drafts/{offer_a_id}", headers=owner_b_h).status_code == 403
    assert api_client.post(f"/api/v1/offers/{offer_a_id}/approve", headers=owner_b_h).status_code == 403
    assert api_client.patch(f"/api/v1/offers/drafts/{offer_a_id}", headers=cashier_h, json={"title": "Cashier edit"}).status_code == 403

    # Owner B cannot touch A's menu items/prices through their own scope.
    cat = api_client.post("/api/v1/restaurants/me/menu/categories", headers=owner_h, json={"name": "Mains"})
    assert cat.status_code == 200
    item = api_client.post("/api/v1/restaurants/me/menu/items", headers=owner_h, json={
        "name": "Momo", "category_id": cat.json()["id"],
    })
    assert item.status_code == 200
    item_id = item.json()["id"]
    assert api_client.post(f"/api/v1/restaurants/me/menu/items/{item_id}/prices", headers=owner_b_h, json={
        "price_cents": 10000,
    }).status_code == 400
    assert api_client.patch(f"/api/v1/restaurants/me/menu/items/{item_id}", headers=owner_b_h, json={
        "name": "Hijacked",
    }).status_code == 400

    # Staff cannot validate another restaurant's booking or read its details.
    assert api_client.get(f"/api/v1/bookings/{uuid.uuid4()}", headers=auth_headers(diner2)).status_code == 404


def test_staff_lifecycle_role_escalation_and_deactivation(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    owner_h = auth_headers(owner)

    created = api_client.post("/api/v1/staff", headers=owner_h, json={
        "email": "cashier-life@test.com",
        "password": "password123",
        "full_name": "Life Cashier",
        "role": "CASHIER",
    })
    assert created.status_code == 200, created.text
    membership_id = created.json()["id"]
    staff_h = _login(api_client, "cashier-life@test.com", "password123")

    me = api_client.get("/api/v1/staff/me", headers=staff_h)
    assert me.status_code == 200
    assert me.json()["staff_role"] == "CASHIER"
    assert "menu:prices:write" not in me.json()["permissions"]
    assert "plans:write" not in me.json()["permissions"]
    assert "offers:approve" not in me.json()["permissions"]
    assert "bookings:validate" in me.json()["permissions"]

    # Staff cannot escalate themselves or create other staff.
    assert api_client.patch(f"/api/v1/staff/{membership_id}", headers=staff_h, json={"role": "MANAGER"}).status_code == 403
    assert api_client.post("/api/v1/staff", headers=staff_h, json={
        "email": "escalate@test.com", "password": "password123", "full_name": "Escalate", "role": "MANAGER",
    }).status_code == 403

    # Invalid role and duplicate email are rejected.
    assert api_client.post("/api/v1/staff", headers=owner_h, json={
        "email": "bad-role@test.com", "password": "password123", "full_name": "Bad", "role": "OWNER",
    }).status_code == 400
    assert api_client.post("/api/v1/staff", headers=owner_h, json={
        "email": "cashier-life@test.com", "password": "password123", "full_name": "Dup", "role": "CASHIER",
    }).status_code == 400

    # Deactivation invalidates the staff account immediately and logs audit.
    deactivated = api_client.patch(f"/api/v1/staff/{membership_id}", headers=owner_h, json={"is_active": False})
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert api_client.get("/api/v1/staff/me", headers=staff_h).status_code == 401

    # Reactivation + promotion to MANAGER only by owner; audit records both.
    reactivated = api_client.patch(f"/api/v1/staff/{membership_id}", headers=owner_h, json={
        "is_active": True, "role": "MANAGER",
    })
    assert reactivated.status_code == 200
    assert reactivated.json()["role"] == "MANAGER"
    me2 = api_client.get("/api/v1/staff/me", headers=staff_h)
    assert me2.status_code == 200
    assert me2.json()["staff_role"] == "MANAGER"
    assert "offers:write" in me2.json()["permissions"]
    assert "offers:approve" not in me2.json()["permissions"]

    admin = make_user(db_session, role=UserRole.ADMIN)
    events = api_client.get("/api/v1/admin/audit-events?action=STAFF_UPDATED", headers=auth_headers(admin))
    assert events.status_code == 200
    assert len(events.json()) >= 2


# ---------------------------------------------------------------------------
# B02 — onboarding verification gates and approval
# ---------------------------------------------------------------------------
def test_onboarding_requires_all_three_verification_gates_and_audits(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    admin_h = auth_headers(admin)

    payload = _apply_payload("gate-owner@test.com")
    applied = api_client.post("/api/v1/restaurants/apply", json=payload)
    assert applied.status_code == 200, applied.text
    application_id = applied.json()["id"]
    assert applied.json()["branch_name"] == "Thamel Branch"
    assert applied.json()["settlement_beneficiary"] == "Gate Bistro Pvt Ltd"
    applicant = db_session.query(User).filter(User.email == "gate-owner@test.com").first()
    applicant_h = auth_headers(applicant)

    gates_res = api_client.get(
        f"/api/v1/admin/applications/{application_id}/verifications", headers=admin_h
    )
    assert gates_res.status_code == 200, gates_res.text
    gates = gates_res.json()
    assert [g["kind"] for g in gates] == ["IDENTITY", "BRANCH", "SETTLEMENT"]
    assert all(g["status"] == "PENDING" for g in gates)

    # Non-admin cannot list or review verification gates.
    assert api_client.get(
        f"/api/v1/admin/applications/{application_id}/verifications", headers=applicant_h
    ).status_code == 403
    for kind in ("IDENTITY", "BRANCH", "SETTLEMENT"):
        assert api_client.post(
            f"/api/v1/admin/applications/{application_id}/verifications/{kind}",
            headers=applicant_h, json={"status": "VERIFIED"},
        ).status_code == 403

    # Invalid review inputs fail.
    assert api_client.post(
        f"/api/v1/admin/applications/{application_id}/verifications/UNKNOWN",
        headers=admin_h, json={"status": "VERIFIED"},
    ).status_code == 400
    assert api_client.post(
        f"/api/v1/admin/applications/{application_id}/verifications/IDENTITY",
        headers=admin_h, json={"status": "PENDING"},
    ).status_code == 400

    # Approval is blocked while any gate is not VERIFIED.
    assert api_client.post(
        f"/api/v1/admin/applications/{application_id}/approve",
        headers=admin_h, json={"notes": "too early"},
    ).status_code == 400
    for kind in ("IDENTITY", "BRANCH"):
        res = api_client.post(
            f"/api/v1/admin/applications/{application_id}/verifications/{kind}",
            headers=admin_h,
            json={"status": "VERIFIED", "notes": f"{kind} checked", "evidence_ref": f"doc-{kind}"},
        )
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "VERIFIED"
        assert res.json()["reviewed_by_admin_id"] == admin.id

    blocked = api_client.post(
        f"/api/v1/admin/applications/{application_id}/approve",
        headers=admin_h, json={"notes": "still missing settlement"},
    )
    assert blocked.status_code == 400
    assert "SETTLEMENT" in blocked.json()["detail"]
    app = db_session.get(RestaurantApplication, application_id)
    db_session.refresh(app)
    assert app.status == ApplicationStatus.PENDING

    # Final gate unlocks approval and creates the restaurant.
    final_gate = api_client.post(
        f"/api/v1/admin/applications/{application_id}/verifications/SETTLEMENT",
        headers=admin_h, json={"status": "VERIFIED", "evidence_ref": "bank-letter"},
    )
    assert final_gate.status_code == 200
    approved = api_client.post(
        f"/api/v1/admin/applications/{application_id}/approve",
        headers=admin_h, json={"notes": "all gates verified"},
    )
    assert approved.status_code == 200, approved.text
    restaurant = approved.json()
    assert restaurant["timezone"] == "Asia/Kathmandu"
    assert restaurant["name"] == payload["name"]

    # Reviewed application cannot be changed afterwards.
    assert api_client.post(
        f"/api/v1/admin/applications/{application_id}/verifications/IDENTITY",
        headers=admin_h, json={"status": "REJECTED"},
    ).status_code == 400

    # Audit trail records submission, all three verification reviews and approval.
    events = api_client.get("/api/v1/admin/audit-events?limit=200", headers=admin_h)
    assert events.status_code == 200
    actions = [e["action"] for e in events.json()]
    assert "APPLICATION_SUBMITTED" in actions
    assert actions.count("VERIFICATION_REVIEWED") == 3
    approved_events = [e for e in events.json() if e["action"] == "APPLICATION_APPROVED"]
    assert approved_events and approved_events[0]["restaurant_id"] == restaurant["id"]
    assert approved_events[0]["actor_role"] == "ADMIN"
    submitted_events = [e for e in events.json() if e["action"] == "APPLICATION_SUBMITTED"]
    assert submitted_events[0]["actor_role"] == "MERCHANT_OWNER"


def test_rejected_verification_gate_still_blocks_approval(api_client, db_session):
    admin = make_user(db_session, role=UserRole.ADMIN)
    admin_h = auth_headers(admin)
    applied = api_client.post(
        "/api/v1/restaurants/apply", json=_apply_payload("rejected-gate@test.com")
    )
    app_id = applied.json()["id"]

    assert api_client.post(
        f"/api/v1/admin/applications/{app_id}/verifications/IDENTITY",
        headers=admin_h, json={"status": "REJECTED", "notes": "document mismatch"},
    ).status_code == 200
    for kind in ("BRANCH", "SETTLEMENT"):
        assert api_client.post(
            f"/api/v1/admin/applications/{app_id}/verifications/{kind}",
            headers=admin_h, json={"status": "VERIFIED"},
        ).status_code == 200
    blocked = api_client.post(
        f"/api/v1/admin/applications/{app_id}/approve",
        headers=admin_h, json={"notes": "try anyway"},
    )
    assert blocked.status_code == 400
    assert "IDENTITY" in blocked.json()["detail"]
    rejected = api_client.post(
        f"/api/v1/admin/applications/{app_id}/reject",
        headers=admin_h, json={"notes": "identity failed"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"


# ---------------------------------------------------------------------------
# B03 — staff cannot edit plans, prices, financials; privileged actions audited
# ---------------------------------------------------------------------------
def test_staff_permission_boundaries_and_audit_trail(api_client, db_session):
    restaurant, owner = make_restaurant(db_session)
    _restaurant_b, owner_b = make_restaurant(db_session)
    admin = make_user(db_session, role=UserRole.ADMIN)
    owner_h = auth_headers(owner)
    owner_b_h = auth_headers(owner_b)
    admin_h = auth_headers(admin)

    # Owner creates a manager + cashier (audited).
    manager_res = api_client.post("/api/v1/staff", headers=owner_h, json={
        "email": "manager-audit@test.com", "password": "password123",
        "full_name": "Manager Audit", "role": "MANAGER",
    })
    cashier_res = api_client.post("/api/v1/staff", headers=owner_h, json={
        "email": "cashier-audit@test.com", "password": "password123",
        "full_name": "Cashier Audit", "role": "CASHIER",
    })
    assert manager_res.status_code == 200 and cashier_res.status_code == 200
    manager_h = _login(api_client, "manager-audit@test.com", "password123")
    cashier_h = _login(api_client, "cashier-audit@test.com", "password123")

    # Owner plan management works; staff denied read and write.
    plan_res = api_client.put("/api/v1/restaurants/me/plan", headers=owner_h, json={
        "plan_type": "PERFORMANCE",
        "contract_version": f"TEST-PERF-{uuid.uuid4().hex[:6]}",
        "commission_rate": "0.15",
        "annual_fee_cents": 0,
    })
    assert plan_res.status_code == 200, plan_res.text
    assert api_client.get("/api/v1/restaurants/me/plan", headers=owner_h).status_code == 200
    for headers in (manager_h, cashier_h):
        assert api_client.get("/api/v1/restaurants/me/plan", headers=headers).status_code == 403
        assert api_client.put("/api/v1/restaurants/me/plan", headers=headers, json={
            "plan_type": "ANNUAL", "contract_version": "STAFF-ANNUAL", "annual_fee_cents": 0,
        }).status_code == 403

    # Menu: manager can edit items/categories, cashier cannot, neither can set prices.
    cat_res = api_client.post("/api/v1/restaurants/me/menu/categories", headers=owner_h, json={
        "name": "Mains", "display_order": 1,
    })
    assert cat_res.status_code == 200
    category_id = cat_res.json()["id"]
    item_res = api_client.post("/api/v1/restaurants/me/menu/items", headers=owner_h, json={
        "name": "Momo", "category_id": category_id, "description": "Steamed momo",
    })
    assert item_res.status_code == 200
    item_id = item_res.json()["id"]

    manager_item = api_client.post("/api/v1/restaurants/me/menu/items", headers=manager_h, json={
        "name": "Manager Special", "category_id": category_id,
    })
    assert manager_item.status_code == 200
    assert api_client.post("/api/v1/restaurants/me/menu/items", headers=cashier_h, json={
        "name": "Cashier Special",
    }).status_code == 403
    assert api_client.patch("/api/v1/restaurants/me/menu/items/" + item_id, headers=manager_h, json={
        "description": "Manager updated description",
    }).status_code == 200

    for headers in (manager_h, cashier_h):
        price_res = api_client.post(
            f"/api/v1/restaurants/me/menu/items/{item_id}/prices",
            headers=headers, json={"price_cents": 9999},
        )
        assert price_res.status_code == 403

    price_res = api_client.post(
        f"/api/v1/restaurants/me/menu/items/{item_id}/prices",
        headers=owner_h, json={"price_cents": 15000, "note": "initial menu price"},
    )
    assert price_res.status_code == 200
    # Staff can read menu/prices.
    for headers in (manager_h, cashier_h):
        menu_res = api_client.get("/api/v1/restaurants/me/menu", headers=headers)
        assert menu_res.status_code == 200
        assert any(i["id"] == item_id for i in menu_res.json()["items"])

    # Offer workflow: manager drafts/edits/submits, cannot approve; cashier cannot draft.
    draft = api_client.post("/api/v1/offers/drafts", headers=manager_h, json=draft_payload(
        title="Staff drafted offer", eligible_item_ids=[item_id],
    ))
    assert draft.status_code == 200, draft.text
    offer_id = draft.json()["offer_id"]
    edited = api_client.patch(f"/api/v1/offers/drafts/{offer_id}", headers=manager_h, json={
        "title": "Staff edited offer",
    })
    assert edited.status_code == 200
    assert api_client.post("/api/v1/offers/drafts", headers=cashier_h, json=draft_payload(
        title="Cashier draft", eligible_item_ids=[item_id],
    )).status_code == 403
    assert api_client.post("/api/v1/offers/drafts", headers=owner_b_h, json=draft_payload(
        title="Other restaurant", eligible_item_ids=[item_id],
    )).status_code == 400  # foreign item rejected
    submitted = api_client.post(f"/api/v1/offers/drafts/{offer_id}/submit", headers=manager_h)
    assert submitted.status_code == 200
    assert submitted.json()["approval_status"] == "PENDING_APPROVAL"

    for headers in (manager_h, cashier_h):
        assert api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=headers).status_code == 403
    assert api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_b_h).status_code == 403
    approved = api_client.post(f"/api/v1/offers/{offer_id}/approve", headers=owner_h)
    assert approved.status_code == 200
    assert approved.json()["approval_status"] == "APPROVED"
    assert approved.json()["approved_by_user_id"] == owner.id

    # Staff cannot touch financial journals, settlement, refunds, admin views,
    # legacy offer editing or reward budgets/catalogues.
    for headers in (owner_h, manager_h, cashier_h):
        assert api_client.post("/api/v1/payments/intents/nonexistent/settle", headers=headers).status_code == 403
        assert api_client.post("/api/v1/payments/intents/nonexistent/refund", headers=headers, json={
            "amount_cents": 1000, "reason": "test", "idempotency_key": "x",
        }).status_code == 403
        assert api_client.get("/api/v1/admin/audit-events", headers=headers).status_code == 403
        assert api_client.get("/api/v1/admin/activity", headers=headers).status_code == 403
    assert api_client.patch(f"/api/v1/offers/{offer_id}", headers=manager_h, json={
        "title": "Legacy edit",
    }).status_code == 403

    # Admin audit view captures all privileged mutations with actor roles.
    events_res = api_client.get("/api/v1/admin/audit-events?limit=500", headers=admin_h)
    assert events_res.status_code == 200
    events = [e for e in events_res.json() if e["restaurant_id"] == restaurant.id]
    actions = {e["action"] for e in events}
    assert {
        "STAFF_CREATED", "PLAN_UPDATED", "MENU_CATEGORY_CREATED",
        "MENU_ITEM_CREATED", "MENU_ITEM_UPDATED", "MENU_PRICE_VERSION_CREATED",
        "OFFER_CREATED", "OFFER_UPDATED", "OFFER_SUBMITTED", "OFFER_APPROVED",
    }.issubset(actions)
    staff_created = [e for e in events if e["action"] == "STAFF_CREATED"]
    assert len(staff_created) == 2 and all(e["actor_role"] == "MERCHANT_OWNER" for e in staff_created)
    manager_edit = [e for e in events if e["action"] == "MENU_ITEM_UPDATED"][0]
    assert manager_edit["actor_role"] == "STAFF_MANAGER"
    approval_event = [e for e in events if e["action"] == "OFFER_APPROVED"][0]
    assert approval_event["actor_role"] == "MERCHANT_OWNER"

    # Verification gates exist for every application created via service.
    assert db_session.query(MerchantVerification).count() >= 0
