"use client";

import { useParams } from "next/navigation";
import { CaseDetail } from "@/components/CaseDetail";

export default function AdminCaseDetailPage() {
  const params = useParams<{ id: string }>();
  return (
    <CaseDetail
      caseId={params.id}
      mode="ADMIN"
      backHref="/admin/cases"
      backLabel="Back to cases"
    />
  );
}
