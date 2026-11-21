import { DoctorShell } from "@/components/doctor/shell";

export const metadata = { title: "Doctor" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <DoctorShell>{children}</DoctorShell>;
}
