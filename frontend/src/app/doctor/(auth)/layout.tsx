import Link from "next/link";
import { Logo } from "@/components/ui";

export default function DoctorAuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative min-h-dvh overflow-hidden bg-brand-900 text-white">
      <div className="dot-grid-dark absolute inset-0" />
      <div className="relative mx-auto flex max-w-7xl items-center justify-between px-6 py-6">
        <Logo dark href="/" />
        <Link href="/" className="text-sm font-semibold text-white/60 hover:text-white">Patient site →</Link>
      </div>
      <div className="relative mx-auto grid max-w-7xl items-center gap-16 px-6 pb-20 pt-6 lg:grid-cols-2">
        <div className="flex justify-center lg:justify-start">{children}</div>
        <div className="hidden lg:block">
          <div className="eyebrow text-lime">Doctor portal</div>
          <div className="mt-6 flex gap-3">
            {["1", "4"].map((d, i) => (
              <span key={i} className="relative grid h-56 w-40 animate-flip place-items-center rounded-xl bg-black/30 font-mono text-[10rem] font-bold leading-none text-lime" style={{ animationDelay: `${i * 140}ms` }}>
                {d}
                <span className="absolute inset-x-0 top-1/2 h-0.5 bg-brand-900" />
              </span>
            ))}
          </div>
          <p className="display mt-10 max-w-md text-4xl font-bold">Now serving. One tap calls the next patient and every ETA in the line updates.</p>
        </div>
      </div>
    </div>
  );
}
