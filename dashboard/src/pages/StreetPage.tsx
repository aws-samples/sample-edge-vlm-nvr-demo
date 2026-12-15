import { useEffect } from "react";
import { getStreamName, getSignalingChannel, thingFromEnv } from "../env/topology";
import { StreetVideoStage } from "../components/street/StreetVideoStage";
import { BoothInsightHeader } from "../components/street/BoothInsightHeader";
import { BoothInsightBand } from "../components/street/BoothInsightBand";
import { BoothKpiStrip } from "../components/street/BoothKpiStrip";
import { LatestNarrativeCard } from "../components/street/LatestNarrativeCard";
import { ServiceKpiCard } from "../components/street/ServiceKpiCard";
import { ZoneOccupancyCard } from "../components/street/ZoneOccupancyCard";
import { InsightHistoryFeed } from "../components/street/InsightHistoryFeed";
import { useBoothInsightStore } from "../store/useBoothInsightStore";
import { useZoneMetricsStore } from "../store/useZoneMetricsStore";
import { useActiveContextStore } from "../store/useActiveContextStore";

export function StreetPage({ env: envProp }: { env: "live" | "recorded" }) {
  const thing = thingFromEnv(envProp);
  const streamName = getStreamName(thing, "street");
  const channelName = getSignalingChannel(thing, "street");

  useEffect(() => {
    useActiveContextStore.getState().set({ thing, role: "street" });
    return () => useActiveContextStore.getState().clear();
  }, [thing]);

  useEffect(() => {
    return () => {
      useBoothInsightStore.getState().reset();
      useZoneMetricsStore.getState().reset();
    };
  }, []);

  return (
    <div className="h-full flex flex-col">
      <BoothInsightHeader env={envProp} />
      <BoothInsightBand />
      <div className="flex-1 min-h-0 grid grid-cols-[minmax(0,1fr)_380px] gap-4 p-4">
        <div className="min-h-0 grid grid-rows-[1fr_auto] gap-4">
          <StreetVideoStage streamName={streamName} channelName={channelName} />
          <BoothKpiStrip />
        </div>
        <div className="min-h-0 grid grid-rows-[auto_auto_auto_1fr] gap-3">
          <ServiceKpiCard />
          <LatestNarrativeCard />
          <ZoneOccupancyCard />
          <InsightHistoryFeed />
        </div>
      </div>
    </div>
  );
}
