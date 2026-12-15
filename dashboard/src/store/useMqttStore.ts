import { create } from "zustand";
import type { Alert, MqttStatus, NvrEvent } from "../types/events";

type MqttStoreState = {
  status: MqttStatus;
  alerts: Alert[];
  nvrEvents: NvrEvent[];
  setStatus: (s: MqttStatus) => void;
  pushAlert: (a: Alert) => void;
  pushEvent: (e: NvrEvent) => void;
  clear: () => void;
};

const MAX_ALERTS = 30;
const MAX_EVENTS = 100;

export const useMqttStore = create<MqttStoreState>((set) => ({
  status: "connecting",
  alerts: [],
  nvrEvents: [],
  setStatus: (status) => set({ status }),
  pushAlert: (a) =>
    set((state) => ({ alerts: [a, ...state.alerts].slice(0, MAX_ALERTS) })),
  pushEvent: (e) =>
    set((state) => ({ nvrEvents: [e, ...state.nvrEvents].slice(0, MAX_EVENTS) })),
  clear: () => set({ alerts: [], nvrEvents: [] }),
}));
