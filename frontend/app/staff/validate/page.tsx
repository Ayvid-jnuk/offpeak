"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { StaffContext } from "@/lib/types";
import { BookingsPanel } from "@/components/BookingsPanel";
import { Badge, Card } from "@/components/ui";

export default function StaffValidatePage() {
  const [ctx, setCtx] = useState<StaffContext | null>(null);

  useEffect(() => {
    api.get<StaffContext>("/staff/me").then(setCtx).catch(() => null);
  }, []);

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl mb-1">Validate bookings</h1>
        {ctx && (
          <p className="text-sm text-ink/60 flex items-center gap-2">
            {ctx.restaurant_name} · <Badge tone="saffron">{ctx.staff_role}</Badge>
          </p>
        )}
      </div>
      {ctx && (
        <Card className="text-xs text-ink/60">
          <p className="font-medium text-ink/70 mb-1">Your permissions</p>
          <p className="font-mono">{ctx.permissions.join(" · ")}</p>
          <p className="mt-2 text-ink/50">
            Staff accounts cannot edit plans, prices, offer approvals or financial journals.
          </p>
        </Card>
      )}
      <BookingsPanel />
    </div>
  );
}
