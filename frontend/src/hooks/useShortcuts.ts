import { useEffect, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { FONT_SIZE_ORDER, useAppearanceStore } from "@/stores/appearance";

export interface Shortcut {
  keys: string;
  description: string;
  action: () => void;
}

/**
 * Whether the user is typing, in which case shortcuts must not fire.
 */
function isTyping(): boolean {
  const active = document.activeElement;
  if (!active) return false;
  const tag = active.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
  return (active as HTMLElement).isContentEditable;
}

/**
 * Register keyboard shortcuts.
 *
 * A shortcut is skipped while the user is typing in a field, and while a
 * modifier other than the ones the shortcut declares is held.
 */
export function useShortcuts(shortcuts: Shortcut[], enabled = true): void {
  useEffect(() => {
    if (!enabled) return;

    const onKeyDown = (event: KeyboardEvent) => {
      if (isTyping() || document.querySelector('[role="dialog"][aria-modal="true"], [role="dialog"][data-state="open"]')) return;
      // Leave browser and OS shortcuts alone.
      if (event.ctrlKey || event.metaKey || event.altKey) return;

      const key = event.key.toLowerCase();

      for (const shortcut of shortcuts) {
        const parts = shortcut.keys.toLowerCase().split("+").map((p) => p.trim());
        const wantsShift = parts.includes("shift");
        const wantsMod = parts.includes("mod");
        const wanted = parts.filter((p) => p !== "shift" && p !== "mod");

        if (wanted.length !== 1) continue;
        if (wanted[0] !== key) continue;
        if (wantsMod !== (event.ctrlKey || event.metaKey)) continue;
        // Shift is only compared when the shortcut names it.  Characters like
        // "?" need Shift on most layouts, so requiring Shift to be *absent*
        // would make them unreachable.
        if (wantsShift && !event.shiftKey) continue;

        event.preventDefault();
        shortcut.action();
        return;
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [shortcuts, enabled]);
}

/** The global navigation shortcuts, available on every screen. */
export function useGlobalShortcuts(): void {
  const navigate = useNavigate();
  const theme = useAppearanceStore((state) => state.theme);
  const setTheme = useAppearanceStore((state) => state.setTheme);
  const fontSize = useAppearanceStore((state) => state.fontSize);
  const setFontSize = useAppearanceStore((state) => state.setFontSize);

  const shortcuts = useMemo<Shortcut[]>(
    () => [
      {
        keys: "g",
        description: "Go to the library",
        action: () => navigate("/"),
      },
      {
        keys: "s",
        description: "Go to settings",
        action: () => navigate("/settings"),
      },
      {
        keys: "t",
        description: "Toggle dark mode",
        action: () => setTheme(theme === "dark" ? "light" : "dark"),
      },
      {
        keys: "?",
        description: "Show the keyboard shortcuts",
        action: () => {
          const existing = document.getElementById("socrata-shortcuts");
          if (existing) {
            existing.remove();
            return;
          }
          document.body.appendChild(createShortcutPanel());
        },
      },
      {
        keys: "+",
        description: "Increase the reading font size",
        action: () => {
          const index = FONT_SIZE_ORDER.indexOf(fontSize);
          if (index < FONT_SIZE_ORDER.length - 1) {
            setFontSize(FONT_SIZE_ORDER[index + 1]);
          }
        },
      },
      {
        keys: "=",
        description: "Increase the reading font size",
        action: () => {
          const index = FONT_SIZE_ORDER.indexOf(fontSize);
          if (index < FONT_SIZE_ORDER.length - 1) {
            setFontSize(FONT_SIZE_ORDER[index + 1]);
          }
        },
      },
      {
        keys: "-",
        description: "Decrease the reading font size",
        action: () => {
          const index = FONT_SIZE_ORDER.indexOf(fontSize);
          if (index > 0) setFontSize(FONT_SIZE_ORDER[index - 1]);
        },
      },
    ],
    [fontSize, navigate, setFontSize, setTheme, theme],
  );

  useShortcuts(shortcuts);
}

/** Build the floating shortcut reference panel. */
export function createShortcutPanel(): HTMLElement {
  const panel = document.createElement("div");
  panel.id = "socrata-shortcuts";
  panel.innerHTML = `
    <div style="
      position: fixed;
      inset: 0;
      background: hsl(24 12% 9% / 0.6);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 100;
      backdrop-filter: blur(2px);
    ">
      <div style="
        background: hsl(var(--card));
        color: hsl(var(--card-foreground));
        border: 1px solid hsl(var(--border));
        border-radius: 0.75rem;
        padding: 1.5rem 1.75rem;
        min-width: 22rem;
        box-shadow: 0 20px 50px hsl(0 0% 0% / 0.3);
        font-family: ui-sans-serif, system-ui, sans-serif;
      ">
        <h2 style="margin: 0 0 0.75rem; font-size: 1rem; font-weight: 600;">
          Keyboard shortcuts
        </h2>
        <table style="width: 100%; border-collapse: collapse; font-size: 0.875rem;">
          <tbody>
            ${SHORTCUT_ROWS.map(
              ([keys, description]) => `
              <tr>
                <td style="padding: 0.3rem 0; color: hsl(var(--muted-foreground));">
                  ${keys
                    .split("+")
                    .map(
                      (part) =>
                        `<kbd style="
                          font-family: ui-monospace, monospace;
                          font-size: 0.7rem;
                          padding: 0.15rem 0.35rem;
                          border-radius: 0.25rem;
                          border: 1px solid hsl(var(--border));
                          background: hsl(var(--muted));
                        ">${part.toUpperCase()}</kbd>`,
                    )
                    .join(" ")}
                </td>
                <td style="padding: 0.3rem 0; text-align: right;">${description}</td>
              </tr>`,
            ).join("")}
          </tbody>
        </table>
        <p style="margin: 1rem 0 0; font-size: 0.75rem; color: hsl(var(--muted-foreground));">
          Press <kbd>Esc</kbd> or click outside to close.
        </p>
      </div>
    </div>
  `;

  const close = () => panel.remove();
  panel.addEventListener("click", (event) => {
    if (event.target === panel) close();
  });
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape") {
      close();
      document.removeEventListener("keydown", onKeyDown);
    }
  };
  document.addEventListener("keydown", onKeyDown);

  return panel;
}

/** Every shortcut, used by the reference panel and the settings screen. */
export const SHORTCUT_ROWS: [string, string][] = [
  ["G", "Go to the library"],
  ["S", "Go to settings"],
  ["?", "Show this list"],
  ["N", "New project (upload a PDF)"],
  ["P", "Generate the learning plan"],
  ["R", "Start reading / continue"],
  ["F", "Open the Socratic dialogue"],
  ["G+G", "Open the gaps space"],
  ["Z", "Toggle zen mode"],
  ["T", "Toggle dark mode"],
  ["+", "Increase the reading font size"],
  ["-", "Decrease the reading font size"],
  ["Esc", "Leave zen mode / close a dialog"],
];
