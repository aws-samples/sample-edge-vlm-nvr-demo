import { create } from "zustand";
import type { NvrStatus } from "../types/nvrStatus";

interface NvrStatusState {
  status: NvrStatus | null;
  receivedAt: number | null;              // Date.now() 기준 ms
  ingest: (s: NvrStatus) => void;
  clear: () => void;
}

export const useNvrStatusStore = create<NvrStatusState>((set) => ({
  status: null,
  receivedAt: null,
  ingest: (s) => set({ status: s, receivedAt: Date.now() }),
  clear: () => set({ status: null, receivedAt: null }),
}));
