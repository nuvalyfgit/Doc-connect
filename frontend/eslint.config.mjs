// ESLint configuration (task P1-08).
//
// `npm run lint` was in package.json with no config at all, so it failed. The flat
// config format is used because ESLint 9 defaults to it; FlatCompat is the bridge
// Next.js documents for consuming its own (still eslintrc-style) shareable configs.

import { dirname } from "path";
import { fileURLToPath } from "url";
import { FlatCompat } from "@eslint/eslintrc";

const compat = new FlatCompat({
  baseDirectory: dirname(fileURLToPath(import.meta.url)),
});

export default [
  {
    ignores: [
      ".next/**",
      ".next-*/**",
      "out/**",
      "node_modules/**",
      "next-env.d.ts",
      "public/**",
    ],
  },

  // core-web-vitals adds the performance and accessibility rules that actually matter
  // on a mid-range Android phone over mobile data, which is the primary device here.
  ...compat.extends("next/core-web-vitals", "next/typescript"),

  {
    rules: {
      // An unused variable is usually a leftover from a refactor. Leading underscore
      // is the escape hatch for a deliberately ignored binding.
      "@typescript-eslint/no-unused-vars": [
        "error",
        { argsIgnorePattern: "^_", varsIgnorePattern: "^_", caughtErrorsIgnorePattern: "^_" },
      ],

      // `any` defeats the point of the typed API client in src/lib/api.ts, but warn
      // rather than error: failing the build over it would block unrelated work.
      "@typescript-eslint/no-explicit-any": "warn",

      // console.log in a patient-facing bundle can leak whatever object was handy,
      // which here means appointment and prescription data. warn/error stay allowed —
      // the error boundaries use them deliberately.
      "no-console": ["warn", { allow: ["warn", "error"] }],
    },
  },

  {
    // Config files are meant to default-export a literal; naming it adds nothing.
    files: ["*.config.mjs", "*.config.ts"],
    rules: { "import/no-anonymous-default-export": "off" },
  },

  {
    // These render a doctor's photo from a short-lived signed URL (15 minutes). The
    // next/image optimiser would fetch and cache it server-side, which both breaks on
    // expiry and copies a private document into a cache we did not intend.
    files: ["src/app/admin/**", "src/app/confirm/**"],
    rules: { "@next/next/no-img-element": "off" },
  },

  {
    // The clinic TV and poster screens render on hardware we do not control, where a
    // remote image optimiser is a liability rather than a saving.
    files: ["src/app/tv/**", "src/app/poster/**"],
    rules: { "@next/next/no-img-element": "off" },
  },
];
