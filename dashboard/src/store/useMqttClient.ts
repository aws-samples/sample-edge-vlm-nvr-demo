import { create } from "zustand";
import type { MqttClientLike } from "../mqtt/client";

type State = {
  client: MqttClientLike | null;
  setClient: (c: MqttClientLike | null) => void;
};

export const useMqttClient = create<State>((set) => ({
  client: null,
  setClient: (client) => set({ client }),
}));
