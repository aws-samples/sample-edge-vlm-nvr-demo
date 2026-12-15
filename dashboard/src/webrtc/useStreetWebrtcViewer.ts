import { useEffect, useRef, useState, useCallback } from "react";
import {
  KinesisVideoClient,
  DescribeSignalingChannelCommand,
  GetSignalingChannelEndpointCommand,
} from "@aws-sdk/client-kinesis-video";
import {
  KinesisVideoSignalingClient,
  GetIceServerConfigCommand,
} from "@aws-sdk/client-kinesis-video-signaling";
import { SignalingClient, Role } from "amazon-kinesis-video-streams-webrtc";
import { fromWebToken } from "@aws-sdk/credential-providers";
import {
  CognitoIdentityClient,
  GetIdCommand,
  GetOpenIdTokenCommand,
} from "@aws-sdk/client-cognito-identity";
import { env } from "../env";

// Classic flow (GetOpenIdToken + AssumeRoleWithWebIdentity).
// Cognito's enhanced flow injects a service allowlist into the issued STS
// session that excludes kinesisvideo, so KVS WebRTC viewer calls fail with
// AccessDenied even when the role policy clearly grants the action. The
// classic flow path bypasses that allowlist and gives the role policy full
// effect. See dashboard_stack.py for the matching allow_classic_flow=True.
async function classicFlowCredentials(
  region: string,
  identityPoolId: string,
  guestRoleArn: string,
) {
  const cognito = new CognitoIdentityClient({ region });
  const { IdentityId } = await cognito.send(
    new GetIdCommand({ IdentityPoolId: identityPoolId }),
  );
  if (!IdentityId) throw new Error("Cognito GetId returned no IdentityId");
  const tok = await cognito.send(new GetOpenIdTokenCommand({ IdentityId }));
  if (!tok.Token) throw new Error("Cognito GetOpenIdToken returned no token");
  return fromWebToken({
    roleArn: guestRoleArn,
    roleSessionName: "street-webrtc-viewer",
    webIdentityToken: tok.Token,
  });
}

function isPermanentError(err: unknown): boolean {
  const name =
    typeof err === "object" && err !== null && "name" in err
      ? String((err as { name?: unknown }).name)
      : "";
  return name === "AccessDeniedException";
}

export interface ViewerState {
  stream: MediaStream | null;
  error: string | null;
  retry: () => void;
}

interface InternalCtx {
  pc: RTCPeerConnection | null;
  signaling: SignalingClient | null;
  retryTimer: ReturnType<typeof setTimeout> | null;
  cancelled: boolean;
}

const BACKOFF_MS = [1000, 2000, 4000, 5000];
const KVS_STUN = (region: string) =>
  `stun:stun.kinesisvideo.${region}.amazonaws.com:443`;

export function useStreetWebrtcViewer(channelName: string): ViewerState {
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const attemptRef = useRef(0);
  const ctxRef = useRef<InternalCtx>({
    pc: null,
    signaling: null,
    retryTimer: null,
    cancelled: false,
  });

  const teardown = useCallback(() => {
    const ctx = ctxRef.current;
    if (ctx.retryTimer) {
      clearTimeout(ctx.retryTimer);
      ctx.retryTimer = null;
    }
    if (ctx.pc) {
      try {
        ctx.pc.close();
      } catch {
        /* idempotent */
      }
      ctx.pc = null;
    }
    if (ctx.signaling) {
      try {
        ctx.signaling.close();
      } catch {
        /* idempotent */
      }
      ctx.signaling = null;
    }
  }, []);

  const retry = useCallback(() => {
    teardown();
    attemptRef.current = 0;
    setError(null);
    setStream(null);
    setAttempt((n) => n + 1);
  }, [teardown]);

  useEffect(() => {
    const ctx = ctxRef.current;
    ctx.cancelled = false;

    const scheduleRetry = (msg: string) => {
      if (ctx.cancelled) return;
      if (ctx.retryTimer) return; // dedupe
      const idx = Math.min(attemptRef.current, BACKOFF_MS.length - 1);
      const delay = BACKOFF_MS[idx];
      attemptRef.current += 1;
      setError(msg);
      ctx.retryTimer = setTimeout(() => {
        ctx.retryTimer = null;
        teardown();
        setAttempt((n) => n + 1);
      }, delay);
    };

    const boot = async () => {
      if (!env.guestRoleArn)
        throw new Error("VITE_GUEST_ROLE_ARN is required for KVS WebRTC viewer");
      const credentialsProvider = await classicFlowCredentials(
        env.awsRegion,
        env.cognitoIdentityPoolId,
        env.guestRoleArn,
      );

      const kvs = new KinesisVideoClient({
        region: env.awsRegion,
        credentials: credentialsProvider,
      });

      const describe = await kvs.send(
        new DescribeSignalingChannelCommand({ ChannelName: channelName }),
      );
      if (ctx.cancelled) return;
      const channelARN = describe.ChannelInfo?.ChannelARN;
      if (!channelARN) throw new Error("DescribeSignalingChannel: no ARN");

      const endpoints = await kvs.send(
        new GetSignalingChannelEndpointCommand({
          ChannelARN: channelARN,
          SingleMasterChannelEndpointConfiguration: {
            Protocols: ["WSS", "HTTPS"],
            Role: "VIEWER",
          },
        }),
      );
      if (ctx.cancelled) return;
      const endpointMap = new Map(
        (endpoints.ResourceEndpointList ?? []).map((e) => [
          e.Protocol,
          e.ResourceEndpoint,
        ]),
      );
      const wss = endpointMap.get("WSS");
      const https = endpointMap.get("HTTPS");
      if (!wss || !https)
        throw new Error("GetSignalingChannelEndpoint: WSS or HTTPS missing");

      const signalingClient = new KinesisVideoSignalingClient({
        region: env.awsRegion,
        credentials: credentialsProvider,
        endpoint: https,
      });
      const ice = await signalingClient.send(
        new GetIceServerConfigCommand({ ChannelARN: channelARN }),
      );
      if (ctx.cancelled) return;
      const iceServers: RTCIceServer[] = [{ urls: KVS_STUN(env.awsRegion) }];
      for (const s of ice.IceServerList ?? []) {
        if (!s.Uris) continue;
        iceServers.push({
          urls: s.Uris,
          username: s.Username,
          credential: s.Password,
        });
      }

      const pc = new RTCPeerConnection({ iceServers });
      ctx.pc = pc;
      pc.addTransceiver("video", { direction: "recvonly" });

      const credentials = await credentialsProvider();
      const signaling = new SignalingClient({
        channelARN,
        channelEndpoint: wss,
        role: Role.VIEWER,
        clientId: crypto.randomUUID(),
        region: env.awsRegion,
        credentials: {
          accessKeyId: credentials.accessKeyId,
          secretAccessKey: credentials.secretAccessKey,
          sessionToken: credentials.sessionToken,
        },
        systemClockOffset: 0,
      });
      ctx.signaling = signaling;

      pc.ontrack = (e) => {
        const [s] = e.streams;
        if (s) {
          setStream(s);
          setError(null);
          attemptRef.current = 0;
        }
      };
      pc.onicecandidate = (e) => {
        if (e.candidate) signaling.sendIceCandidate(e.candidate);
      };
      pc.onconnectionstatechange = () => {
        const st = pc.connectionState;
        if (st === "failed" || st === "disconnected" || st === "closed") {
          scheduleRetry("Peer 연결 끊김");
        }
      };

      signaling.on("open", async () => {
        try {
          const offer = await pc.createOffer({
            offerToReceiveVideo: true,
            offerToReceiveAudio: false,
          });
          await pc.setLocalDescription(offer);
          if (pc.localDescription) signaling.sendSdpOffer(pc.localDescription);
        } catch (err) {
          scheduleRetry(`SDP offer 실패: ${String(err)}`);
        }
      });
      signaling.on(
        "sdpAnswer",
        async (answer: RTCSessionDescriptionInit) => {
          try {
            await pc.setRemoteDescription(answer);
          } catch (err) {
            scheduleRetry(`SDP answer 실패: ${String(err)}`);
          }
        },
      );
      signaling.on("iceCandidate", async (c: RTCIceCandidateInit) => {
        try {
          await pc.addIceCandidate(c);
        } catch {
          /* benign — candidate may arrive before remote description */
        }
      });
      signaling.on("close", () => scheduleRetry("Signaling 연결 끊김"));
      signaling.on("error", () => scheduleRetry("Signaling 오류"));

      signaling.open();
    };

    boot().catch((err) => {
      if (ctx.cancelled) return;
      if (isPermanentError(err)) {
        setError("권한 누락 — 관리자에게 연락");
        return; // no retry
      }
      scheduleRetry(`연결 실패: ${String(err)}`);
    });

    return () => {
      ctx.cancelled = true;
      teardown();
    };
  }, [channelName, attempt, teardown]);

  return { stream, error, retry };
}
