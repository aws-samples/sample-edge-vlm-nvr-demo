import { render, screen, fireEvent, waitFor, cleanup } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";

vi.mock("../../../api/cameras", () => ({
  updateRtsp: vi.fn().mockResolvedValue({ name: "x", rtsp_url: "rtsp://ok" }),
}));

import { updateRtsp } from "../../../api/cameras";
import { RtspEditorModal } from "../RtspEditorModal";

describe("RtspEditorModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });
  afterEach(() => {
    cleanup();
  });

  it("disables apply button when URL is invalid", () => {
    render(
      <RtspEditorModal
        cameraName="demo-street-live"
        initialUrl="not-rtsp"
        onClose={() => {}}
        onSaved={() => {}}
      />,
    );
    const apply = screen.getByRole("button", { name: /적용/ }) as HTMLButtonElement;
    expect(apply.disabled).toBe(true);
  });

  it("calls updateRtsp + onSaved + onClose on apply", async () => {
    const onClose = vi.fn();
    const onSaved = vi.fn();
    render(
      <RtspEditorModal
        cameraName="demo-street-live"
        initialUrl="rtsp://192.168.1.10/s1"
        onClose={onClose}
        onSaved={onSaved}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /적용/ }));
    await waitFor(() =>
      expect(updateRtsp).toHaveBeenCalledWith(
        "demo-street-live",
        "rtsp://192.168.1.10/s1",
      ),
    );
    expect(onSaved).toHaveBeenCalledWith("rtsp://192.168.1.10/s1");
    expect(onClose).toHaveBeenCalled();
  });
});
