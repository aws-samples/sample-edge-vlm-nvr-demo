import type { MqttClientLike, MqttMessageHandler } from "./client";

// Scripted MQTT emulator for offline UI development.
// Simulates zone dwell growth and line counters.
export function createMockMqttClient(): MqttClientLike {
  const messageHandlers: MqttMessageHandler[] = [];
  const statusHandlers: Array<(s: "connecting" | "connected" | "disconnected") => void> = [];
  let status: "connecting" | "connected" | "disconnected" = "connecting";
  let timer: ReturnType<typeof setInterval> | undefined;

  const setStatus = (s: typeof status) => {
    status = s;
    for (const h of statusHandlers) h(s);
  };
  const emit = (topic: string, payload: unknown) => {
    for (const h of messageHandlers) h(topic, payload);
  };

  const startScript = () => {
    if (timer) return;
    const camera = "demo-booth-bar-live";
    const zones = [
      { zone: "entrance", base: 4 },
      { zone: "shelf-A", base: 9 },
      { zone: "checkout", base: 6 },
    ];
    let tick = 0;
    let totalIn = 42;
    let totalOut = 27;

    timer = setInterval(() => {
      tick += 1;
      const now = new Date().toISOString();

      // every 1.2s: rotate a zone dwell update
      const z = zones[tick % zones.length];
      const dwell = z.base + (tick % 12);
      emit(`demo/nvr/${camera}/event`, {
        camera_id: camera,
        event_type: "zone_dwell",
        captured_at: now,
        metadata: {
          zone: z.zone,
          dwell_seconds: dwell,
          person_count: (tick % 3) + 1,
          threshold_seconds: 10,
        },
      });

      // every 3 ticks: line crossing alert (as dashboard_push would emit)
      if (tick % 3 === 0) {
        const isIn = tick % 2 === 0;
        if (isIn) totalIn += 1 + (tick % 2);
        else totalOut += 1;
        emit("demo/alert/line_crossing", {
          alert_type: "line_crossing",
          camera_id: camera,
          timestamp: now,
          analysis_result: JSON.stringify({
            line_id: "entrance-line",
            direction: isIn ? "in" : "out",
            count: isIn ? totalIn : totalOut,
          }),
        });
      }

      // (Vehicle line_crossing mock emitter removed 2026-05-04: the street test
      // footage contains almost no vehicles, so fabricating vehicle crossings
      // misled demo viewers into thinking the counter was real.)

      // every tick: publish a /result payload with mixed person+vehicle bboxes
      // on the street camera so heatmap + vehicle_counts visualise in mock mode.
      const streetCamera = "demo-street-live";
      emit(`demo/nvr/${streetCamera}/result`, {
        camera_id: streetCamera,
        captured_at: now,
        counts: { person: 2, car: 1 },
        vehicle_counts: { car: 1 },
        vehicle_total: 1,
        detections: [
          { label: "person", confidence: 0.8,
            bbox: [100 + (tick % 400), 80, 200 + (tick % 400), 480] },
          { label: "person", confidence: 0.7,
            bbox: [300, 100 + (tick % 300), 400, 500] },
          { label: "car", confidence: 0.85,
            bbox: [400 + ((tick * 7) % 200), 260, 560 + ((tick * 7) % 200), 420] },
        ],
      });

      // wine.select + booth_wine_agent 5-step mock
      // every 30 ticks (~36s), alternate between:
      //   • full flow         — still_engaged=true,  5 timeline events, guide+staff
      //   • low engagement    — still_engaged=false, 3 timeline events, no guide/staff
      if (tick % 30 === 0) {
        const cycleN = Math.floor(tick / 30);
        const fullFlow = cycleN % 2 === 0; // alternates
        const cycleId = `${Math.floor(Date.now() / 1000)}-mock${cycleN
          .toString(16)
          .padStart(4, "0")}`;
        const detectedAtIso = new Date().toISOString();

        // 1. wine.select — detect event
        emit("demo/wine/booth-bar-recorded/event", {
          cycle_id: cycleId,
          camera_id: "booth-bar-recorded",
          detected_at: detectedAtIso,
          wine_count: 2,
          move_details: [
            {
              prev_center: [120, 200],
              curr_center: [155, 210],
              distance_px: 36,
            },
          ],
        });

        // 2. wine.select — 5 heartbeats at +1..+5s
        // For full flow: most ticks moved; for low: only the first tick moved.
        for (let h = 1; h <= 5; h += 1) {
          const moved = fullFlow ? h <= 4 : h === 1;
          setTimeout(() => {
            emit("demo/wine/booth-bar-recorded/heartbeat", {
              cycle_id: cycleId,
              tick: h,
              moved_in_last_1s: moved,
              total_moves_in_window: fullFlow
                ? Math.min(h, 4)
                : (moved ? 1 : 0),
            });
          }, h * 1000);
        }

        // 3. agent_timeline — Lambda emits at T+5s (after heartbeat window)
        const baseTimelineDelayMs = 5_200;
        if (fullFlow) {
          const events: Array<{
            tool: "detect" | "observe" | "fetch_clip" | "analyze" | "notify";
            at_ms: number;
            result: Record<string, unknown>;
          }> = [
            { tool: "detect",     at_ms:    0,
              result: { cycle_id: cycleId } },
            { tool: "observe",    at_ms:  150,
              result: { still_engaged: true, ticks_with_motion: 4 } },
            { tool: "fetch_clip", at_ms: 1100,
              result: { duration_s: 10, size_bytes: 4_823_104 } },
            { tool: "analyze",    at_ms: 6500,
              result: { urgency: "medium", confidence: 0.84 } },
            { tool: "notify",     at_ms: 7400,
              result: { published: true, staff: true } },
          ];
          for (let i = 1; i <= events.length; i += 1) {
            setTimeout(() => {
              emit("demo/recorded/booth/agent_timeline", {
                events: events.slice(0, i),
              });
            }, baseTimelineDelayMs + 250 * i);
          }

          // 4. guide_card after the analyze step
          setTimeout(() => {
            emit("demo/recorded/booth/guide_card", {
              display_id: `wine-${cycleN}`,
              captured_at: new Date().toISOString(),
              situation: "고객이 두 와인을 비교 중",
              behavior: "약 12초간 들었다 놨다 망설임",
              estimate: "결정 도움 필요",
              action: "와인 담당 직원 안내 권장",
              urgency: "medium",
              confidence: 0.84,
              fallback: false,
            });
          }, baseTimelineDelayMs + 250 * (events.length + 1));

          // 5. staff_notification (urgency=medium → published)
          setTimeout(() => {
            emit("demo/recorded/booth/staff_notification", {
              alert_id: `staff-${cycleN}`,
              captured_at: new Date().toISOString(),
              location: "와인 코너 (BarCam)",
              summary: "결정 도움 필요 (약 12초간 들었다 놨다 망설임)",
              ai_recommendation: "두 와인의 차이를 안내하면 도움될 수 있습니다.",
              urgency: "medium",
              actions_offered: ["respond_now", "snooze", "ignore"],
            });
          }, baseTimelineDelayMs + 250 * (events.length + 2));
        } else {
          // low engagement — 3-step timeline, no guide_card / staff_notification
          const events: Array<{
            tool: "detect" | "observe" | "notify";
            at_ms: number;
            result: Record<string, unknown>;
          }> = [
            { tool: "detect",  at_ms:   0,
              result: { cycle_id: cycleId } },
            { tool: "observe", at_ms: 150,
              result: { still_engaged: false, ticks_with_motion: 1 } },
            { tool: "notify",  at_ms: 200,
              result: { status: "low_engagement" } },
          ];
          for (let i = 1; i <= events.length; i += 1) {
            setTimeout(() => {
              emit("demo/recorded/booth/agent_timeline", {
                events: events.slice(0, i),
              });
            }, baseTimelineDelayMs + 250 * i);
          }
        }

        // 6. wine.select — cycle_end at +12s (both flows)
        setTimeout(() => {
          emit("demo/wine/booth-bar-recorded/cycle_end", {
            cycle_id: cycleId,
          });
        }, 12_000);
      }
    }, 1200);
  };

  return {
    async connect() {
      setStatus("connecting");
      setTimeout(() => {
        setStatus("connected");
        startScript();
      }, 300);
    },
    async subscribe(_topic) {
      // no-op
    },
    onMessage(handler) {
      messageHandlers.push(handler);
    },
    onStatusChange(handler) {
      statusHandlers.push(handler);
      handler(status);
    },
    publish(topic, payload) {
      emit(topic, payload);
    },
    async disconnect() {
      if (timer) clearInterval(timer);
      timer = undefined;
      setStatus("disconnected");
    },
  };
}
