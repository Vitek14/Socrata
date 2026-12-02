import { create } from "zustand";

const STORAGE_KEY = "socrata-backend-url";

/**
 * The address the frontend uses to reach the backend.
 *
 * In the browser it is normally the same origin (nginx proxies /api), but a
 * desktop build talks to a backend on the same machine over 127.0.0.1, so the
 * address is configurable.
 */
export interface BackendState {
  baseUrl: string;
  setBaseUrl: (url: string) => void;
  reset: () => void;
}

function readStored(): string {
  if (typeof window === "undefined") return "";
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export const useBackendStore = create<BackendState>((set) => ({
  baseUrl: readStored(),

  setBaseUrl: (url) => {
    const trimmed = url.trim().replace(/\/+$/, "");
    try {
      window.localStorage.setItem(STORAGE_KEY, trimmed);
    } catch {
      /* storage may be unavailable */
    }
    set({ baseUrl: trimmed });
  },

  reset: () => {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      /* storage may be unavailable */
    }
    set({ baseUrl: "" });
  },
}));
