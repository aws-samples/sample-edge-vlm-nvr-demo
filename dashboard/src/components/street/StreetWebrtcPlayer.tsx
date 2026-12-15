import { useEffect, useRef, useState } from "react";
import { useStreetWebrtcViewer } from "../../webrtc/useStreetWebrtcViewer";
import { useVideoClockStore } from "../../store/useVideoClockStore";
import { FpsBadge } from "../FpsBadge";

type Props = {
  channelName: string;
};

const PERMANENT_PREFIX = "권한 누락";

export function StreetWebrtcPlayer({ channelName }: Props) {
  const { stream, error, retry } = useStreetWebrtcViewer(channelName);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  // Mirror the <video> element into state so FpsBadge's rVFC effect can
  // attach. ref alone doesn't trigger the badge to subscribe.
  const [videoEl, setVideoEl] = useState<HTMLVideoElement | null>(null);

  useEffect(() => {
    useVideoClockStore.getState().setLive();
    return () => useVideoClockStore.getState().reset();
  }, []);

  useEffect(() => {
    const v = videoRef.current;
    if (!v) return;
    if (stream) {
      v.srcObject = stream;
      const playPromise = v.play();
      if (playPromise !== undefined) {
        void playPromise.catch(() => {
          /* autoplay block — element stays muted, user can click play */
        });
      }
    } else {
      v.srcObject = null;
    }
  }, [stream]);

  const isPermanent = error?.startsWith(PERMANENT_PREFIX) ?? false;

  return (
    <div className="relative w-full h-full bg-black">
      <video
        ref={(el) => {
          videoRef.current = el;
          setVideoEl(el);
        }}
        data-testid="street-webrtc-video"
        autoPlay
        muted
        playsInline
        className="w-full h-full object-contain"
      />
      {stream && !error && <FpsBadge video={videoEl} />}
      {error && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/70">
          <div className="flex flex-col items-center gap-3">
            <span className="font-mono text-xs uppercase tracking-widest text-panel-danger">
              {isPermanent ? error : "영상 재연결 중…"}
            </span>
            {!isPermanent && (
              <button
                onClick={retry}
                className="px-4 py-1.5 rounded border border-panel-accent/60 text-panel-accent font-mono text-xs uppercase tracking-widest hover:bg-panel-accent/10"
              >
                지금 재시도
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
