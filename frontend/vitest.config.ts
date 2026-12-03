// Vitest configuration (task P1-09). There were no frontend tests at all.
import { fileURLToPath } from "url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    // Mirrors the "@/*" path alias in tsconfig.json.
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  // tsconfig.json says "jsx": "preserve" because Next.js compiles JSX itself. Tests have
  // no Next.js, so compile it here, for component tests such as auth-form.test.tsx.
  oxc: { jsx: { runtime: "automatic" } },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    // A test that hangs should fail, not stall CI.
    testTimeout: 10_000,
    coverage: {
      provider: "v8",
      include: ["src/lib/**"],
      reporter: ["text-summary"],
    },
  },
});
