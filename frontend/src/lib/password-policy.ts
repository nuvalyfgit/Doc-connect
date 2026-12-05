/**
 * The password rule as the backend states it (GET /api/auth/{portal}/password-policy,
 * from backend/app/services/passwords.py). Nothing here hard-codes the numbers: the
 * sign-up hint once said 8 while the rule said 10 (product review 2.3).
 */
export type PasswordPolicy = { min_length: number; passphrase_length: number; classes_required: number };

export function characterClasses(pw: string): number {
  return [/[a-z]/, /[A-Z]/, /[0-9]/, /[^a-zA-Z0-9]/].filter((r) => r.test(pw)).length;
}

/** The live checklist under the sign-up password field. The server still decides. */
export function passwordChecks(pw: string, p: PasswordPolicy): { label: string; ok: boolean }[] {
  return [
    { label: `At least ${p.min_length} characters`, ok: pw.length >= p.min_length },
    {
      label: `A mix of three: lowercase, uppercase, numbers, symbols (or ${p.passphrase_length}+ characters)`,
      ok: pw.length >= p.passphrase_length || characterClasses(pw) >= p.classes_required,
    },
  ];
}
