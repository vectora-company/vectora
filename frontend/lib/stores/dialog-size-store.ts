import { create } from "zustand";
import { persist } from "zustand/middleware";

interface DialogSizeState {
  sizes: Record<string, { w: number; h: number }>;
  positions: Record<string, { x: number; y: number }>;
  setSize: (key: string, size: { w: number; h: number }) => void;
  setPosition: (key: string, position: { x: number; y: number }) => void;
  getSize: (
    key: string,
    defaults: { w: number; h: number },
  ) => { w: number; h: number };
  getPosition: (key: string) => { x: number; y: number } | undefined;
}

export const useDialogSizeStore = create<DialogSizeState>()(
  persist(
    (set, get) => ({
      sizes: {},
      positions: {},
      setSize: (key, size) =>
        set((state) => ({ sizes: { ...state.sizes, [key]: size } })),
      setPosition: (key, position) =>
        set((state) => ({
          positions: { ...state.positions, [key]: position },
        })),
      getSize: (key, defaults) => get().sizes[key] ?? defaults,
      getPosition: (key) => get().positions[key],
    }),
    { name: "vectora-dialog-sizes" },
  ),
);
