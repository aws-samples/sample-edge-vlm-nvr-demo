# Vision Demo — Dashboard

Vite + React 19 + TypeScript SPA. Ships as static files behind CloudFront.

## Views

- **Cameras** (`default`) — KVS stream grid with HLS live preview (Featured + Tiles).
- **Scenarios** — Multi-camera live analytics showcase.
  - LiveA: Zone dwell timers + 10s staff-attention rule
  - LiveB: Conversion funnel + foot-traffic heatmap
  - LiveC: Real-time object watch + item tracking alerts

Bottom of Scenarios: `EventTimeline` — merged rolling ticks across all event types.

## Environment

Create `.env.local` (or inject during CI). See `.env.example`:

```
VITE_AWS_REGION=ap-northeast-2
VITE_COGNITO_IDENTITY_POOL_ID=<cdk:IdentityPoolId>
VITE_IOT_ENDPOINT=<cdk:IotEndpoint>
VITE_API_BASE_URL=<cdk:ApiBaseUrl>
VITE_MQTT_MODE=live           # or `mock` for offline dev
VITE_DEFAULT_CAMERA_ID=demo-nvr-test-01
VITE_PRERECORDED_MP4=<cdk:PrerecordedMp4Url>   # CloudFront /assets/*
```

When `VITE_MQTT_MODE=mock` (default) the UI renders a fully scripted
event stream — useful without AWS creds.

## Scripts

```bash
npm install
npm run dev      # http://localhost:5173
npm run build    # static bundle → dist/
npm run preview  # serve dist/
```

## Deploying the static bundle

```bash
npm run build
aws s3 sync dist/ s3://<DashboardBucketName> --delete
aws cloudfront create-invalidation \
    --distribution-id <DistributionId> --paths '/*'
```

## Mock MQTT

`src/mqtt/mockClient.ts` emits one event every ~1.2s across:
- `demo/nvr/<camera>/event` (zone_dwell)
- `demo/alert/line_crossing`
