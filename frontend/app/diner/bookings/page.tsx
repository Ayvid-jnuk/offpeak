"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Booking } from "@/lib/types";
import { cents } from "@/lib/types";
import { Badge, Card, EmptyState } from "@/components/ui";

const STATUS_TONE: Record<Booking["status"], "neutral" | "success" | "danger" | "saffron"> = {
  BOOKED: "saffron",
  VALIDATED: "success",
  EXPIRED: "danger",
  CANCELLED: "neutral",
};

export default function BookingsPage() {
  const [bookings, setBookings] = useState<Booking[] | null>(null);

  useEffect(() => {
    api.get<Booking[]>("/bookings/mine").then(setBookings).catch(() => setBookings([]));
  }, []);

  return (
    <div>
      <h1 className="font-display text-3xl mb-6">My bookings</h1>

      {bookings && bookings.length === 0 && (
        <EmptyState
          title="No bookings yet"
          body="Choose an offer, get a price-locked quote and confirm a booking to see your code here."
        />
      )}

      <div className="flex flex-col gap-3">
        {bookings?.map((booking) => (
          <Card key={booking.id} className="flex flex-col gap-1">
            <div className="flex items-center justify-between">
              <p className="font-mono text-lg tracking-wider">{booking.booking_code}</p>
              <Badge tone={STATUS_TONE[booking.status]}>{booking.status}</Badge>
            </div>
            <p className="text-sm text-ink/60">
              {booking.booking_ref} · {booking.slot_date} · {cents(booking.total_cents)}
            </p>
            <p className="text-xs text-ink/40">
              Valid until {new Date(booking.valid_until).toLocaleString()}
            </p>
          </Card>
        ))}
      </div>
    </div>
  );
}
