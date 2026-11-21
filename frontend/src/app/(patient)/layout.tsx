import { PatientFooter, PatientHeader } from "@/components/patient/header";

export default function PatientLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <PatientHeader />
      <main>{children}</main>
      <PatientFooter />
    </>
  );
}
