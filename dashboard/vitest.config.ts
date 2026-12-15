import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "node",
    environmentMatchGlobs: [
      ["src/hooks/**/*.test.ts", "jsdom"],
      ["src/components/**/*.test.tsx", "jsdom"],
      ["src/webrtc/**/*.test.ts", "jsdom"],
      ["src/pages/**/*.test.tsx", "jsdom"],
      ["src/providers/**/*.test.tsx", "jsdom"],
    ],
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
