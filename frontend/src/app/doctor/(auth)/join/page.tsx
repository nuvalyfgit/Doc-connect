import { PortalLink } from "@/components/auth-form";
import { OtpLogin } from "@/components/doctor/otp-login";

export const metadata = { title: "Join as a doctor" };

export default function DoctorJoin() {
  return (
    <OtpLogin
      title={<>Bring your clinic online.</>}
      subtitle="Sign up with your mobile number. We check your medical registration before patients can book you, usually within a working day."
      footer={<>Already registered? <PortalLink href="/doctor/login">Sign in</PortalLink></>}
    />
  );
}
