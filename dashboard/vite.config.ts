import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { nodePolyfills } from "vite-plugin-node-polyfills";
import { execSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const pkg = JSON.parse(
  readFileSync(resolve(__dirname, "package.json"), "utf-8"),
);

let gitSha = "dev";
try {
  gitSha = execSync("git rev-parse --short=7 HEAD", { encoding: "utf-8" }).trim();
} catch {
  /* not a git repo — keep "dev" */
}

export default defineConfig({
  plugins: [
    react(),
    // aws-iot-device-sdk-v2 relies on Node builtins (events, buffer, util,
    // stream) via its mqtt-packet dependency. Vite's browser build does
    // not polyfill these by default, which surfaced in prod as
    //   parser.js:7 Uncaught TypeError: Class extends value #<Object>
    //   is not a constructor or null
    // and blocked MQTT from ever connecting. Only the specific builtins
    // the sdk pulls in are enabled to keep the bundle slim.
    nodePolyfills({
      include: ["events", "buffer", "util", "stream", "process"],
      globals: { Buffer: true, process: true, global: true },
    }),
  ],
  server: {
    port: 5173,
    host: true,
  },
  build: {
    outDir: "dist",
    target: "es2022",
    sourcemap: true,
  },
  resolve: {
    // `@aws-sdk/credential-providers`'s ESM index re-exports Node-only
    // providers (fromIni / fromTokenFile / fromInstanceMetadata / login / IMDS)
    // which transitively import `node:http` and `@smithy/credential-provider-imds`.
    // Rollup follows those even though the dashboard only ever calls
    // fromCognitoIdentityPool / fromWebToken, and the build fails. The shim
    // re-exports just those two from their isolated subpackages.
    alias: [
      {
        find: /^@aws-sdk\/credential-providers$/,
        replacement: resolve(__dirname, "src/shims/aws-credential-providers.ts"),
      },
    ],
  },
  define: {
    global: "globalThis",
    __APP_VERSION__: JSON.stringify(pkg.version),
    __GIT_SHA__: JSON.stringify(gitSha),
    __BUILD_TIME__: JSON.stringify(new Date().toISOString()),
  },
});
