import { Suspense } from "react";
import { AuthForm, AuthFrame, PortalLink } from "@/components/auth-form";

export const metadata = { title: "Create account" };

export default function PatientSignup() {
  return (
    <AuthFrame
      aside={
        <>
          <div className="eyebrow text-lime">One account, the whole family</div>
          <p className="display mt-4 max-w-md text-4xl font-bold">Book for your kids and parents from the same login.</p>
        </>
      }
    >
      <Suspense>
        <AuthForm
          portal="patient"
          mode="register"
          title={<>Get seen on time.</>}
          subtitle="Free for patients. Takes 30 seconds."
          endpoint="/api/auth/patient/register"
          footer={<>Already have an account? <PortalLink href="/login">Sign in</PortalLink></>}
        />
      </Suspense>
    </AuthFrame>
  );
}
