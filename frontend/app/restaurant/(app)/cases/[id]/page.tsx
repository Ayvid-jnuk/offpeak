"use client";

import { useParams } from "next/navigation";
import { CaseDetail } from "@/components/CaseDetail";

export default function RestaurantCaseDetailPage() {
  const params = useParams<{ id: string }>();
  return (
    <CaseDetail
      caseId={params.id}
      mode="MERCHANT"
      backHref="/restaurant/cases"
      backLabel="Back to cases"
    />
  );
}
