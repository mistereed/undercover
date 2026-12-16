import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// `npm run dev` reads .env from the repo root. The unit tests (mode "test") and the
// end-to-end tests (mode "e2e") set their own values and never read it.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  envDir: ["test", "e2e"].includes(mode) ? false : "..",
  server: {
    proxy: {
      "/api": `http://127.0.0.1:${process.env.BACKEND_PORT ?? "8000"}`,
    },
  },
  test: {
    environment: "jsdom",
    env: {
      VITE_SUPABASE_URL: "http://supabase.test",
      VITE_SUPABASE_PUBLISHABLE_KEY: "test-key",
    },
    setupFiles: ["src/testSetup.ts"],
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx", "src/testSetup.ts"],
      thresholds: { statements: 80 },
    },
  },
}));
