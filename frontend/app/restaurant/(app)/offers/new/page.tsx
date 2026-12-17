"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { MenuOut, OfferVersion } from "@/lib/types";
import { cents } from "@/lib/types";
import { Button, Card, ErrorBanner, Input, Textarea } from "@/components/ui";

const todayISO = () => new Date().toISOString().slice(0, 10);
const inWeekISO = () => new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10);

export default function NewOfferPage() {
  const router = useRouter();
  const [menu, setMenu] = useState<MenuOut | null>(null);
  const [eligible, setEligible] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [discount, setDiscount] = useState("20");
  const [minPurchase, setMinPurchase] = useState("0");
  const [discountCap, setDiscountCap] = useState("");
  const [timezone, setTimezone] = useState("Asia/Kathmandu");
  const [dayOfWeek, setDayOfWeek] = useState("");
  const [startDate, setStartDate] = useState(todayISO());
  const [endDate, setEndDate] = useState(inWeekISO());
  const [startTime, setStartTime] = useState("14:00");
  const [endTime, setEndTime] = useState("16:00");
  const [capacity, setCapacity] = useState("20");
  const [limitPerDiner, setLimitPerDiner] = useState("1");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.get<MenuOut>("/restaurants/me/menu").then(setMenu).catch(() => setMenu(null));
  }, []);

  function toggleItem(id: string) {
    setEligible((prev) => prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]);
  }

  async function submit(forApproval: boolean) {
    setError(null);
    setLoading(true);
    try {
      const capCents = discountCap.trim()
        ? Math.round(parseFloat(discountCap) * 100)
        : null;
      const version = await api.post<OfferVersion>("/offers/drafts", {
        title,
        description: description || null,
        discount_percent: parseInt(discount, 10),
        discount_type: "PERCENT",
        discount_cap_cents: capCents && capCents > 0 ? capCents : null,
        min_purchase_cents: Math.round(parseFloat(minPurchase || "0") * 100),
        baseline_price_source: "MENU_PRICE_VERSION",
        eligible_item_ids: eligible,
        stacking_policy: "NO_STACKING",
        timezone,
        schedules: [{
          day_of_week: dayOfWeek === "" ? null : parseInt(dayOfWeek, 10),
          start_time: `${startTime}:00`,
          end_time: `${endTime}:00`,
          valid_from: startDate,
          valid_to: endDate,
          capacity_per_slot: parseInt(capacity, 10),
          booking_limit_per_diner: parseInt(limitPerDiner, 10),
          timezone,
        }],
      });
      if (forApproval) {
        await api.post(`/offers/drafts/${version.offer_id}/submit`);
      }
      router.push("/restaurant/offers");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create offer draft");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="max-w-2xl">
      <h1 className="font-display text-3xl mb-2">New offer draft</h1>
      <p className="text-sm text-ink/60 mb-6">
        Drafts are versioned. Submit for approval, then approve as the restaurant owner before diners can quote.
      </p>
      <Card className="flex flex-col gap-4">
        {error && <ErrorBanner message={error} />}
        <Input label="Title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Afternoon Pasta Special" />
        <Textarea label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} rows={2} />
        <div className="grid grid-cols-2 gap-4">
          <Input label="Discount %" type="number" min={1} max={100} value={discount} onChange={(e) => setDiscount(e.target.value)} />
          <Input label="Min purchase (NPR)" type="number" step="0.01" value={minPurchase} onChange={(e) => setMinPurchase(e.target.value)} />
          <Input label="Discount cap (NPR, optional)" type="number" step="0.01" value={discountCap} onChange={(e) => setDiscountCap(e.target.value)} />
          <Input label="Timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)} placeholder="Asia/Kathmandu" />
        </div>

        <div className="border-t border-line pt-4">
          <p className="font-medium text-sm mb-3">Schedule window</p>
          <div className="grid grid-cols-2 gap-4">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="text-ink/70">Repeats</span>
              <select
                value={dayOfWeek}
                onChange={(e) => setDayOfWeek(e.target.value)}
                className="px-4 py-2.5 rounded-xl border border-line bg-paper"
              >
                <option value="">Daily</option>
                <option value="0">Monday</option>
                <option value="1">Tuesday</option>
                <option value="2">Wednesday</option>
                <option value="3">Thursday</option>
                <option value="4">Friday</option>
                <option value="5">Saturday</option>
                <option value="6">Sunday</option>
              </select>
            </label>
            <Input label="Capacity per slot" type="number" min={1} value={capacity} onChange={(e) => setCapacity(e.target.value)} />
            <Input label="Valid from" type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
            <Input label="Valid to" type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} />
            <Input label="Start time (local)" type="time" value={startTime} onChange={(e) => setStartTime(e.target.value)} />
            <Input label="End time (local)" type="time" value={endTime} onChange={(e) => setEndTime(e.target.value)} />
            <Input label="Booking limit per diner" type="number" min={1} value={limitPerDiner} onChange={(e) => setLimitPerDiner(e.target.value)} />
          </div>
        </div>

        {menu && menu.items.length > 0 && (
          <div className="border-t border-line pt-4">
            <p className="font-medium text-sm mb-1">Eligible menu items</p>
            <p className="text-xs text-ink/50 mb-2">
              Leave all unchecked to make every active menu item eligible.
            </p>
            <div className="flex flex-col gap-1 max-h-52 overflow-y-auto">
              {menu.items.filter((i) => i.is_active).map((item) => (
                <label key={item.id} className="flex items-center justify-between text-sm py-1">
                  <span className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={eligible.includes(item.id)}
                      onChange={() => toggleItem(item.id)}
                    />
                    {item.name}
                  </span>
                  <span className="text-ink/50 text-xs">
                    {item.current_price_cents != null ? cents(item.current_price_cents) : "No price"}
                  </span>
                </label>
              ))}
            </div>
          </div>
        )}

        <div className="flex gap-3">
          <Button variant="ghost" onClick={() => submit(false)} disabled={loading || !title}>
            {loading ? "Saving…" : "Save draft"}
          </Button>
          <Button onClick={() => submit(true)} disabled={loading || !title}>
            {loading ? "Saving…" : "Save & submit for approval"}
          </Button>
        </div>
      </Card>
    </div>
  );
}
