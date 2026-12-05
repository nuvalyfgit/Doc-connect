import { Logo } from "@/components/ui";
import { dayLabel } from "@/lib/format";
import type { Appointment, Prescription } from "@/lib/types";
import { vitalsLines } from "@/lib/vitals";

/** Printable prescription. Uses the browser's "Save as PDF" for now. */
export function PrescriptionSheet({ a, rx, doctorName, doctorTitle, regNo }: { a: Appointment; rx: Prescription; doctorName: string; doctorTitle?: string; regNo?: string }) {
  return (
    <article className="overflow-hidden rounded-xl border border-line bg-white print:rounded-none print:border-0">
      <header className="flex items-start justify-between gap-4 border-b border-line bg-mint-50 p-6">
        <div>
          <div className="display text-2xl font-bold">{doctorName}</div>
          <div className="text-sm text-ink-2">{doctorTitle}</div>
          {regNo && <div className="num text-xs text-ink-3">Reg. {regNo}</div>}
          {a.clinic && <div className="mt-1 text-sm text-ink-3">{a.clinic.name}, {a.clinic.locality}, {a.clinic.city}</div>}
        </div>
        <div className="text-right">
          <div className="display text-6xl font-extrabold leading-none text-brand">℞</div>
          <div className="num mt-1 text-xs text-ink-3">{a.code}</div>
        </div>
      </header>
      <div className="grid grid-cols-2 gap-4 border-b border-line px-6 py-4 text-sm sm:grid-cols-3">
        <div><div className="eyebrow text-ink-3">Patient</div><div className="font-bold">{a.patient.name}</div></div>
        <div><div className="eyebrow text-ink-3">Date</div><div className="font-bold">{dayLabel(a.visit_date, { relative: false })}</div></div>
        <div><div className="eyebrow text-ink-3">Consult</div><div className="font-bold">{a.mode === "video" ? "Video" : "In clinic"}</div></div>
      </div>
      {vitalsLines(rx.vitals).length > 0 && (
        <div className="border-b border-line px-6 py-4">
          <div className="eyebrow text-ink-3">Vitals</div>
          <dl className="mt-2 grid grid-cols-2 gap-x-6 gap-y-1.5 text-sm sm:grid-cols-4">
            {vitalsLines(rx.vitals).map((l) => (
              <div key={l.label}><dt className="text-xs text-ink-3">{l.label}</dt><dd className="num font-bold">{l.value}</dd></div>
            ))}
          </dl>
        </div>
      )}
      <div className="space-y-6 p-6">
        {rx.diagnosis && (
          <section>
            <div className="eyebrow text-brand">Diagnosis</div>
            <div className="display mt-1 text-2xl font-bold">{rx.diagnosis}</div>
          </section>
        )}
        {rx.medicines.length > 0 && (
          <section>
            <div className="eyebrow text-brand">Medicines</div>
            <ol className="mt-3 divide-y divide-line rounded-2xl border border-line">
              {rx.medicines.map((m, i) => (
                <li key={i} className="grid grid-cols-[auto_1fr] gap-4 p-4 sm:grid-cols-[auto_1.4fr_1fr_1fr_1fr]">
                  <span className="num grid size-7 place-items-center rounded-full bg-ink text-xs font-bold text-white">{i + 1}</span>
                  <div className="font-bold">{m.name}{m.notes && <div className="text-xs font-normal text-ink-3">{m.notes}</div>}</div>
                  <div className="col-start-2 text-sm text-ink-2 sm:col-start-auto">{m.dosage}</div>
                  <div className="col-start-2 text-sm text-ink-2 sm:col-start-auto">{m.frequency}</div>
                  <div className="col-start-2 text-sm font-semibold sm:col-start-auto">{m.duration}</div>
                </li>
              ))}
            </ol>
          </section>
        )}
        {rx.tests.length > 0 && (
          <section>
            <div className="eyebrow text-brand">Tests</div>
            <div className="mt-2 flex flex-wrap gap-2">{rx.tests.map((t) => <span key={t} className="chip">{t}</span>)}</div>
          </section>
        )}
        {rx.advice && (
          <section>
            <div className="eyebrow text-brand">Advice</div>
            <p className="mt-1 whitespace-pre-line text-ink-2">{rx.advice}</p>
          </section>
        )}
        {rx.follow_up_date && (
          <section className="rounded-2xl bg-mint-50 p-4">
            <span className="eyebrow text-brand">Follow-up</span> <span className="ml-2 font-bold">{dayLabel(rx.follow_up_date, { relative: false })}</span>
          </section>
        )}
      </div>
      <footer className="flex items-center justify-between border-t border-line px-6 py-4 text-xs text-ink-3">
        <Logo compact />
        <span>Issued under the Telemedicine Practice Guidelines, 2020</span>
      </footer>
    </article>
  );
}
