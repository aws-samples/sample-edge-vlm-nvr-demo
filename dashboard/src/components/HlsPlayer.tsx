import { useEffect, useRef, useState } from "react";
import Hls from "hls.js";
import { useVideoClock } from "../hls/useVideoClock";
import { FpsBadge } from "./FpsBadge";

type Props = {
  src: string | null;
  muted?: boolean;
  className?: string;
  onError?: (msg: string) => void;
  /** Optional native video `ended` callback. Used by the booth clip path
   *  to flip viewMode back to idle once the bounded clip finishes. */
  onEnded?: () => void;
  fit?: "cover" | "contain";
  publishClock?: boolean;
  loop?: boolean;
};

export function HlsPlayer({
  src,
  muted = true,
  className,
  onError,
  onEnded,
  fit = "cover",
  publishClock = false,
  loop = false,
}: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);
  const [hlsInstance, setHlsInstance] = useState<Hls | null>(null);
  // <video> 엘리먼트를 state 로도 노출 — publishClock 경로에서 useVideoClock 훅의
  // deps 로 사용되므로, ref 만으로는 (ref 는 re-render 를 트리거하지 않아) 첫 마운트
  // 시점에 null 이 전달된 뒤 재설정이 영영 일어나지 않아 sync 가 동작하지 않음.
  const [videoEl, setVideoEl] = useState<HTMLVideoElement | null>(null);
  const [state, setState] = useState<"idle" | "loading" | "playing" | "error">(
    "idle",
  );
  // onError 를 ref 에 고정: 부모에서 매 렌더마다 새 함수가 내려와도
  // 이 컴포넌트의 effect 가 재실행되지 않게 한다. (폭주 원인 #1)
  const onErrorRef = useRef(onError);
  useEffect(() => {
    onErrorRef.current = onError;
  }, [onError]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !src) {
      setState("idle");
      return;
    }

    setState("loading");
    let cancelled = false;

    const handleError = (msg: string) => {
      if (cancelled) return;
      // play() AbortError 는 cleanup/remount 과정의 정상 중단이므로 error 로 승격하지 않음
      if (msg.includes("AbortError") || msg.includes("interrupted")) {
        console.warn("[hls] benign abort:", msg);
        return;
      }
      console.error("[hls]", msg);
      setState("error");
      onErrorRef.current?.(msg);
    };

    const safePlay = () => {
      video
        .play()
        .then(() => {
          if (!cancelled) setState("playing");
        })
        .catch((err) => handleError(String(err)));
    };

    const onPlaying = () => {
      if (!cancelled) setState("playing");
    };
    video.addEventListener("playing", onPlaying);

    // hls.js 가 지원되는 브라우저(Chromium 전체 + 최신 Safari MSE) 는 무조건
    // hls.js 로 간다. macOS Chrome 이 canPlayType("application/vnd.apple.mpegurl")
    // 로 "maybe" 를 리턴해 native HLS 경로로 빠지면, hls.js 인스턴스가 없어
    // FRAG_LOADED 가 안 떠서 VideoClock 이 영원히 live 로 고정되는 버그 때문.
    // MSE 미지원 브라우저(구 Safari, iOS)만 native fallback 으로 내려간다.
    if (!Hls.isSupported()) {
      if (video.canPlayType("application/vnd.apple.mpegurl")) {
        video.src = src;
        video.muted = muted;
        safePlay();
        return () => {
          cancelled = true;
          video.removeEventListener("playing", onPlaying);
          video.removeAttribute("src");
          video.load();
        };
      }
      handleError("HLS not supported in this browser");
      return () => {
        cancelled = true;
        video.removeEventListener("playing", onPlaying);
      };
    }

    // KVS HLS 는 TS 세그먼트 기반이라 lowLatencyMode 부적합 (세그먼트 단위 drop 유발)
    //
    // playlist/manifest retry 정책을 엄격히 제한한다. KVS getHLSMediaPlaylist 는
    // 세션당 ~5 TPS 한도라, 400 ClientLimitExceeded 응답에 대해 hls.js 기본
    // retry(maxNumRetry=2, 1s/2s)가 쌓이면 초당 수십 req 폭주로 증폭된다.
    // shouldRetry 에서 400 은 즉시 중단시켜 playlist storm 을 차단한다.
    const noRetryOn400 = (
      _retryConfig: unknown,
      _retryCount: number,
      _isTimeout: boolean,
      loaderResponse: { code?: number } | undefined,
    ): boolean => {
      // KVS ClientLimitExceededException 은 같은 세션에 재시도해도 회복 안됨 →
      // 새 세션 발급이 유일한 해결책. fatal 로 승격해 부모에서 세션 재발급.
      if (loaderResponse && loaderResponse.code === 400) return false;
      return true;
    };
    const strictPolicy = {
      default: {
        maxTimeToFirstByteMs: 10_000,
        maxLoadTimeMs: 20_000,
        timeoutRetry: {
          maxNumRetry: 1,
          retryDelayMs: 1_000,
          maxRetryDelayMs: 4_000,
        },
        errorRetry: {
          maxNumRetry: 1,
          retryDelayMs: 1_000,
          maxRetryDelayMs: 4_000,
          backoff: "exponential" as const,
          shouldRetry: noRetryOn400 as never,
        },
      },
    };
    // Latency tuning (booth 와인 데모): edge wine.select 가 fragment-duration=
    // 500ms 로 푸시하므로, hls.js 도 짧은 라이브 윈도우(2초)와 작은 백버퍼(3초)
    // 로 따라간다. liveSyncDuration ≈ 2 × fragment 가 권장값. lowLatencyMode 는
    // KVS HLS 가 LL-HLS 매니페스트를 내려주지 않으므로 여전히 false.
    const hls = new Hls({
      enableWorker: true,
      lowLatencyMode: false,
      backBufferLength: 3,
      liveSyncDuration: 2,
      liveMaxLatencyDuration: 6,
      maxBufferLength: 6,
      maxMaxBufferLength: 12,
      playlistLoadPolicy: strictPolicy,
      manifestLoadPolicy: strictPolicy,
    });
    hlsRef.current = hls;
    if (publishClock) setHlsInstance(hls);
    hls.loadSource(src);
    hls.attachMedia(video);
    hls.on(Hls.Events.MANIFEST_PARSED, () => {
      video.muted = muted;
      safePlay();
    });
    // KVS HLS 세션은 고정 SessionToken 으로 발급되기 때문에, playlist/
    // fragment 요청이 쿼터 초과(400 ClientLimitExceeded)나 만료로 실패하면
    // 같은 토큰으로 재시도해도 영영 성공하지 못한다. 이 경우 hls.js 의
    // 기본 `hls.startLoad()` 재시도는 짧은 간격으로 폴링 폭주(수백 req/s)
    // 를 유발 → 오히려 KVS 동시 세션 한도를 더 빨리 고갈시킨다.
    //
    // media error 만 내부 복구하고, network fatal 은 즉시 부모(StreetHls
    // Player)에게 올려 새 세션을 발급받도록 한다.
    hls.on(Hls.Events.ERROR, (_evt, data) => {
      if (!data.fatal) return;
      if (data.type === "mediaError") {
        hls.recoverMediaError();
        return;
      }
      // network fatal: hls.js 기본 동작은 startLoad() 루프이므로 즉시 stop
      // → 같은 broken URL 에 대해 더 이상 playlist/fragment 요청을 보내지
      // 않도록 한다. 새 세션 발급은 부모(StreetHlsPlayer)가 담당.
      try {
        hls.stopLoad();
        hls.detachMedia();
      } catch {
        /* ignore */
      }
      handleError(`${data.type}:${data.details}`);
    });

    return () => {
      cancelled = true;
      video.removeEventListener("playing", onPlaying);
      if (publishClock) setHlsInstance(null);
      hls.destroy();
      hlsRef.current = null;
    };
    // onError 는 ref 로 고정되었으므로 deps 에서 제거 — 부모 렌더와
    // 무관하게 src/muted 가 정말 바뀔 때만 Hls 를 재생성한다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src, muted, publishClock]);

  useVideoClock(hlsInstance, videoEl, publishClock);

  return (
    <div className={`relative w-full h-full bg-black ${className ?? ""}`}>
      <video
        ref={(el) => {
          videoRef.current = el;
          setVideoEl(el);
        }}
        muted={muted}
        playsInline
        autoPlay
        loop={loop}
        onEnded={onEnded}
        className={`w-full h-full ${fit === "contain" ? "object-contain" : "object-cover"}`}
      />
      {state === "loading" && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/60">
          <span className="font-mono text-xs uppercase tracking-widest text-panel-accent animate-pulse">
            loading…
          </span>
        </div>
      )}
      {state === "error" && (
        <div className="absolute inset-0 flex items-center justify-center bg-black/70">
          <span className="font-mono text-xs uppercase tracking-widest text-panel-danger">
            stream error
          </span>
        </div>
      )}
      {state === "idle" && !src && (
        <div className="absolute inset-0 flex items-center justify-center bg-slate-900/60">
          <span className="font-mono text-xs uppercase tracking-widest text-slate-500">
            no signal
          </span>
        </div>
      )}
      {state === "playing" && <FpsBadge video={videoEl} />}
    </div>
  );
}
