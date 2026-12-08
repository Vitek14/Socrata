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
 * What the desktop shell knows about the backend it started.
 *
 * The shell runs the backend as a child process, so it can say whether the
 * port answers, where the backend keeps its files, and what it printed
 * before it stopped.
 */
export interface BackendStatus {
  ready: boolean;
  address: string;
  problem: string;
  data_dir: string;
  log_path: string;
  log_tail: string;
}

/**
 * The state of the backend, when running inside the desktop app.
 */
export async function desktopBackendStatus(): Promise<BackendStatus | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<BackendStatus>("backend_status");
  } catch {
    return null;
  }
}

/**
 * Ask the desktop shell to start the backend again.
 */
export async function desktopRestartBackend(): Promise<BackendStatus | null> {
  if (!isTauri()) return null;
  try {
    return await invoke<BackendStatus>("backend_restart");
  } catch {
    return null;
  }
}

/**
 * Ask the operating system for a folder.
 *
 * The web build has to browse through the backend, but inside the desktop
 * app the native dialog is right there beside us — and it is the only one
 * that sees the whole machine, mapped drives included.
 *
 * Returns null when nothing was chosen, and throws when the dialog is not
 * available (an old shell, for instance), so the caller can fall back.
 */
export async function pickFolder(defaultPath?: string): Promise<string | null> {
  if (!isTauri()) throw new Error("not running in the desktop app");

  const { open } = await import("@tauri-apps/plugin-dialog");
  const chosen = await open({
    directory: true,
    multiple: false,
    defaultPath: defaultPath || undefined,
    title: "Choose a folder",
  });

  return typeof chosen === "string" ? chosen : null;
}

/**
 * Open an address in whatever the machine uses for it.
 *
 * `window.open` does nothing inside the desktop webview — there is no tab
 * to open — so the opener plugin is used there, which hands the address to
 * the browser the machine already has.
 */
export async function openExternal(url: string): Promise<void> {
  if (!isTauri()) {
    window.open(url, "_blank", "noopener");
    return;
  }

  try {
    const { openUrl } = await import("@tauri-apps/plugin-opener");
    await openUrl(url);
  } catch {
    window.open(url, "_blank", "noopener");
  }
}

/**
 * Whether the app is running inside the desktop shell.
 */
export function isDesktop(): boolean {
  return isTauri();
}
