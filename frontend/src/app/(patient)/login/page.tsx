import { Suspense } from "react";
import { AuthFrame } from "@/components/auth-form";
import { PatientLoginSwitch } from "@/components/doctor/otp-login";

export const metadata = { title: "Sign in" };

export default async function PatientLogin({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const { next } = await searchParams;
  return (
    <AuthFrame
      aside={
        <>
          <div className="display text-6xl font-extrabold leading-none text-lime">07</div>
          <p className="display mt-4 max-w-md text-4xl font-bold">Your token, your ETA, your prescriptions. All in one place.</p>
        </>
      }
    >
      <Suspense>
        <PatientLoginSwitch next={next} />
      </Suspense>
    </AuthFrame>
  );
}
