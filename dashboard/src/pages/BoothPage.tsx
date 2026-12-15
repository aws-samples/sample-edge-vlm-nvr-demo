import { useEffect } from "react";
import { useShallow } from "zustand/react/shallow";
import { useBoothStore } from "../store/useBoothStore";
import { useBoothToastStore } from "../store/useBoothToastStore";
import { useActiveContextStore } from "../store/useActiveContextStore";
import { thingFromEnv } from "../env/topology";

export function BoothPage({ env }: { env: "live" | "recorded" }) {
  const setBoothEnv = useBoothStore((s) => s.setBoothEnv);
  const clear = useBoothStore((s) => s.clear);
  // This selector derives a NEW array (Object.values→filter→sort→slice) on
  // every call. Without useShallow, useSyncExternalStore sees a fresh snapshot
  // reference each render → "getSnapshot should be cached" → infinite loop.
  const cycles = useBoothToastStore(
    useShallow((s) =>
      Object.values(s.cycles)
        .filter((c) => c.env === env)
        .sort((a, b) => b.openedAt - a.openedAt)
        .slice(0, 16),
    ),
  );
  const openModal = useBoothToastStore((s) => s.openModal);
  const thing = thingFromEnv(env);

  useEffect(() => {
    clear();
    setBoothEnv(env);
    return () => setBoothEnv(null);
  }, [env, setBoothEnv, clear]);

  useEffect(() => {
    useActiveContextStore.getState().set({ thing, role: "booth" });
    return () => useActiveContextStore.getState().clear();
  }, [thing]);

  return (
    <div className="h-full overflow-auto p-6 space-y-6">
      <div className="rounded border border-slate-700 bg-slate-900/40 p-5">
        <div className="font-display text-base font-black text-white mb-2">
          🍷 Booth 데모
        </div>
        <p className="text-sm text-slate-300">
          Booth 이벤트는 우측 상단의 토스트 알림으로 표시됩니다. 분석이 끝난 cycle은
          토스트를 클릭해 모달로 열어볼 수 있습니다. 이 페이지는 디버그 / 직접
          URL 접근용입니다.
        </p>
      </div>
      <div>
        <div className="font-display text-xs font-black text-panel-accent uppercase tracking-widest mb-2">
          최근 cycle ({env === "live" ? "LIVE" : "REC"})
        </div>
        {cycles.length === 0 ? (
          <div className="text-xs text-slate-500 font-mono">— 아직 수신된 cycle 없음 —</div>
        ) : (
          <ul className="space-y-2">
            {cycles.map((c) => (
              <li
                key={c.cycle_id}
                className="rounded border border-slate-800 bg-slate-900/30 p-3 flex items-baseline gap-3"
              >
                <span className="font-mono text-[11px] text-slate-500 tabular-nums">
                  {new Date(c.openedAt).toLocaleTimeString("ko-KR")}
                </span>
                <span className="font-mono text-[11px] text-slate-300">
                  {c.cycle_id.slice(-10)}
                </span>
                <span className="ml-2 px-2 py-0.5 rounded bg-slate-800 text-[10px] font-display uppercase tracking-widest text-slate-300">
                  {c.state}
                </span>
                {c.guide_card ? (
                  <span className="text-xs text-slate-300 truncate flex-1">
                    {c.guide_card.action}
                  </span>
                ) : (
                  <span className="text-xs text-slate-500 italic flex-1">대기 중</span>
                )}
                {c.guide_card ? (
                  <button
                    onClick={() => openModal(c.cycle_id)}
                    className="ml-auto px-2 py-0.5 rounded bg-panel-accent text-panel-bg font-display text-[10px] font-black uppercase tracking-widest"
                  >
                    열기
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
