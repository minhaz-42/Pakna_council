import { create } from "zustand";

type CameraState = {
  enabled: boolean;
  setEnabled: (v: boolean) => void;
  toggleEnabled: () => void;
};

// Non-persisted on purpose: camera should default to OFF on reload.
export const useCameraStore = create<CameraState>((set) => ({
  enabled: false,
  setEnabled: (v) => set({ enabled: v }),
  toggleEnabled: () => set((s) => ({ enabled: !s.enabled })),
}));
