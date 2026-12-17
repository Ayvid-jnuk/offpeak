"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Booking } from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input } from "@/components/ui";

const STATUS_TONE: Record<Booking["status"], "neutral" | "success" | "danger" | "saffron"> = {
  BOOKED: "saffron",
  VALIDATED: "success",
  EXPIRED: "danger",
  CANCELLED: "neutral",
};

export function BookingsPanel() {
  const [bookings, setBookings] = useState<Booking[] | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [validated, setValidated] = useState<Booking | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get<Booking[]>("/bookings").then(setBookings).catch(() => setBookings([]));
  }, []);

  useEffect(load, [load]);

  async function validate() {
    setError(null);
    setValidated(null);
    setBusy(true);
    try {
      const b = await api.post<Booking>("/bookings/validate", {
        booking_code: code.trim().toUpperCase(),
      });
      setValidated(b);
      setCode("");
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't validate booking");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <Card className="flex flex-col gap-3">
        <p className="font-display text-xl">Validate a booking</p>
        <p className="text-xs text-ink/50">
          One-time validation. Expired, cancelled or already-validated codes are rejected.
        </p>
        <div className="flex gap-3 items-end">
          <Input
            label="Booking code"
            placeholder="BK-XXXXXX"
            value={code}
            onChange={(e) => setCode(e.target.value.toUpperCase())}
            className="font-mono"
          />
          <Button onClick={validate} disabled={busy || !code.trim()}>
            {busy ? "Validating…" : "Validate"}
          </Button>
        </div>
        {error && <ErrorBanner message={error} />}
        {validated && (
          <p className="text-sm text-success">
            Validated {validated.booking_ref} · {cents(validated.total_cents)} ·{" "}
            {validated.slot_date}
          </p>
        )}
      </Card>

      {bookings && bookings.length === 0 && (
        <EmptyState title="No bookings yet" body="Diner bookings for approved offers will appear here." />
      )}

      <div className="flex flex-col gap-2">
        {bookings?.map((b) => (
          <Card key={b.id} className="flex items-center justify-between gap-4 text-sm">
            <div>
              <div className="flex items-center gap-2 mb-1">
                <span className="font-mono font-medium">{b.booking_code}</span>
                <Badge tone={STATUS_TONE[b.status]}>{b.status}</Badge>
              </div>
              <p className="text-xs text-ink/50">
                {b.booking_ref} · slot {b.slot_date} · total {cents(b.total_cents)} · created{" "}
                {new Date(b.created_at).toLocaleString()}
              </p>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
