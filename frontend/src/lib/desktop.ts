import { invoke, isTauri } from "@tauri-apps/api/core";

/**
 * The address of the backend, when running inside the desktop app.
 *
 * The web build talks to the API on its own origin; the desktop app talks to
 * a backend on the same machine.
 */
export async function desktopBackendUrl(): Promise<string | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<string>("backend_url");
  } catch {
    return null;
  }
}

/**
 * Whether the app is running inside the desktop shell.
 */
export function isDesktop(): boolean {
  return isTauri();
}
