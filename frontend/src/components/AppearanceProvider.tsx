import { useEffect } from "react";
import { useAppearanceStore, applyAppearance } from "@/stores/appearance";

/**
 * Keeps the document in sync with the appearance settings.
 *
 * Also listens for the system theme changing while the setting is "system".
 */
export function AppearanceProvider({ children }: { children: React.ReactNode }) {
  const theme = useAppearanceStore((state) => state.theme);
  const font = useAppearanceStore((state) => state.font);
  const ink = useAppearanceStore((state) => state.ink);
  const fontSize = useAppearanceStore((state) => state.fontSize);

  useEffect(() => {
    applyAppearance({ theme, font, ink, fontSize });
  }, [theme, font, ink, fontSize]);

  useEffect(() => {
    if (theme !== "system") return;
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => applyAppearance({ theme, font, ink, fontSize });
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [theme, font, ink, fontSize]);

  return <>{children}</>;
}
