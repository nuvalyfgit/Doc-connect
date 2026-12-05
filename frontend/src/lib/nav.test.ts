import { describe, expect, it } from "vitest";
import { activeNav, safeNext, withNext } from "./nav";

describe("activeNav (review 2.2)", () => {
  it("browsing in-clinic or any doctors is Find doctors, not Video consult", () => {
    expect(activeNav("/doctors", null)).toBe("/doctors");
    expect(activeNav("/doctors", "in_clinic")).toBe("/doctors");
  });
  it("the video filter is Video consult", () => {
    expect(activeNav("/doctors", "video")).toBe("/doctors?mode=video");
  });
  it("an appointment page is My visits", () => {
    expect(activeNav("/appointments", null)).toBe("/appointments");
    expect(activeNav("/appointments/12", null)).toBe("/appointments");
  });
  it("the family page is Family", () => {
    expect(activeNav("/family", null)).toBe("/family");
  });
  it("anything else highlights nothing", () => {
    expect(activeNav("/", null)).toBeNull();
    expect(activeNav("/dr/kavya-rao", null)).toBeNull();
    expect(activeNav("/appointmentsX", null)).toBeNull();
  });
});


describe("safeNext / withNext (review 2.8)", () => {
  it("keeps a path on this site, query and all", () => {
    expect(safeNext("/doctors/3?practice=4&slot=2026-12-06T10:00:00")).toBe("/doctors/3?practice=4&slot=2026-12-06T10:00:00");
  });
  it("refuses other sites and anything that is not a path", () => {
    for (const bad of ["//evil.example", "/\\evil.example", "https://evil.example", "javascript:alert(1)", "", null, undefined]) {
      expect(safeNext(bad)).toBeNull();
    }
  });
  it("adds next only when there is a safe one", () => {
    expect(withNext("/signup", "/dr/kavya-rao")).toBe("/signup?next=%2Fdr%2Fkavya-rao");
    expect(withNext("/signup", "//evil.example")).toBe("/signup");
    expect(withNext("/signup", null)).toBe("/signup");
  });
});
