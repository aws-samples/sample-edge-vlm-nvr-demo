import { useZoneCalibrate } from "../../store/useZoneCalibrate";

const COLOR = {
  zone_aware:    "rgba(34,211,238,0.8)",
  zone_approach: "rgba(245,158,11,0.8)",
  zone_engage:   "rgba(16,185,129,0.8)",
} as const;

export function ZoneSuggestOverlay() {
  const zones = useZoneCalibrate((s) => s.suggestedZones);
  const linePass = useZoneCalibrate((s) => s.suggestedLinePass);
  if (!zones) return null;
  const items = [
    { id: "zone_aware",    poly: zones.zone_aware.polygon },
    { id: "zone_approach", poly: zones.zone_approach.polygon },
    { id: "zone_engage",   poly: zones.zone_engage.polygon },
  ] as const;
  return (
    <svg className="absolute inset-0 w-full h-full pointer-events-none"
         viewBox="0 0 1 1" preserveAspectRatio="none">
      {items.map((z) => (
        <polygon key={z.id}
                 points={z.poly.map((p) => p.join(",")).join(" ")}
                 fill="none" stroke={COLOR[z.id]} strokeWidth={0.005} />
      ))}
      {linePass && linePass.direction === "horizontal" && (
        <line x1="0" y1={linePass.y} x2="1" y2={linePass.y}
              stroke="rgba(255,255,255,0.6)"
              strokeDasharray="0.02 0.01" strokeWidth={0.003} />
      )}
    </svg>
  );
}
