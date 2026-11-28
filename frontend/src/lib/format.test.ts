// Task P1-09. These helpers are where the backend's "naive local wall-clock time"
// decision meets the browser, and getting it wrong shows a patient the wrong
// appointment time — so they are worth pinning down.

import { describe, expect, it } from "vitest";
import {
  dayLabel,
  initials,
  localDate,
  minutesUntil,
  rupees,
  shortDay,
  slotPeriod,
  time12,
  todayIso,
  whenLabel,
} from "./format";

describe("localDate", () => {
  it("parses a clinic time as-is, ignoring the viewer's time zone", () => {
    // The whole point: the API sends "17:30" with no zone and it must render as 17:30
    // whether the viewer is in Pune, London or San Francisco. Parsing this with
    // `new Date(iso)` would shift it.
    const d = localDate("2026-11-07T17:30:00");
    expect(d.getHours()).toBe(17);
    expect(d.getMinutes()).toBe(30);
    expect(d.getFullYear()).toBe(2026);
    expect(d.getMonth()).toBe(10); // November, zero-indexed
    expect(d.getDate()).toBe(7);
  });

  it("defaults to midnight for a date with no time", () => {
    const d = localDate("2026-11-07");
    expect(d.getHours()).toBe(0);
    expect(d.getMinutes()).toBe(0);
  });
});

describe("time12", () => {
  it.each([
    ["2026-11-07T00:00:00", "12:00 AM"], // midnight is 12 AM, not 0 AM
    ["2026-11-07T00:05:00", "12:05 AM"],
    ["2026-11-07T09:05:00", "9:05 AM"],
    ["2026-11-07T12:00:00", "12:00 PM"], // noon is 12 PM, not 0 PM
    ["2026-11-07T12:30:00", "12:30 PM"],
    ["2026-11-07T13:00:00", "1:00 PM"],
    ["2026-11-07T17:30:00", "5:30 PM"],
    ["2026-11-07T23:59:00", "11:59 PM"],
  ])("renders %s as %s", (iso, expected) => {
    expect(time12(iso)).toBe(expected);
  });

  it("shows a dash rather than 'Invalid Date' when there is no time", () => {
    expect(time12(null)).toBe("—");
    expect(time12(undefined)).toBe("—");
    expect(time12("")).toBe("—");
  });
});

describe("dayLabel", () => {
  const isoFor = (offsetDays: number) => {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  };

  it("uses relative wording for the days either side of today", () => {
    expect(dayLabel(isoFor(0))).toBe("Today");
    expect(dayLabel(isoFor(1))).toBe("Tomorrow");
    expect(dayLabel(isoFor(-1))).toBe("Yesterday");
  });

  it("falls back to a date for anything further out", () => {
    expect(dayLabel(isoFor(5))).toMatch(/^[A-Z][a-z]{2}, \d{1,2} [A-Z][a-z]{2}$/);
  });

  it("can be asked for an absolute label even for today", () => {
    expect(dayLabel(isoFor(0), { relative: false })).not.toBe("Today");
  });

  it("accepts a full timestamp, not just a date", () => {
    expect(dayLabel(`${isoFor(0)}T17:30:00`)).toBe("Today");
  });
});

describe("slotPeriod", () => {
  it.each([
    ["2026-11-07T06:00:00", "Morning"],
    ["2026-11-07T11:59:00", "Morning"],
    ["2026-11-07T12:00:00", "Afternoon"], // boundary: noon is afternoon
    ["2026-11-07T16:59:00", "Afternoon"],
    ["2026-11-07T17:00:00", "Evening"], // boundary: 5pm is evening
    ["2026-11-07T21:30:00", "Evening"],
  ])("groups %s into %s", (iso, expected) => {
    expect(slotPeriod(iso)).toBe(expected);
  });
});

describe("rupees", () => {
  it("formats with Indian digit grouping", () => {
    // en-IN groups as 1,00,000 rather than 100,000 — a doctor seeing "100,000"
    // for a ₹1 lakh figure would read it as wrong.
    expect(rupees(100000)).toBe("₹1,00,000");
    expect(rupees(500)).toBe("₹500");
    expect(rupees(1500)).toBe("₹1,500");
  });

  it("distinguishes a free consult from an unknown fee", () => {
    expect(rupees(0)).toBe("₹0");
    expect(rupees(null)).toBe("—");
    expect(rupees(undefined)).toBe("—");
  });
});

describe("minutesUntil", () => {
  const now = new Date(2026, 10, 7, 17, 0, 0);

  it("counts forward and backward from a fixed now", () => {
    expect(minutesUntil("2026-11-07T17:30:00", now)).toBe(30);
    expect(minutesUntil("2026-11-07T16:30:00", now)).toBe(-30);
    expect(minutesUntil("2026-11-07T17:00:00", now)).toBe(0);
  });

  it("returns null rather than NaN with no time", () => {
    expect(minutesUntil(null, now)).toBeNull();
  });
});

describe("initials", () => {
  it("drops the honorific so an avatar reads KR, not DK", () => {
    expect(initials("Dr. Kavya Rao")).toBe("KR");
    expect(initials("Dr Kavya Rao")).toBe("KR");
    expect(initials("dr. kavya rao")).toBe("KR");
  });

  it("handles one-word and three-word names", () => {
    expect(initials("Asha")).toBe("A");
    expect(initials("Asha Devi Rao")).toBe("AD"); // capped at two
  });
});

describe("whenLabel and shortDay", () => {
  it("joins the day and the time", () => {
    expect(whenLabel("2026-11-07T17:30:00")).toContain("5:30 PM");
    expect(whenLabel("2026-11-07T17:30:00")).toContain("·");
  });

  it("shows a dash with no time", () => {
    expect(whenLabel(null)).toBe("—");
  });

  it("splits a date into its display parts", () => {
    expect(shortDay("2026-11-07")).toEqual({ dow: "Sat", date: 7, month: "Nov" });
  });
});

describe("todayIso", () => {
  it("is a zero-padded local date, which is what the slot API expects", () => {
    expect(todayIso()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(dayLabel(todayIso())).toBe("Today");
  });
});
