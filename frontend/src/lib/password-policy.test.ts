import { describe, expect, it } from "vitest";
import { characterClasses, passwordChecks } from "./password-policy";

const PATIENT = { min_length: 10, passphrase_length: 16, classes_required: 3 };

describe("passwordChecks (review 2.3)", () => {
  it("names the real minimum, from the policy", () => {
    expect(passwordChecks("", PATIENT)[0].label).toBe("At least 10 characters");
    expect(passwordChecks("", { ...PATIENT, min_length: 12 })[0].label).toBe("At least 12 characters");
  });
  it("a 9-character password fails the length check (the reported mismatch)", () => {
    expect(passwordChecks("Abcdefg1!", PATIENT)[0].ok).toBe(false);
    expect(passwordChecks("Abcdefgh1!", PATIENT)[0].ok).toBe(true);
  });
  it("needs three kinds of character below the passphrase length", () => {
    expect(passwordChecks("abcdefghij", PATIENT)[1].ok).toBe(false);
    expect(passwordChecks("abcdefghi1A", PATIENT)[1].ok).toBe(true);
    expect(passwordChecks("correct horse battery", PATIENT)[1].ok).toBe(true);
  });
  it("counts character classes", () => {
    expect(characterClasses("aA1!")).toBe(4);
    expect(characterClasses("abc")).toBe(1);
  });
});
