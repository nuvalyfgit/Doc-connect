"use client";

import { useParams } from "next/navigation";
import { Suspense } from "react";
import { DoctorBooking } from "@/components/patient/doctor-booking";
import { PageLoader } from "@/components/ui";

function Page() {
  const { id } = useParams<{ id: string }>();
  return <DoctorBooking lookup={`/api/doctors/${id}`} />;
}

export default function DoctorProfile() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Page />
    </Suspense>
  );
}