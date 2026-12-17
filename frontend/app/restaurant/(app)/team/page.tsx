"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { StaffMember } from "@/lib/types";
import { Badge, Button, Card, EmptyState, ErrorBanner, Input } from "@/components/ui";

export default function TeamPage() {
  const [staff, setStaff] = useState<StaffMember[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"MANAGER" | "CASHIER">("CASHIER");

  const load = useCallback(() => {
    api.get<StaffMember[]>("/staff").then(setStaff).catch(() => setStaff([]));
  }, []);

  useEffect(load, [load]);

  async function createStaff() {
    setError(null);
    setBusy(true);
    try {
      await api.post("/staff", { full_name: fullName, email, password, role });
      setFullName("");
      setEmail("");
      setPassword("");
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't create staff account");
    } finally {
      setBusy(false);
    }
  }

  async function updateStaff(member: StaffMember, data: { is_active?: boolean; role?: "MANAGER" | "CASHIER" }) {
    setError(null);
    setBusy(true);
    try {
      await api.patch(`/staff/${member.id}`, data);
      load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't update staff member");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="font-display text-3xl mb-1">Team</h1>
        <p className="text-sm text-ink/60">
          Create manager or cashier accounts scoped to this restaurant. Staff cannot edit prices, plans or financial journals.
        </p>
      </div>

      {error && <ErrorBanner message={error} />}

      <Card className="flex flex-col gap-3">
        <p className="font-medium">Add staff account</p>
        <div className="grid md:grid-cols-2 gap-4">
          <Input label="Full name" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <Input label="Password (min 6 chars)" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-ink/70">Role</span>
            <select
              value={role}
              onChange={(e) => setRole(e.target.value as "MANAGER" | "CASHIER")}
              className="px-4 py-2.5 rounded-xl border border-line bg-paper"
            >
              <option value="CASHIER">Cashier — validate bookings, redeem claims</option>
              <option value="MANAGER">Manager — draft offers and edit menu items</option>
            </select>
          </label>
        </div>
        <Button onClick={createStaff} disabled={busy || !fullName || !email || password.length < 6}>
          Create staff account
        </Button>
      </Card>

      {staff && staff.length === 0 && (
        <EmptyState title="No staff yet" body="Add a cashier or manager account for your restaurant." />
      )}

      <div className="flex flex-col gap-3">
        {staff?.map((member) => (
          <Card key={member.id} className="flex items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <p className="font-medium">{member.full_name}</p>
                <Badge tone={member.role === "MANAGER" ? "saffron" : "neutral"}>{member.role}</Badge>
                {member.is_active ? <Badge tone="success">ACTIVE</Badge> : <Badge tone="danger">INACTIVE</Badge>}
              </div>
              <p className="text-sm text-ink/50">{member.email}</p>
            </div>
            <div className="flex gap-2">
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => updateStaff(member, { role: member.role === "MANAGER" ? "CASHIER" : "MANAGER" })}
              >
                Make {member.role === "MANAGER" ? "cashier" : "manager"}
              </Button>
              <Button
                variant="ghost"
                disabled={busy}
                onClick={() => updateStaff(member, { is_active: !member.is_active })}
              >
                {member.is_active ? "Deactivate" : "Reactivate"}
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
