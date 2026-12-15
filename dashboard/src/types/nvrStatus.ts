// Edge inference.py StatusPublisher 가 demo/nvr/{device_id}/status 로
// 30초 주기로 publish 하는 payload 스키마. 서버-클라이언트 단일 진실.

export interface NvrStatusCamera {
  camera_id: string;
  modes: string[];
  fps_10s: number;                    // 최근 10초 /result publish 수 / 10
  last_seen_ts: string;               // ISO8601 UTC
  last_counts: Record<string, number>;
  model_forward_ms_avg30s: number;    // 순수 YOLO forward 평균
  e2e_ms_avg30s: number;              // capture → result publish 평균
  model_forward_ms_last: number;      // 가장 최근 forward ms
  e2e_ms_last: number;                // 가장 최근 e2e ms
}

export interface NvrStatus {
  device_id: string;
  timestamp: string;                  // ISO8601 UTC
  uptime_seconds: number;
  model: {
    name: string;                     // "yolo26x.pt"
    path: string;                     // "/opt/yolo_models/yolo26x.pt"
    device: "cuda" | "cpu";
    imgsz: number;
    confidence: number;
    iou: number;
  };
  component: {
    version: string;                  // "1.0.10"
  };
  gpu: {
    available: boolean;
    name?: string;
    memory_used_mb?: number;
    memory_total_mb?: number;
    utilization_pct?: number;
  };
  cameras: NvrStatusCamera[];
}
