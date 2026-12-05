import { describe, expect, it } from "vitest";
import { bmiOf, vitalsFromForm, vitalsLines } from "./vitals";

describe("vitals (review 3.6)", () => {
  it("works out BMI to one decimal, only with both numbers", () => {
    expect(bmiOf(70, 175)).toBe(22.9);
    expect(bmiOf(70, null)).toBeNull();
    expect(bmiOf(undefined, 175)).toBeNull();
  });

  it("sends numbers, leaves blanks out, and keeps sugar timing only with a reading", () => {
    expect(vitalsFromForm({ pulse: "72", temperature_f: "98.6", spo2: "", weight_kg: " " }, "fasting")).toEqual({
      pulse: 72,
      temperature_f: 98.6,
    });
    expect(vitalsFromForm({ blood_sugar: "110" }, "fasting")).toEqual({ blood_sugar: 110, sugar_timing: "fasting" });
  });

  it("reads back in order, with units", () => {
    const lines = vitalsLines({ bp_systolic: 120, bp_diastolic: 80, pulse: 72, temperature_f: 98.6, spo2: 98, weight_kg: 70, height_cm: 175, blood_sugar: 110, sugar_timing: "post_meal", bmi: 22.9 });
    expect(lines.map((l) => `${l.label} ${l.value}`)).toEqual([
      "BP 120/80 mmHg",
      "Pulse 72/min",
      "Temperature 98.6°F",
      "SpO₂ 98%",
      "Weight 70 kg",
      "Height 175 cm",
      "Blood sugar 110 mg/dL (after a meal)",
      "BMI 22.9",
    ]);
    expect(vitalsLines({})).toEqual([]);
    expect(vitalsLines(undefined)).toEqual([]);
  });
});
