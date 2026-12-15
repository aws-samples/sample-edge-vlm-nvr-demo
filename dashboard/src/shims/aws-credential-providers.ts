// Browser-safe shim for `@aws-sdk/credential-providers`.
//
// The meta package's ESM index re-exports Node-only providers
// (fromIni / fromTokenFile / fromInstanceMetadata / fromLoginCredentials / ...)
// which transitively pull in `node:http`, `node:fs`, and the
// `@smithy/credential-provider-imds` package — none of which are browser-safe.
// Vite's prod build trips on the `request` import from "node:http" inside
// `@smithy/credential-provider-imds` even though that path is never reachable
// from our two callsites. The dashboard only ever needs the Cognito / STS
// providers, so we re-export them from their isolated subpackages and alias
// the meta package to this shim in vite.config.ts.
export { fromCognitoIdentityPool } from "@aws-sdk/credential-provider-cognito-identity";
export { fromWebToken } from "@aws-sdk/credential-provider-web-identity";
