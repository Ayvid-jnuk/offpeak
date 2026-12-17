"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type {
  Booking, Claim, MenuOut, OfferVersion, OfferWithRestaurant, Quote,
} from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Button, Card, ErrorBanner, Input } from "@/components/ui";

function localDateISO(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function OfferDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [offer, setOffer] = useState<OfferWithRestaurant | null>(null);
  const [version, setVersion] = useState<OfferVersion | null>(null);
  const [menu, setMenu] = useState<MenuOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [claiming, setClaiming] = useState(false);

  const [scheduleId, setScheduleId] = useState("");
  const [slotDate, setSlotDate] = useState(localDateISO(1));
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const [quote, setQuote] = useState<Quote | null>(null);
  const [booking, setBooking] = useState<Booking | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api.get<OfferWithRestaurant>(`/offers/${params.id}`)
      .then(async (o) => {
        if (cancelled) return;
        setOffer(o);
        try {
          const v = await api.get<OfferVersion>(`/offers/${o.id}/booking-info`);
          if (cancelled) return;
          setVersion(v);
          const activeSchedules = v.schedules.filter((s) => s.is_active);
          if (activeSchedules.length > 0) {
            setScheduleId(activeSchedules[0].id);
          }
          const m = await api.get<MenuOut>(`/restaurants/${o.restaurant_id}/menu`);
          if (cancelled) return;
          setMenu(m);
          const eligibleSet = new Set(v.eligible_item_ids);
          const firstEligible = m.items.find(
            (i) => i.is_active && i.current_price_cents != null && (eligibleSet.size === 0 || eligibleSet.has(i.id))
          );
          if (firstEligible) setQuantities({ [firstEligible.id]: 1 });
        } catch {
          // Legacy offers without an approved version keep the classic claim flow.
        }
      })
      .catch(() => setError("Couldn't load this offer"));
    return () => { cancelled = true; };
  }, [params.id]);

  const schedules = useMemo(() => version?.schedules.filter((s) => s.is_active) ?? [], [version]);
  const eligibleSet = useMemo(() => new Set(version?.eligible_item_ids ?? []), [version]);
  const eligibleItems = useMemo(() => {
    if (!menu) return [];
    return menu.items.filter(
      (i) => i.is_active && i.current_price_cents != null && (eligibleSet.size === 0 || eligibleSet.has(i.id))
    );
  }, [menu, eligibleSet]);
  const selectedSchedule = schedules.find((s) => s.id === scheduleId) ?? null;
  const selectedItems = Object.entries(quantities).filter(([, q]) => q > 0);

  function setQty(itemId: string, value: number) {
    setQuantities((prev) => ({ ...prev, [itemId]: Math.max(0, value) }));
    setQuote(null);
  }

  async function getQuote() {
    setError(null);
    setQuote(null);
    setBooking(null);
    if (!offer) return;
    setBusy(true);
    try {
      const q = await api.post<Quote>("/quotes", {
        offer_id: offer.id,
        schedule_id: scheduleId || null,
        slot_date: slotDate,
        items: selectedItems.map(([menu_item_id, quantity]) => ({ menu_item_id, quantity })),
      });
      setQuote(q);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create a quote");
    } finally {
      setBusy(false);
    }
  }

  async function confirmBooking() {
    if (!quote) return;
    setError(null);
    setBusy(true);
    try {
      const key = typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `web-${Date.now()}`;
      const b = await api.post<Booking>(`/quotes/${quote.id}/book`, {
        idempotency_key: key,
      });
      setBooking(b);
      setQuote(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't confirm booking");
    } finally {
      setBusy(false);
    }
  }

  async function claim() {
    setError(null);
    setClaiming(true);
    try {
      const c = await api.post<Claim>(`/claims/offers/${params.id}`);
      router.push(`/diner/claims?justClaimed=${c.id}`);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't claim this offer");
    } finally {
      setClaiming(false);
    }
  }

  if (!offer) {
    return error
      ? <ErrorBanner message={error} />
      : <p className="text-ink/50 text-sm">Loading…</p>;
  }

  const remaining = offer.max_redemptions - offer.redemptions_used;

  return (
    <div>
      <button onClick={() => router.back()} className="text-sm text-ink/50 mb-4">← Back</button>
      <div className="h-40 bg-teal rounded-2xl mb-4 flex items-end p-5">
        <span className="text-paper font-display text-2xl">{offer.restaurant_name}</span>
      </div>

      <div className="flex items-center gap-2 mb-3 text-sm text-ink/60">
        <span>{offer.restaurant_cuisine}</span>
        <span>·</span>
        <span>{offer.restaurant_rating.toFixed(1)} ★</span>
        {version && <Badge tone="success">v{version.version_no} approved</Badge>}
      </div>

      <h1 className="font-display text-2xl mb-2">{offer.title}</h1>
      {offer.description && <p className="text-ink/70 text-sm mb-4">{offer.description}</p>}

      <Card className="mb-4 flex flex-col gap-2 text-sm">
        <div className="flex justify-between"><span className="text-ink/60">Discount</span><span className="font-semibold">{offer.discount_percent}% off</span></div>
        <div className="flex justify-between"><span className="text-ink/60">Valid</span><span>{offer.start_date} → {offer.end_date}</span></div>
        <div className="flex justify-between"><span className="text-ink/60">Window</span><span>{offer.start_time.slice(0,5)}–{offer.end_time.slice(0,5)}</span></div>
        {selectedSchedule && (
          <div className="flex justify-between"><span className="text-ink/60">Schedule</span><span>{selectedSchedule.timezone}</span></div>
        )}
        <div className="flex justify-between"><span className="text-ink/60">Remaining</span><span>{remaining} of {offer.max_redemptions}</span></div>
      </Card>

      {error && <div className="mb-4"><ErrorBanner message={error} /></div>}

      {booking && (
        <Card className="mb-4 border-success/40">
          <p className="font-display text-xl mb-1">Booking confirmed</p>
          <p className="text-sm text-ink/60 mb-2">
            Show this code at the restaurant. It can only be validated once.
          </p>
          <p className="font-mono text-2xl tracking-wider mb-1">{booking.booking_code}</p>
          <p className="text-xs text-ink/50">
            {booking.booking_ref} · {booking.slot_date} · total {cents(booking.total_cents)}
          </p>
          <Link href="/diner/bookings" className="text-xs underline text-teal mt-2 inline-block">
            View my bookings
          </Link>
        </Card>
      )}

      {version && (
        <Card className="mb-4 flex flex-col gap-3">
          <p className="font-display text-xl">Build your order</p>
          {schedules.length > 1 && (
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="text-ink/70">Schedule</span>
              <select
                value={scheduleId}
                onChange={(e) => { setScheduleId(e.target.value); setQuote(null); }}
                className="px-4 py-2.5 rounded-xl border border-line bg-paper"
              >
                {schedules.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.day_of_week == null ? "Daily" : `Weekday ${s.day_of_week}`} {s.start_time.slice(0, 5)}–{s.end_time.slice(0, 5)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <Input
            label="Visit date"
            type="date"
            value={slotDate}
            min={selectedSchedule?.valid_from}
            max={selectedSchedule?.valid_to}
            onChange={(e) => { setSlotDate(e.target.value); setQuote(null); }}
          />

          <div>
            <p className="text-sm font-medium mb-2">Menu items</p>
            {eligibleItems.length === 0 ? (
              <p className="text-xs text-ink/50">No priced menu items are currently available for this offer.</p>
            ) : (
              <div className="flex flex-col gap-2">
                {eligibleItems.map((item) => (
                  <div key={item.id} className="flex items-center justify-between gap-3 border border-line rounded-xl px-3 py-2">
                    <div>
                      <p className="text-sm font-medium">{item.name}</p>
                      <p className="text-xs text-ink/50">{cents(item.current_price_cents ?? 0)}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setQty(item.id, (quantities[item.id] ?? 0) - 1)}
                        className="w-7 h-7 rounded-full border border-line text-sm"
                      >
                        −
                      </button>
                      <span className="w-5 text-center text-sm">{quantities[item.id] ?? 0}</span>
                      <button
                        type="button"
                        onClick={() => setQty(item.id, (quantities[item.id] ?? 0) + 1)}
                        className="w-7 h-7 rounded-full border border-line text-sm"
                      >
                        +
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <Button
            onClick={getQuote}
            disabled={busy || !slotDate || selectedItems.length === 0}
          >
            {busy && !quote ? "Getting quote…" : "Get quote"}
          </Button>

          {quote && (
            <div className="border-t border-line pt-3 flex flex-col gap-2 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-medium">Quote {quote.quote_ref}</span>
                <Badge tone="saffron">{quote.status}</Badge>
              </div>
              {quote.baseline_snapshot.items.map((line) => (
                <div key={line.menu_item_id} className="flex justify-between text-xs text-ink/60">
                  <span>{line.quantity} × {line.name} (price v{line.price_version_no})</span>
                  <span>{cents(line.line_total_cents)}</span>
                </div>
              ))}
              <div className="flex justify-between"><span className="text-ink/60">Subtotal</span><span>{cents(quote.subtotal_cents)}</span></div>
              <div className="flex justify-between text-success"><span>Discount</span><span>−{cents(quote.discount_amount_cents)}</span></div>
              <div className="flex justify-between font-semibold"><span>Total</span><span>{cents(quote.total_cents)}</span></div>
              <p className="text-xs text-ink/50">
                Price snapshot locked at quote issuance. Expires {new Date(quote.expires_at).toLocaleTimeString()}.
              </p>
              <Button onClick={confirmBooking} disabled={busy}>
                {busy ? "Booking…" : "Confirm booking"}
              </Button>
            </div>
          )}
        </Card>
      )}

      <Button onClick={claim} disabled={claiming || remaining <= 0} variant="ghost" className="w-full">
        {remaining <= 0 ? "Fully claimed" : claiming ? "Claiming…" : "Claim offer (classic)"}
      </Button>
    </div>
  );
}
