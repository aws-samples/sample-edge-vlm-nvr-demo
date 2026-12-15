export type EventType =
  | "zone_dwell"
  | "line_crossing";

export type ZoneDwellMeta = {
  zone: string;
  dwell_seconds: number;
  person_count: number;
  threshold_seconds?: number;
};

export const VEHICLE_CLASSES = [
  "bicycle",
  "car",
  "motorcycle",
  "bus",
  "truck",
] as const;
export type VehicleClass = (typeof VEHICLE_CLASSES)[number];

export type LineCountMeta = {
  line_id: string;
  direction: "in" | "out";
  count: number;
  subject?: "person" | "vehicle";
};

export type NvrEvent = {
  camera_id: string;
  event_type: EventType;
  captured_at: string;
  metadata?:
    | ZoneDwellMeta
    | LineCountMeta
    | Record<string, unknown>;
};

export type Alert = {
  alert_type: EventType;
  camera_id: string;
  timestamp: string;
  analysis_result: string;
};

export type MqttStatus = "connecting" | "connected" | "disconnected";
