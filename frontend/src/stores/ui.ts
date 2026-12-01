import { create } from "zustand";

interface UiState {
  activeProjectId: number | null;
  setActiveProject: (id: number | null) => void;
}

export const useUiStore = create<UiState>((set) => ({
  activeProjectId: null,
  setActiveProject: (id) => set({ activeProjectId: id }),
}));
