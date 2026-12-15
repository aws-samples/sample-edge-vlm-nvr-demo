import { PanelFrame } from "../PanelFrame";
import { StreetHeatmapOverlay } from "./StreetHeatmapOverlay";
import { StreetWebrtcPlayer } from "./StreetWebrtcPlayer";
import { env } from "../../env";
import { useStreetAnalyticsStore } from "../../store/useStreetAnalyticsStore";

type Props = {
  streamName: string;
  channelName: string;
};

// The video track from the NVR side already has YOLO bounding boxes baked
// into the pixels (com.demo.nvr.traffic.analyzer's _draw_boxes), so the
// dashboard's StreetBboxOverlay would draw a second copy on top. We drop
// the client-side overlay here and let the heatmap (which is *additional*
// visualisation, not duplicated) sit alone.
//
// The outer wrapper also no longer enforces aspect-video. The viewer's
// raw WebRTC track is whatever the NVR sent (camera dependent — 4:3 / 16:9
// / wide), and forcing 16:9 produced a black letterbox column whenever
// the track's native ratio differed. The <video> element keeps
// object-contain so it sizes itself to the available area without crop.
export function StreetVideoStage({ streamName, channelName }: Props) {
  const detectionsCount = useStreetAnalyticsStore((s) => s.detections.length);
  return (
    <PanelFrame
      id="street-video"
      title="Street · Live"
      subtitle={streamName}
      accent="cyan"
      live={detectionsCount > 0}
    >
      <div className="relative w-full h-full bg-black">
        <StreetWebrtcPlayer channelName={channelName} />
        {env.heatmapEnabled && <StreetHeatmapOverlay />}
      </div>
    </PanelFrame>
  );
}
