import { create } from "zustand";

type Role = "street" | "booth";

type State = {
  thing: string | null;
  role: Role | null;
  set: (ctx: { thing: string; role: Role }) => void;
  clear: () => void;
};

export const useActiveContextStore = create<State>((set) => ({
  thing: null,
  role: null,
  set: ({ thing, role }) => set({ thing, role }),
  clear: () => set({ thing: null, role: null }),
}));
