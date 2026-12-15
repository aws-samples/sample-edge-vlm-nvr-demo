import { useState } from "react";
import { useMqttClient } from "../../store/useMqttClient";

const COOLDOWN_MS = 10_000;

/**
 * Test-only button that asks wine.select to fabricate a wine_moved cycle on
 * the recorded camera. wine.select itself assigns the cycle_id, so the dashboard
 * only sends the minimum payload (`wine_count`).
 *
 * Topic: demo/wine/booth-bar-recorded/trigger
 * Payload: { wine_count: 2 }
 */
export function BoothTestTriggerButton() {
  const client = useMqttClient((s) => s.client);
  const [busy, setBusy] = useState(false);
  const [lastAt, setLastAt] = useState(0);

  const onClick = async () => {
    if (!client || busy) return;
    const now = Date.now();
    if (now - lastAt < COOLDOWN_MS) return;
    setBusy(true);
    try {
      await client.publish("demo/wine/booth-bar-recorded/trigger", {
        wine_count: 2,
      });
      setLastAt(Date.now());
    } finally {
      setBusy(false);
    }
  };

  const disabled = !client || busy;
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      className={`px-3 py-1 rounded font-display text-[10px] font-black uppercase tracking-widest transition-colors ${
        disabled
          ? "bg-slate-800 text-slate-600 cursor-not-allowed"
          : "bg-panel-accent text-panel-bg hover:brightness-110"
      }`}
    >
      {busy ? "발사 중…" : "🍷 와인 시나리오 트리거"}
    </button>
  );
}
