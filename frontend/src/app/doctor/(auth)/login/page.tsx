import { Suspense } from "react";
import { DoctorLoginSwitch } from "@/components/doctor/otp-login";

export const metadata = { title: "Doctor sign in" };

export default function DoctorLogin() {
  return (
    <Suspense>
      <DoctorLoginSwitch />
    </Suspense>
  );
}
