import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, cleanup, fireEvent } from "@testing-library/react";

const mockHook = vi.fn();
vi.mock("../../../webrtc/useStreetWebrtcViewer", () => ({
  useStreetWebrtcViewer: (name: string) => mockHook(name),
}));

import { StreetWebrtcPlayer } from "../StreetWebrtcPlayer";
import { useVideoClockStore } from "../../../store/useVideoClockStore";

beforeEach(() => {
  mockHook.mockReset();
  useVideoClockStore.getState().reset();
});
afterEach(() => {
  cleanup();
});

function fakeStream(): MediaStream {
  // Minimal stand-in; <video>.srcObject just stores whatever is assigned in jsdom.
  return {} as MediaStream;
}

describe("StreetWebrtcPlayer", () => {
  it("attaches stream to <video>.srcObject when hook returns one", () => {
    const stream = fakeStream();
    mockHook.mockReturnValue({ stream, error: null, retry: vi.fn() });
    render(<StreetWebrtcPlayer channelName="demo-nvr-test-01-traffic" />);
    const video = screen.getByTestId("street-webrtc-video") as HTMLVideoElement;
    expect(video.srcObject).toBe(stream);
    expect(screen.queryByText(/재연결|권한/)).toBeNull();
  });

  it("shows transient error overlay with retry button", () => {
    const retry = vi.fn();
    mockHook.mockReturnValue({
      stream: null,
      error: "Signaling 연결 끊김",
      retry,
    });
    render(<StreetWebrtcPlayer channelName="demo-nvr-test-01-traffic" />);
    expect(screen.getByText("영상 재연결 중…")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /지금 재시도/ }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it("hides retry button on permanent error", () => {
    mockHook.mockReturnValue({
      stream: null,
      error: "권한 누락 — 관리자에게 연락",
      retry: vi.fn(),
    });
    render(<StreetWebrtcPlayer channelName="demo-nvr-test-01-traffic" />);
    expect(screen.getByText("권한 누락 — 관리자에게 연락")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /지금 재시도/ })).toBeNull();
  });

  it("locks useVideoClockStore to mode='live' on mount and resets on unmount", () => {
    mockHook.mockReturnValue({ stream: null, error: null, retry: vi.fn() });
    // Pre-set to a non-live mode so we can observe the change.
    useVideoClockStore.getState().setFromFrag(1_700_000_000_000, 0, 0);
    expect(useVideoClockStore.getState().mode).toBe("synced");
    const { unmount } = render(
      <StreetWebrtcPlayer channelName="demo-nvr-test-01-traffic" />,
    );
    expect(useVideoClockStore.getState().mode).toBe("live");
    unmount();
    expect(useVideoClockStore.getState().mode).toBe("live");
    expect(useVideoClockStore.getState().wallclockMs).toBe(null);
  });
});
