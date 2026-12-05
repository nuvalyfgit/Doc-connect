// Vitals recorded at a visit (product review 3.6): one place that knows their names,
// units and how to show them, used by the consultation form, the printed prescription
// and the visit history.

export type SugarTiming = "fasting" | "random" | "post_meal";

export interface Vitals {
  bp_systolic?: number;
  bp_diastolic?: number;
  pulse?: number;
  temperature_f?: number;
  spo2?: number;
  resp_rate?: number;
  weight_kg?: number;
  height_cm?: number;
  blood_sugar?: number;
  sugar_timing?: SugarTiming;
  /** Worked out by the server from weight and height. */
  bmi?: number;
}

export type VitalKey = Exclude<keyof Vitals, "bmi" | "sugar_timing">;

/** The form's fields: key, label, unit, input limits (same as the server's) and step. */
export const VITAL_FIELDS: { key: VitalKey; label: string; unit: string; min: number; max: number; step: number }[] = [
  { key: "pulse", label: "Pulse", unit: "/min", min: 20, max: 250, step: 1 },
  { key: "temperature_f", label: "Temperature", unit: "°F", min: 90, max: 110, step: 0.1 },
  { key: "spo2", label: "SpO₂", unit: "%", min: 50, max: 100, step: 1 },
  { key: "resp_rate", label: "Breathing", unit: "/min", min: 5, max: 60, step: 1 },
  { key: "weight_kg", label: "Weight", unit: "kg", min: 0.5, max: 300, step: 0.1 },
  { key: "height_cm", label: "Height", unit: "cm", min: 30, max: 250, step: 0.1 },
  { key: "blood_sugar", label: "Blood sugar", unit: "mg/dL", min: 20, max: 600, step: 1 },
];

export const BP_LIMITS = { systolic: [50, 260], diastolic: [30, 160] } as const;

export const SUGAR_TIMING: Record<SugarTiming, string> = { fasting: "fasting", random: "random", post_meal: "after a meal" };

/** BMI to one decimal, or null without both numbers. */
export function bmiOf(weightKg?: number | null, heightCm?: number | null): number | null {
  if (!weightKg || !heightCm) return null;
  return Math.round((weightKg / (heightCm / 100) ** 2) * 10) / 10;
}

/** The form's text values as the numbers the server takes; blanks are left out. */
export function vitalsFromForm(form: Partial<Record<VitalKey, string>>, timing: SugarTiming | ""): Vitals {
  const out: Vitals = {};
  for (const [k, raw] of Object.entries(form) as [VitalKey, string | undefined][]) {
    const n = raw === undefined || raw.trim() === "" ? NaN : Number(raw);
    if (Number.isFinite(n)) out[k] = n;
  }
  if (out.blood_sugar !== undefined && timing) out.sugar_timing = timing;
  return out;
}

/** Recorded vitals as "label: value" pairs, in reading order; nothing for an empty record. */
export function vitalsLines(v?: Vitals | null): { label: string; value: string }[] {
  if (!v) return [];
  const lines: { label: string; value: string }[] = [];
  if (v.bp_systolic && v.bp_diastolic) lines.push({ label: "BP", value: `${v.bp_systolic}/${v.bp_diastolic} mmHg` });
  for (const f of VITAL_FIELDS) {
    const value = v[f.key];
    if (value === undefined || value === null) continue;
    const timing = f.key === "blood_sugar" && v.sugar_timing ? ` (${SUGAR_TIMING[v.sugar_timing]})` : "";
    lines.push({ label: f.label, value: `${value}${f.unit.startsWith("/") || f.unit === "%" || f.unit === "°F" ? "" : " "}${f.unit}${timing}` });
  }
  const bmi = v.bmi ?? bmiOf(v.weight_kg, v.height_cm);
  if (bmi) lines.push({ label: "BMI", value: String(bmi) });
  return lines;
}
