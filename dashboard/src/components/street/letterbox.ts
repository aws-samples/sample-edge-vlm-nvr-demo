// Ultralytics 는 내부에서 letterbox resize 를 쓰지만 bbox 출력은
// 원본 프레임 좌표계(예: 1280×720) 로 돌려준다. 따라서 MqttProvider 에서
// frame 의 실제 width/height 로 정규화한 cx/cy 는 이미 원본 영상 내부
// 좌표이며, 추가 letterbox 보정이 필요하지 않다.
// (과거 버전은 imgsz=640 정사각 letterbox 를 가정하고 상하 22% 씩 잘라내
//  cy 를 스트레치했는데, imgsz=1280 + bbox 가 원본 좌표 기준으로 오면서
//  이 보정이 오히려 cy 를 하단에 편향시키는 원인이 되었음.)
export function correctCy(cy: number): number {
  if (!Number.isFinite(cy)) return 0.5;
  return Math.max(0, Math.min(1, cy));
}
