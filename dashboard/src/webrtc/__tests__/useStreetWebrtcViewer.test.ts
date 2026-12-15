import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";

// ── Module mocks ──────────────────────────────────────────────────────────
const sendCalls: Array<{ commandName: string; input: unknown }> = [];
const kvsResponses: Record<string, unknown> = {
  DescribeSignalingChannelCommand: {
    ChannelInfo: { ChannelARN: "arn:aws:kinesisvideo:test/CH/1" },
  },
  GetSignalingChannelEndpointCommand: {
    ResourceEndpointList: [
      { Protocol: "WSS", ResourceEndpoint: "wss://example/" },
      { Protocol: "HTTPS", ResourceEndpoint: "https://example/" },
    ],
  },
  GetIceServerConfigCommand: {
    IceServerList: [{ Uris: ["turn:example"], Username: "u", Password: "p" }],
  },
};

// Global registry for accessing mock instances from tests
const signalingClientRegistry: {
  lastInstance: any;
  constructorArgs: unknown[];
} = {
  lastInstance: null,
  constructorArgs: [],
};
(globalThis as any).__testSignalingClientRegistry = signalingClientRegistry;

vi.mock("@aws-sdk/client-kinesis-video", () => {
  class FakeKinesisVideoClient {
    config = { systemClockOffset: 0 };
    async send(cmd: { constructor: { name: string }; input: unknown }) {
      sendCalls.push({ commandName: cmd.constructor.name, input: cmd.input });
      return kvsResponses[cmd.constructor.name];
    }
  }
  class DescribeSignalingChannelCommand {
    constructor(public input: unknown) {}
  }
  class GetSignalingChannelEndpointCommand {
    constructor(public input: unknown) {}
  }
  return {
    KinesisVideoClient: FakeKinesisVideoClient,
    DescribeSignalingChannelCommand,
    GetSignalingChannelEndpointCommand,
  };
});

vi.mock("@aws-sdk/client-kinesis-video-signaling", () => {
  class FakeKinesisVideoSignalingClient {
    async send(cmd: { constructor: { name: string }; input: unknown }) {
      sendCalls.push({ commandName: cmd.constructor.name, input: cmd.input });
      return kvsResponses[cmd.constructor.name];
    }
  }
  class GetIceServerConfigCommand {
    constructor(public input: unknown) {}
  }
  return {
    KinesisVideoSignalingClient: FakeKinesisVideoSignalingClient,
    GetIceServerConfigCommand,
  };
});

vi.mock("amazon-kinesis-video-streams-webrtc", async () => {
  const { vi } = await import("vitest");
  type Listener = (...args: unknown[]) => void;
  class FakeSignalingClient {
    public listeners = new Map<string, Listener[]>();
    public sendSdpOffer = vi.fn();
    public sendIceCandidate = vi.fn();
    public open = vi.fn();
    public close = vi.fn();
    constructor(args: unknown) {
      const registry = (globalThis as any).__testSignalingClientRegistry;
      if (registry) {
        registry.lastInstance = this;
        registry.constructorArgs.push(args);
      }
    }
    on(event: string, fn: Listener) {
      const arr = this.listeners.get(event) ?? [];
      arr.push(fn);
      this.listeners.set(event, arr);
    }
    emit(event: string, ...args: unknown[]) {
      for (const fn of this.listeners.get(event) ?? []) fn(...args);
    }
  }
  return {
    SignalingClient: FakeSignalingClient,
    Role: { VIEWER: "VIEWER", MASTER: "MASTER" },
  };
});

vi.mock("@aws-sdk/credential-providers", () => ({
  fromWebToken: vi.fn(() => async () => ({
    accessKeyId: "AK",
    secretAccessKey: "SK",
    sessionToken: "ST",
  })),
}));

vi.mock("@aws-sdk/client-cognito-identity", () => {
  class CognitoIdentityClient {
    async send(cmd: { constructor: { name: string } }) {
      if (cmd.constructor.name === "GetIdCommand")
        return { IdentityId: "ap-northeast-2:fake-identity" };
      if (cmd.constructor.name === "GetOpenIdTokenCommand")
        return { Token: "fake.web.token" };
      throw new Error(`Unexpected Cognito command: ${cmd.constructor.name}`);
    }
  }
  class GetIdCommand {
    constructor(public input: unknown) {}
  }
  class GetOpenIdTokenCommand {
    constructor(public input: unknown) {}
  }
  return { CognitoIdentityClient, GetIdCommand, GetOpenIdTokenCommand };
});

vi.mock("../../env", () => ({
  env: {
    awsRegion: "ap-northeast-2",
    cognitoIdentityPoolId: "ap-northeast-2:abc",
    streetSignalingChannel: "demo-nvr-test-01-traffic",
    guestRoleArn:
      "arn:aws:iam::111111111111:role/DemoDashboard-GuestRole",
  },
}));

// ── RTCPeerConnection fake on globalThis ──────────────────────────────────
type FakePc = {
  addTransceiver: ReturnType<typeof vi.fn>;
  createOffer: ReturnType<typeof vi.fn>;
  setLocalDescription: ReturnType<typeof vi.fn>;
  setRemoteDescription: ReturnType<typeof vi.fn>;
  addIceCandidate: ReturnType<typeof vi.fn>;
  close: ReturnType<typeof vi.fn>;
  _ontrack: ((e: { streams: MediaStream[] }) => void) | null;
  _onicecandidate: ((e: { candidate: unknown }) => void) | null;
  _onstate: (() => void) | null;
  connectionState: string;
  localDescription: RTCSessionDescriptionInit | null;
  ontrack: unknown;
  onicecandidate: unknown;
  onconnectionstatechange: unknown;
};

let pcInstances: FakePc[] = [];
function makeFakePc(): FakePc {
  const pc: FakePc = {
    addTransceiver: vi.fn(),
    createOffer: vi.fn(async () => ({ type: "offer", sdp: "v=0\n" })),
    setLocalDescription: vi.fn(async (desc: RTCSessionDescriptionInit) => {
      pc.localDescription = desc;
    }),
    setRemoteDescription: vi.fn(async () => {}),
    addIceCandidate: vi.fn(async () => {}),
    close: vi.fn(),
    _ontrack: null,
    _onicecandidate: null,
    _onstate: null,
    connectionState: "new",
    localDescription: null,
    ontrack: null,
    onicecandidate: null,
    onconnectionstatechange: null,
  };
  Object.defineProperty(pc, "ontrack", {
    set(v: FakePc["_ontrack"]) {
      pc._ontrack = v;
    },
  });
  Object.defineProperty(pc, "onicecandidate", {
    set(v: FakePc["_onicecandidate"]) {
      pc._onicecandidate = v;
    },
  });
  Object.defineProperty(pc, "onconnectionstatechange", {
    set(v: FakePc["_onstate"]) {
      pc._onstate = v;
    },
  });
  pcInstances.push(pc);
  return pc;
}

beforeEach(() => {
  vi.useRealTimers(); // Ensure real timers are used
  sendCalls.length = 0;
  pcInstances = [];
  signalingClientRegistry.lastInstance = null;
  signalingClientRegistry.constructorArgs = [];
  // @ts-expect-error — install fake on globalThis
  globalThis.RTCPeerConnection = vi.fn(() => makeFakePc());
  // Restore default mock responses (delete first in case a getter was installed)
  delete (kvsResponses as any).GetSignalingChannelEndpointCommand;
  kvsResponses.GetSignalingChannelEndpointCommand = {
    ResourceEndpointList: [
      { Protocol: "WSS", ResourceEndpoint: "wss://example/" },
      { Protocol: "HTTPS", ResourceEndpoint: "https://example/" },
    ],
  };
});
afterEach(() => {
  vi.useRealTimers();
});

// ── Tests ─────────────────────────────────────────────────────────────────
import { useStreetWebrtcViewer } from "../useStreetWebrtcViewer";

describe("useStreetWebrtcViewer — happy path", () => {
  it("describes channel, opens signaling, sends SDP offer, exposes stream on ontrack", async () => {
    const { result } = renderHook(() =>
      useStreetWebrtcViewer("demo-nvr-test-01-traffic"),
    );

    await waitFor(
      () => {
        if (result.current.error) {
          throw new Error(`Hook error: ${result.current.error}`);
        }
        expect(signalingClientRegistry.lastInstance).not.toBeNull();
        expect(signalingClientRegistry.lastInstance.open).toHaveBeenCalled();
      },
      { timeout: 3000 },
    );

    // KVS calls happened in the right order with the right inputs.
    const cmdNames = sendCalls.map((c) => c.commandName);
    expect(cmdNames).toEqual([
      "DescribeSignalingChannelCommand",
      "GetSignalingChannelEndpointCommand",
      "GetIceServerConfigCommand",
    ]);
    expect(sendCalls[0].input).toMatchObject({
      ChannelName: "demo-nvr-test-01-traffic",
    });

    // Signaling client constructed with VIEWER role and the resolved WSS endpoint.
    const args = signalingClientRegistry.constructorArgs[0] as {
      role: string;
      channelEndpoint: string;
      channelARN: string;
    };
    expect(args.role).toBe("VIEWER");
    expect(args.channelEndpoint).toBe("wss://example/");
    expect(args.channelARN).toBe("arn:aws:kinesisvideo:test/CH/1");

    // Check that 'open' listener was registered
    expect(signalingClientRegistry.lastInstance.listeners.has("open")).toBe(
      true,
    );
    expect(
      signalingClientRegistry.lastInstance.listeners.get("open")?.length,
    ).toBeGreaterThan(0);

    // Manually trigger 'open' event since the mock's setTimeout might not work in test env
    const pc = pcInstances[0];
    expect(pc).toBeDefined();

    // Trigger the open event and wait for async handler to complete
    signalingClientRegistry.lastInstance.emit("open");

    // Give the async handler time to complete
    await waitFor(
      () => {
        if (result.current.error) {
          throw new Error(`Hook error: ${result.current.error}`);
        }
        expect(pc.setLocalDescription).toHaveBeenCalled();
      },
      { timeout: 1000 },
    );

    // After signaling 'open' fires, hook should setLocalDescription + sendSdpOffer.
    expect(pc.createOffer).toHaveBeenCalledWith({
      offerToReceiveVideo: true,
      offerToReceiveAudio: false,
    });
    expect(pc.setLocalDescription).toHaveBeenCalledTimes(1);
    expect(
      signalingClientRegistry.lastInstance.sendSdpOffer,
    ).toHaveBeenCalledTimes(1);

    // Simulate master delivering a track.
    const fakeStream = {} as MediaStream;
    pc._ontrack?.({ streams: [fakeStream] });
    await waitFor(() => {
      expect(result.current.stream).toBe(fakeStream);
    });
    expect(result.current.error).toBeNull();
  });
});

describe("useStreetWebrtcViewer — backoff", () => {
  it("schedules retries at 1s, 2s, 4s, 5s, 5s on repeated signaling close", async () => {
    vi.useFakeTimers();
    renderHook(() => useStreetWebrtcViewer("demo-nvr-test-01-traffic"));

    // Wait for the first signaling instance to spin up.
    await vi.waitFor(() =>
      expect(signalingClientRegistry.lastInstance).not.toBeNull(),
    );
    const expected = [1000, 2000, 4000, 5000, 5000];
    let baselineCount = sendCalls.filter(
      (c) => c.commandName === "DescribeSignalingChannelCommand",
    ).length;

    for (const ms of expected) {
      // Simulate transient failure
      signalingClientRegistry.lastInstance.emit("close");
      // Just-before-deadline: no new describe call yet.
      await vi.advanceTimersByTimeAsync(ms - 1);
      const now = sendCalls.filter(
        (c) => c.commandName === "DescribeSignalingChannelCommand",
      ).length;
      expect(now).toBe(baselineCount);
      // Crossing the deadline triggers reconnect.
      await vi.advanceTimersByTimeAsync(1);
      await vi.waitFor(() => {
        const after = sendCalls.filter(
          (c) => c.commandName === "DescribeSignalingChannelCommand",
        ).length;
        expect(after).toBe(baselineCount + 1);
      });
      baselineCount += 1;
    }
  });

  it("retries on RTCPeerConnection connectionState='failed'", async () => {
    vi.useFakeTimers();
    renderHook(() => useStreetWebrtcViewer("demo-nvr-test-01-traffic"));
    await vi.waitFor(() => expect(pcInstances.length).toBe(1));
    const pc = pcInstances[0];
    pc.connectionState = "failed";
    pc._onstate?.();
    await vi.advanceTimersByTimeAsync(1000);
    await vi.waitFor(() => expect(pcInstances.length).toBe(2));
  });

  it("teardown cancels pending retry on unmount", async () => {
    vi.useFakeTimers();
    const { unmount } = renderHook(() =>
      useStreetWebrtcViewer("demo-nvr-test-01-traffic"),
    );
    await vi.waitFor(() =>
      expect(signalingClientRegistry.lastInstance).not.toBeNull(),
    );
    signalingClientRegistry.lastInstance.emit("close");
    unmount();
    const baseline = sendCalls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(sendCalls.length).toBe(baseline);
  });
});

describe("useStreetWebrtcViewer — AccessDenied permanent", () => {
  it("does not schedule retry when GetSignalingChannelEndpoint throws AccessDeniedException", async () => {
    vi.useFakeTimers();
    // Override the second-stage response with a rejection.
    Object.defineProperty(kvsResponses, "GetSignalingChannelEndpointCommand", {
      get() {
        const err: Error & { name?: string } = new Error("AccessDenied");
        err.name = "AccessDeniedException";
        throw err;
      },
      configurable: true,
    });

    const { result } = renderHook(() =>
      useStreetWebrtcViewer("demo-nvr-test-01-traffic"),
    );
    await vi.waitFor(() => expect(result.current.error).toMatch(/권한/));

    const baseline = sendCalls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(sendCalls.length).toBe(baseline);
  });
});

describe("useStreetWebrtcViewer — channel change", () => {
  it("teardowns previous PC + signaling and re-describes the new channel", async () => {
    const { rerender, result } = renderHook(
      ({ name }: { name: string }) => useStreetWebrtcViewer(name),
      { initialProps: { name: "demo-nvr-test-01-traffic" } },
    );
    await waitFor(
      () => {
        if (result.current.error) {
          throw new Error(`Hook error: ${result.current.error}`);
        }
        expect(pcInstances.length).toBe(1);
        expect(signalingClientRegistry.lastInstance).not.toBeNull();
      },
      { timeout: 3000 },
    );
    const firstPc = pcInstances[0];
    const firstSignaling = signalingClientRegistry.lastInstance!;

    rerender({ name: "demo-street-signaling" });

    await waitFor(
      () => {
        if (result.current.error) {
          throw new Error(`Hook error: ${result.current.error}`);
        }
        expect(pcInstances.length).toBe(2);
      },
      { timeout: 3000 },
    );
    expect(firstPc.close).toHaveBeenCalled();
    expect(firstSignaling.close).toHaveBeenCalled();
    const lastDescribe = sendCalls.filter(
      (c) => c.commandName === "DescribeSignalingChannelCommand",
    );
    expect(
      (lastDescribe[lastDescribe.length - 1].input as { ChannelName: string })
        .ChannelName,
    ).toBe("demo-street-signaling");
  });
});
