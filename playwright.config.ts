import { defineConfig } from "@playwright/test";

// The end-to-end tests run on their own database and ports, seeded fresh,
// so they never touch the data or the servers of `npm run dev`. A stand-in
// for the agent's service on port 8003 records what the backend tells it, and a
// stand-in for Supabase Auth on port 8004 signs the handlers in. One for the judge
// on port 8005 grades the evaluations.
const SUPABASE = "http://127.0.0.1:8004";
const JUDGE = "http://127.0.0.1:8005";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/test-results",
  reporter: "list",
  use: { baseURL: "http://localhost:5174" },
  webServer: [
    {
      command: "node e2e/agent-stand-in.ts",
      url: "http://127.0.0.1:8003/calls",
      reuseExistingServer: false,
    },
    {
      command: "node e2e/auth-stand-in.ts",
      url: `${SUPABASE}/auth/v1/.well-known/jwks.json`,
      reuseExistingServer: false,
    },
    {
      command: "node e2e/judge-stand-in.ts",
      url: JUDGE,
      reuseExistingServer: false,
    },
    {
      command:
        "uv run -m backend.seed && uv run -m uvicorn backend.main:app --port 8001",
      url: "http://127.0.0.1:8001/api/health",
      env: {
        UNDERCOVER_DB: "e2e/undercover-e2e.db",
        UNDERCOVER_AGENT: "http://127.0.0.1:8003",
        VITE_SUPABASE_URL: SUPABASE,
        OPENROUTER_URL: JUDGE,
        OPENROUTER_API_KEY: "e2e",
        MODEL_NAME: "",
      },
      reuseExistingServer: false,
    },
    {
      command: "npx vite dashboard --mode e2e --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: {
        BACKEND_PORT: "8001",
        VITE_SUPABASE_URL: SUPABASE,
        VITE_SUPABASE_PUBLISHABLE_KEY: "e2e",
      },
      reuseExistingServer: false,
    },
  ],
});
