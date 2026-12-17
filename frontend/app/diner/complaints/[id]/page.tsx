"use client";

import { useParams } from "next/navigation";
import { CaseDetail } from "@/components/CaseDetail";

export default function DinerComplaintDetailPage() {
  const params = useParams<{ id: string }>();
  return (
    <CaseDetail
      caseId={params.id}
      mode="DINER"
      backHref="/diner/complaints"
      backLabel="Back to support"
    />
  );
}
