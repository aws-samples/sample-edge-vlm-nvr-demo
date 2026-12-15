/**
 * Customer/Staff facing detail panel for a recognised wine SKU.
 * Single source of truth: cloud/lambdas/booth_wine_agent/prompts.py:WINE_CATALOG
 * → arrives on guide_card / staff_notification as `picked_wine_meta`.
 *
 * Two visual variants:
 *  - "staff"    : compact, action-oriented (마리아주 → 응대 키워드, 가격대)
 *  - "customer" : storytelling (산지/맛 프로필/추천 페어링/가격), used in
 *                  BoothEventModal so 관람객이 와인 상세를 볼 수 있음.
 */
import { useMemo } from "react";
import type { WineCatalogEntry } from "../../types/booth";

type Variant = "staff" | "customer";

const SEAL_DOT: Record<string, string> = {
  검은색: "bg-slate-900 ring-1 ring-slate-300",
  청록색: "bg-teal-400",
  빨강색: "bg-rose-500",
  금색: "bg-amber-300",
};

export function WineDetailPanel({
  meta,
  variant,
}: {
  meta: WineCatalogEntry;
  variant: Variant;
}) {
  const dot = useMemo(
    () => SEAL_DOT[meta.seal_color] ?? "bg-slate-400",
    [meta.seal_color],
  );
  const priceLabel = meta.price_low_krw
    ? `${(meta.price_low_krw / 1000).toLocaleString()}천원~`
    : null;

  return (
    <section
      data-testid="wine-detail-panel"
      data-variant={variant}
      className={
        "rounded-lg border bg-slate-950/40 " +
        (variant === "customer"
          ? "border-fuchsia-400/30 p-4"
          : "border-slate-700/60 p-3")
      }
    >
      {/* ── Header: name + sku + seal dot ── */}
      <header className="flex items-start gap-3">
        <span
          className={`mt-1 shrink-0 w-3 h-3 rounded-full ${dot}`}
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <div
            className={
              "font-display text-white leading-tight " +
              (variant === "customer" ? "text-base" : "text-sm")
            }
          >
            {meta.name_ko ?? meta.name}
          </div>
          <div className="font-mono text-[10.5px] text-slate-400 truncate">
            SKU {meta.code}
            {meta.region ? ` · ${meta.region}` : ""}
          </div>
        </div>
        {priceLabel && (
          <div
            className={
              "shrink-0 text-right font-mono leading-tight " +
              (variant === "customer"
                ? "text-amber-300"
                : "text-slate-300 text-[11px]")
            }
          >
            <div className={variant === "customer" ? "text-base" : "text-[12px]"}>
              {priceLabel}
            </div>
            <div className="text-[9.5px] text-slate-500">최저가</div>
          </div>
        )}
      </header>

      {/* ── Tasting notes (one short paragraph) ── */}
      {meta.tasting_notes && (
        <p
          className={
            "mt-3 leading-relaxed " +
            (variant === "customer"
              ? "text-[12.5px] text-slate-200"
              : "text-[11.5px] text-slate-300")
          }
        >
          {meta.tasting_notes}
        </p>
      )}

      {/* ── Sensory axes (5 small bars) — customer only ── */}
      {variant === "customer" && (
        <SensoryBars meta={meta} />
      )}

      {/* ── Pairings — both variants but compact for staff ── */}
      {meta.pairings && meta.pairings.length > 0 && (
        <div className="mt-3">
          <div
            className={
              "font-display text-[10px] uppercase tracking-widest mb-1.5 " +
              (variant === "customer" ? "text-fuchsia-300/80" : "text-amber-300/80")
            }
          >
            마리아주
          </div>
          <div className="flex flex-wrap gap-1.5">
            {meta.pairings.slice(0, variant === "customer" ? 6 : 4).map((p) => (
              <span
                key={p}
                className={
                  "rounded font-mono text-[10.5px] " +
                  (variant === "customer"
                    ? "px-2 py-0.5 bg-fuchsia-500/15 border border-fuchsia-400/30 text-fuchsia-100"
                    : "px-2 py-0.5 bg-slate-900/60 border border-slate-700/60 text-slate-200")
                }
              >
                {p}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* ── Customer-only extras: varietal, abv, serving, awards ── */}
      {variant === "customer" && (
        <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-1.5 text-[11px]">
          {meta.varietal && (
            <Row label="포도 품종" value={meta.varietal.join(" · ")} />
          )}
          {meta.vintage_year && (
            <Row label="빈티지" value={`${meta.vintage_year}년`} />
          )}
          {meta.abv != null && <Row label="알코올" value={`${meta.abv}%`} />}
          {meta.serving_temp_c && (
            <Row label="추천 온도" value={`${meta.serving_temp_c}°C`} />
          )}
          {meta.decant_minutes != null && meta.decant_minutes > 0 && (
            <Row label="디캔팅" value={`${meta.decant_minutes}분`} />
          )}
        </dl>
      )}

      {variant === "customer" && meta.awards && meta.awards.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {meta.awards.map((a) => (
            <span
              key={a}
              className="rounded px-2 py-0.5 font-mono text-[10px] text-amber-200 bg-amber-500/10 border border-amber-400/30"
            >
              ★ {a}
            </span>
          ))}
        </div>
      )}
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <>
      <dt className="text-slate-500 font-mono text-[10px] uppercase tracking-widest">
        {label}
      </dt>
      <dd className="text-slate-200">{value}</dd>
    </>
  );
}

function SensoryBars({ meta }: { meta: WineCatalogEntry }) {
  const axes: Array<[string, number | undefined]> = [
    ["바디",   meta.body],
    ["당도",   meta.sweetness],
    ["산미",   meta.acidity],
    ["탄닌",   meta.tannin],
    ["오크",   meta.oak],
  ];
  const visible = axes.filter(([, v]) => typeof v === "number") as [
    string,
    number,
  ][];
  if (visible.length === 0) return null;

  return (
    <div className="mt-3 grid grid-cols-5 gap-2">
      {visible.map(([name, value]) => (
        <div key={name} className="flex flex-col items-center gap-1">
          <div className="flex gap-0.5" aria-label={`${name} ${value}/5`}>
            {[1, 2, 3, 4, 5].map((tick) => (
              <span
                key={tick}
                className={
                  "w-[6px] h-2.5 rounded-sm " +
                  (tick <= value
                    ? "bg-gradient-to-t from-fuchsia-500 to-violet-300"
                    : "bg-slate-700/60")
                }
              />
            ))}
          </div>
          <div className="text-[10px] text-slate-400 font-mono">{name}</div>
        </div>
      ))}
    </div>
  );
}
