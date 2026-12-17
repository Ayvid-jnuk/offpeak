"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { AuditEvent } from "@/lib/types";
import { Card, EmptyState } from "@/components/ui";

export default function AuditLogPage() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [actionFilter, setActionFilter] = useState("");

  useEffect(() => {
    const query = actionFilter ? `?action=${encodeURIComponent(actionFilter)}` : "";
    api.get<AuditEvent[]>(`/admin/audit-events${query}`)
      .then(setEvents)
      .catch(() => setEvents([]));
  }, [actionFilter]);

  return (
    <div>
      <div className="flex items-center justify-between mb-6">
        <h1 className="font-display text-3xl">Audit log</h1>
        <input
          value={actionFilter}
          onChange={(e) => setActionFilter(e.target.value.toUpperCase())}
          placeholder="Filter by action e.g. OFFER_APPROVED"
          className="px-4 py-2 rounded-xl border border-line bg-paper focus:bg-paper-raised outline-none text-sm"
        />
      </div>

      {events && events.length === 0 && (
        <EmptyState title="No audit events" body="Privileged merchant, staff and admin actions will appear here." />
      )}

      <div className="flex flex-col gap-2">
        {events?.map((event) => (
          <Card key={event.id} className="text-sm">
            <div className="flex items-center justify-between gap-3">
              <div>
                <span className="font-medium">{event.action}</span>
                <span className="text-ink/50"> · {event.actor_role}</span>
                <p className="text-xs text-ink/50">
                  {event.target_type} {event.target_id.slice(0, 8)}
                  {event.restaurant_id ? ` · restaurant ${event.restaurant_id.slice(0, 8)}` : ""}
                </p>
              </div>
              <span className="text-xs text-ink/40 whitespace-nowrap">
                {new Date(event.created_at).toLocaleString()}
              </span>
            </div>
            {event.metadata_json && event.metadata_json !== "{}" && (
              <pre className="mt-2 text-xs text-ink/50 overflow-x-auto">
                {event.metadata_json}
              </pre>
            )}
          </Card>
        ))}
      </div>
    </div>
  );
}
