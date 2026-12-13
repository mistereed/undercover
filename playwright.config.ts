import { defineConfig } from "@playwright/test";

// The end-to-end tests run on their own database and ports, seeded fresh,
// so they never touch the data or the servers of `npm run dev`. A stand-in
// for the agent's service on port 8003 records what the backend tells it.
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
      command:
        "uv run -m backend.seed && uv run -m uvicorn backend.main:app --port 8001",
      url: "http://127.0.0.1:8001/api/health",
      env: {
        UNDERCOVER_DB: "e2e/undercover-e2e.db",
        UNDERCOVER_AGENT: "http://127.0.0.1:8003",
      },
      reuseExistingServer: false,
    },
    {
      command: "npx vite dashboard --port 5174 --strictPort",
      url: "http://localhost:5174",
      env: { BACKEND_PORT: "8001" },
      reuseExistingServer: false,
    },
  ],
});
