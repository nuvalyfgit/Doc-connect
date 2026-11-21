// The API sends clinic-local wall-clock times without a zone ("2026-11-07T17:30:00").
// Parse them as-is so 17:30 always shows as 17:30, whatever the viewer's zone.
function parts(iso: string) {
  const [d, t = "00:00"] = iso.split("T");
  const [y, m, day] = d.split("-").map(Number);
  const [hh, mm] = t.split(":").map(Number);
  return { y, m, day, hh, mm };
}

export function localDate(iso: string): Date {
  const p = parts(iso);
  return new Date(p.y, p.m - 1, p.day, p.hh, p.mm);
}

export function time12(iso: string | null | undefined): string {
  if (!iso) return "—";
  const { hh, mm } = parts(iso);
  const h = hh % 12 || 12;
  return `${h}:${String(mm).padStart(2, "0")} ${hh < 12 ? "AM" : "PM"}`;
}

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const WEEKDAYS_MON = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function todayIso(): string {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
}

export function dayLabel(isoDate: string, opts: { relative?: boolean } = { relative: true }): string {
  const d = localDate(isoDate.slice(0, 10));
  const t = localDate(todayIso());
  const diff = Math.round((d.getTime() - t.getTime()) / 86400000);
  if (opts.relative) {
    if (diff === 0) return "Today";
    if (diff === 1) return "Tomorrow";
    if (diff === -1) return "Yesterday";
  }
  return `${DAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

export function shortDay(isoDate: string) {
  const d = localDate(isoDate.slice(0, 10));
  return { dow: DAYS[d.getDay()], date: d.getDate(), month: MONTHS[d.getMonth()] };
}

export function whenLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  return `${dayLabel(iso)} · ${time12(iso)}`;
}

export function rupees(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return "₹" + n.toLocaleString("en-IN");
}

export function minutesUntil(iso: string | null | undefined, now = new Date()): number | null {
  if (!iso) return null;
  return Math.round((localDate(iso).getTime() - now.getTime()) / 60000);
}

export function initials(name: string): string {
  return name.replace(/^Dr\.?\s+/i, "").split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
}

export function pad2(n: number) {
  return String(n).padStart(2, "0");
}

export const STATUS_LABEL: Record<string, string> = {
  confirmed: "Booked",
  checked_in: "Checked in",
  in_consult: "In consult",
  completed: "Completed",
  cancelled: "Cancelled",
  no_show: "No-show",
  onboarding: "Signing up",
  pending: "Under review",
};

export function slotPeriod(iso: string): "Morning" | "Afternoon" | "Evening" {
  const { hh } = parts(iso);
  return hh < 12 ? "Morning" : hh < 17 ? "Afternoon" : "Evening";
}
