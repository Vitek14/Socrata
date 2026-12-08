import { create } from "zustand";

export type Theme = "light" | "dark" | "system";

/**
 * Reading fonts.  All of them are stacks of fonts already present on the
 * machine, so nothing is downloaded and nothing has to be bundled.
 */
export const FONTS = [
  {
    id: "sans",
    label: "Sans serif",
    description: "The system UI font — neutral and compact",
    stack: 'ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
  },
  {
    id: "serif",
    label: "Serif",
    description: "Book-like — easier on the eyes for long chapters",
    stack: 'ui-serif, Georgia, Cambria, "Times New Roman", Times, serif',
  },
  {
    id: "mono",
    label: "Monospace",
    description: "Fixed width — good for papers full of notation",
    stack: 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace',
  },
  {
    id: "humanist",
    label: "Humanist",
    description: "A warmer, rounder sans for prose",
    stack: 'Candara, Optima, "Trebuchet MS", "Segoe UI", sans-serif',
  },
  {
    id: "scholar",
    label: "Scholar",
    description: "A traditional reading face",
    stack: '"Palatino Linotype", Palatino, "Book Antiqua", "Iowan Old Style", Georgia, serif',
  },
] as const;

export type FontId = (typeof FONTS)[number]["id"] | "custom";

/** A font name the user typed, used when the font is "custom". */
export const CUSTOM_FONT_HINT = 'Any font installed here, e.g. "Literata"';

/**
 * Ink colours for the reading surface.  Each one is a hue and lightness, so
 * the same value works in both light and dark mode.
 */
export const INK_COLORS = [
  { id: "default", label: "Default", hue: null, lightness: null },
  { id: "warm", label: "Warm", hue: 30, lightness: 0.34 },
  { id: "sepia", label: "Sepia", hue: 38, lightness: 0.36 },
  { id: "olive", label: "Olive", hue: 90, lightness: 0.32 },
  { id: "green", label: "Green", hue: 150, lightness: 0.32 },
  { id: "blue", label: "Blue", hue: 215, lightness: 0.42 },
  { id: "violet", label: "Violet", hue: 275, lightness: 0.42 },
] as const;

export type InkColorId = (typeof INK_COLORS)[number]["id"];

export type FontSize = "small" | "medium" | "large" | "xlarge";

/** Font sizes from smallest to largest, for stepping through them. */
export const FONT_SIZE_ORDER: FontSize[] = ["small", "medium", "large", "xlarge"];

const FONT_SIZES: Record<FontSize, string> = {
  small: "0.9rem",
  medium: "1rem",
  large: "1.125rem",
  xlarge: "1.3rem",
};

const STORAGE_KEY = "socrata-appearance";

export interface AppearanceState {
  theme: Theme;
  font: FontId;
  /** The family used when `font` is "custom". */
  customFont: string;
  ink: InkColorId;
  fontSize: FontSize;
  setTheme: (theme: Theme) => void;
  setFont: (font: FontId) => void;
  setCustomFont: (font: string) => void;
  setInk: (ink: InkColorId) => void;
  setFontSize: (size: FontSize) => void;
  reset: () => void;
}

function readStored(): Partial<{
  theme: Theme;
  font: FontId;
  customFont: string;
  ink: InkColorId;
  fontSize: FontSize;
}> {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    return raw ? (JSON.parse(raw) as never) : {};
  } catch {
    return {};
  }
}

function persist(state: AppearanceState): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({
        theme: state.theme,
        font: state.font,
        customFont: state.customFont,
        ink: state.ink,
        fontSize: state.fontSize,
      }),
    );
  } catch {
    /* storage may be unavailable; the theme still applies for this session */
  }
}

const stored = readStored();

export const useAppearanceStore = create<AppearanceState>((set, get) => ({
  theme: stored.theme ?? "system",
  font: stored.font ?? "serif",
  customFont: stored.customFont ?? "",
  ink: stored.ink ?? "default",
  fontSize: stored.fontSize ?? "medium",

  setTheme: (theme) => {
    set({ theme });
    persist(get());
  },
  setFont: (font) => {
    set({ font });
    persist(get());
  },
  setCustomFont: (customFont: string) => {
    set({ customFont });
    persist(get());
  },
  setInk: (ink) => {
    set({ ink });
    persist(get());
  },
  setFontSize: (fontSize) => {
    set({ fontSize });
    persist(get());
  },
  reset: () => {
    set({
      theme: "system",
      font: "serif",
      customFont: "",
      ink: "default",
      fontSize: "medium",
    });
    persist(get());
  },
}));

/**
 * Apply the appearance to the document.
 *
 * The theme sets the `dark` class on <html> (Tailwind reads it), the font
 * sets a CSS variable used by the reading surface, and the ink colour sets
 * the reading text colour.
 */
export function applyAppearance(state: {
  theme: Theme;
  font: FontId;
  customFont?: string;
  ink: InkColorId;
  fontSize: FontSize;
}): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;

  const prefersDark =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  const dark = state.theme === "dark" || (state.theme === "system" && prefersDark);
  root.classList.toggle("dark", dark);

  const custom = (state.customFont ?? "").trim();
  const stack =
    state.font === "custom" && custom
      ? `"${custom}", ${FONTS[0].stack}`
      : (FONTS.find((entry) => entry.id === state.font)?.stack ?? FONTS[0].stack);
  root.style.setProperty("--reading-font", stack);
  root.style.setProperty("--reading-size", FONT_SIZES[state.fontSize] ?? FONT_SIZES.medium);

  const ink = INK_COLORS.find((entry) => entry.id === state.ink);
  if (ink && ink.hue !== null && ink.lightness !== null) {
    root.style.setProperty(
      "--reading-ink",
      `hsl(${ink.hue} 30% ${dark ? 78 : ink.lightness * 100}%)`,
    );
    root.style.setProperty("--reading-ink-muted", `hsl(${ink.hue} 22% 55%)`);
  } else {
    root.style.removeProperty("--reading-ink");
    root.style.removeProperty("--reading-ink-muted");
  }
}
