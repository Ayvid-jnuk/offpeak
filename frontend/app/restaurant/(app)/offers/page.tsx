"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Offer, OfferVersion } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, LinkButton } from "@/components/ui";

const STATUS_TONE: Record<Offer["status"], "neutral" | "success" | "danger" | "saffron"> = {
  DRAFT: "neutral",
  SIMULATED: "saffron",
  APPROVED: "success",
  SCHEDULED: "saffron",
  ACTIVE: "success",
  INACTIVE: "neutral",
  PAUSED: "saffron",
  EXPIRED: "danger",
  ARCHIVED: "neutral",
};

const APPROVAL_TONE: Record<OfferVersion["approval_status"], "neutral" | "success" | "danger" | "saffron"> = {
  DRAFT: "neutral",
  PENDING_APPROVAL: "saffron",
  APPROVED: "success",
  REJECTED: "danger",
};

export default function RestaurantOffersPage() {
  const [offers, setOffers] = useState<Offer[] | null>(null);
  const [versions, setVersions] = useState<Record<string, OfferVersion[]>>({});
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(() => {
    api.get<Offer[]>("/offers/mine/list")
      .then((list) => {
        setOffers(list);
        list.forEach((offer) => {
          api.get<OfferVersion[]>(`/offers/${offer.id}/versions`)
            .then((vs) => setVersions((prev) => ({ ...prev, [offer.id]: vs })))
            .catch(() => null);
        });
      })
      .catch(() => setOffers([]));
  }, []);

  useEffect(load, [load]);

  async function toggleStatus(offer: Offer) {
    setError(null);
    setBusyId(offer.id);
    try {
      await api.patch(`/offers/${offer.id}`, {
        status: offer.status === "ACTIVE" ? "INACTIVE" : "ACTIVE",
      });
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update offer");
    } finally {
      setBusyId(null);
    }
  }

  async function submitOffer(offerId: string) {
    setError(null);
    setBusyId(offerId);
    try {
      await api.post(`/offers/drafts/${offerId}/submit`);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't submit offer");
    } finally {
      setBusyId(null);
    }
  }

  async function approveOffer(offerId: string) {
    setError(null);
    setBusyId(offerId);
    try {
      await api.post(`/offers/${offerId}/approve`);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't approve offer");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="font-display text-3xl">Offers</h1>
        <LinkButton href="/restaurant/offers/new" variant="primary">New offer</LinkButton>
      </div>

      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      {offers && offers.length === 0 && (
        <EmptyState title="No offers yet" body="Create an offer manually, or use the recommendation on your dashboard to pre-fill one." />
      )}

      <div className="flex flex-col gap-3">
        {offers?.map((offer) => {
          const latest = versions[offer.id]?.[0] ?? null;
          const schedule = latest?.schedules[0] ?? null;
          return (
            <Card key={offer.id} className="flex flex-col gap-3">
              <div className="flex items-center justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <p className="font-medium">{offer.title}</p>
                    <Badge tone={STATUS_TONE[offer.status]}>{offer.status}</Badge>
                    {latest && (
                      <Badge tone={APPROVAL_TONE[latest.approval_status]}>
                        v{latest.version_no} · {latest.approval_status}
                      </Badge>
                    )}
                  </div>
                  <p className="text-sm text-ink/50">
                    {offer.discount_percent}% off · {offer.start_date} → {offer.end_date} ·{" "}
                    {offer.start_time.slice(0, 5)}–{offer.end_time.slice(0, 5)} ·{" "}
                    {offer.redemptions_used}/{offer.max_redemptions} claimed
                  </p>
                  {schedule && (
                    <p className="text-xs text-ink/40 mt-1">
                      Slot capacity {schedule.capacity_per_slot} · limit {schedule.booking_limit_per_diner}/diner ·{" "}
                      {schedule.timezone} · {schedule.day_of_week == null ? "daily" : `weekday ${schedule.day_of_week}`}
                    </p>
                  )}
                </div>
                <div className="flex gap-2">
                  {latest && (latest.approval_status === "DRAFT" || latest.approval_status === "REJECTED") && (
                    <Button variant="secondary" disabled={busyId === offer.id} onClick={() => submitOffer(offer.id)}>
                      Submit for approval
                    </Button>
                  )}
                  {latest && latest.approval_status === "PENDING_APPROVAL" && (
                    <Button disabled={busyId === offer.id} onClick={() => approveOffer(offer.id)}>
                      Approve
                    </Button>
                  )}
                  {!latest && offer.status !== "EXPIRED" && (
                    <Button variant="ghost" disabled={busyId === offer.id} onClick={() => toggleStatus(offer)}>
                      {offer.status === "ACTIVE" ? "Deactivate" : "Activate"}
                    </Button>
                  )}
                </div>
              </div>
              {latest && latest.approval_status === "APPROVED" && (offer.status === "ACTIVE" || offer.status === "INACTIVE") && (
                <div className="flex justify-end">
                  <Button variant="ghost" disabled={busyId === offer.id} onClick={() => toggleStatus(offer)}>
                    {offer.status === "ACTIVE" ? "Deactivate" : "Activate"}
                  </Button>
                </div>
              )}
            </Card>
          );
        })}
      </div>
    </div>
  );
}
