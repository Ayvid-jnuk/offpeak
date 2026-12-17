"use client";

import { BookingsPanel } from "@/components/BookingsPanel";

export default function RestaurantBookingsPage() {
  return (
    <div>
      <h1 className="font-display text-3xl mb-1">Bookings</h1>
      <p className="text-sm text-ink/60 mb-6">Quote-backed bookings and one-time validation.</p>
      <BookingsPanel />
    </div>
  );
}
