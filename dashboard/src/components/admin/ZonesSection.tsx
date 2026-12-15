import { ZoneThingPicker } from "./ZoneThingPicker";
import { ZoneCaptureBox } from "./ZoneCaptureBox";
import { ZoneSuggestActions } from "./ZoneSuggestActions";
import { ZoneApplyStatus } from "./ZoneApplyStatus";

export function ZonesSection() {
  return (
    <div className="p-4 space-y-3">
      <ZoneThingPicker />
      <ZoneCaptureBox />
      <ZoneSuggestActions />
      <ZoneApplyStatus />
    </div>
  );
}
