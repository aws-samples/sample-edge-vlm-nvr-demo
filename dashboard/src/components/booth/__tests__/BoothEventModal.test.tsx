import { describe, it, expect, beforeEach, vi } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";
import { BoothEventModal } from "../BoothEventModal";
import { useBoothToastStore } from "../../../store/useBoothToastStore";
import type { GuideCardPayload } from "../../../types/booth";

vi.mock("sonner", () => ({
  toast: {
    info: vi.fn(), loading: vi.fn(), success: vi.fn(), dismiss: vi.fn(),
  },
}));

vi.mock("../../../api/cameras", () => ({
  getHlsClipSession: vi.fn(async () => ({
    stream_name: "x", mode: "ON_DEMAND" as const,
    url: "u", expires_in_seconds: 1, issued_at: 0,
  })),
}));

vi.mock("../../HlsPlayer", () => ({
  HlsPlayer: ({ src }: { src: string }) => <video data-testid="hls" src={src} />,
}));

const guide = (id: string): GuideCardPayload => ({
  display_id: id, captured_at: "2026-01-01T00:00:00Z",
  situation: "s", behavior: "b", estimate: "e", action: "a",
  urgency: "medium", confidence: 0.7, fallback: false,
  clip_start: "2026-01-01T00:00:00Z", clip_end: "2026-01-01T00:00:10Z",
});

beforeEach(() => {
  useBoothToastStore.setState({
    cycles: {}, activeCycleId: null, modalCycleId: null, detectionRing: [],
  });
});

describe("BoothEventModal", () => {
  it("renders nothing when modalCycleId is null", () => {
    const { container } = render(<BoothEventModal />);
    expect(container.firstChild).toBeNull();
  });

  it("renders header + GuideCard when modalCycleId points at a READY cycle", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("m1"));
    useBoothToastStore.getState().openModal("m1");
    render(<BoothEventModal />);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText(/AI 소믈리에/)).toBeInTheDocument();
  });

  it("ESC key closes the modal and marks cycle dismissed", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("m2"));
    useBoothToastStore.getState().openModal("m2");
    render(<BoothEventModal />);
    act(() => {
      fireEvent.keyDown(window, { key: "Escape" });
    });
    expect(useBoothToastStore.getState().modalCycleId).toBeNull();
    expect(useBoothToastStore.getState().cycles["m2"].state).toBe("dismissed");
  });

  it("backdrop click closes the modal", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("m3"));
    useBoothToastStore.getState().openModal("m3");
    render(<BoothEventModal />);
    fireEvent.click(screen.getByTestId("modal-backdrop"));
    expect(useBoothToastStore.getState().modalCycleId).toBeNull();
  });

  it("X button closes the modal", () => {
    useBoothToastStore.getState().applyGuideCard("live", guide("m4"));
    useBoothToastStore.getState().openModal("m4");
    render(<BoothEventModal />);
    fireEvent.click(screen.getByLabelText("닫기"));
    expect(useBoothToastStore.getState().modalCycleId).toBeNull();
  });
});
