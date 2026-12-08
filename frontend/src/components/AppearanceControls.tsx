import {
  CUSTOM_FONT_HINT,
  FONTS,
  INK_COLORS,
  useAppearanceStore,
  type FontId,
  type FontSize,
  type InkColorId,
  type Theme,
} from "@/stores/appearance";
import { cn } from "@/lib/utils";
import { Input } from "@/components/ui/input";

const THEMES: { value: Theme; label: string }[] = [
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
  { value: "system", label: "System" },
];

const SIZES: { value: FontSize; label: string }[] = [
  { value: "small", label: "S" },
  { value: "medium", label: "M" },
  { value: "large", label: "L" },
  { value: "xlarge", label: "XL" },
];

export function AppearanceControls() {
  const theme = useAppearanceStore((state) => state.theme);
  const font = useAppearanceStore((state) => state.font);
  const ink = useAppearanceStore((state) => state.ink);
  const fontSize = useAppearanceStore((state) => state.fontSize);
  const customFont = useAppearanceStore((state) => state.customFont);
  const setTheme = useAppearanceStore((state) => state.setTheme);
  const setFont = useAppearanceStore((state) => state.setFont);
  const setCustomFont = useAppearanceStore((state) => state.setCustomFont);
  const setInk = useAppearanceStore((state) => state.setInk);
  const setFontSize = useAppearanceStore((state) => state.setFontSize);

  return (
    <div className="space-y-6">
      <section>
        <h3 className="mb-2 text-sm font-medium">Theme</h3>
        <div className="flex gap-2">
          {THEMES.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setTheme(option.value)}
              className={cn(
                "rounded-md border px-3 py-1.5 text-sm transition-colors",
                theme === option.value
                  ? "border-primary bg-primary/10"
                  : "border-input hover:bg-accent",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
      </section>

      <section>
        <h3 className="mb-2 text-sm font-medium">Reading font</h3>
        <div className="space-y-1.5">
          {FONTS.map((option) => (
            <button
              key={option.id}
              type="button"
              onClick={() => setFont(option.id as FontId)}
              className={cn(
                "flex w-full items-baseline justify-between gap-3 rounded-md border px-3 py-2 text-left transition-colors",
                font === option.id
                  ? "border-primary bg-primary/10"
                  : "border-input hover:bg-accent",
              )}
            >
              <span className="text-sm" style={{ fontFamily: option.stack }}>
                {option.label}
              </span>
              <span className="text-xs text-muted-foreground">
                {option.description}
              </span>
            </button>
          ))}

          <button
            type="button"
            onClick={() => setFont("custom")}
            className={cn(
              "flex w-full items-baseline justify-between gap-3 rounded-md border px-3 py-2 text-left transition-colors",
              font === "custom"
                ? "border-primary bg-primary/10"
                : "border-input hover:bg-accent",
            )}
          >
            <span
              className="text-sm"
              style={customFont ? { fontFamily: `"${customFont}", serif` } : undefined}
            >
              {customFont ? customFont : "Your own font"}
            </span>
            <span className="text-xs text-muted-foreground">
              Any font installed on this machine
            </span>
          </button>
        </div>

        {font === "custom" ? (
          <Input
            id="custom-font"
            className="mt-2"
            value={customFont}
            onChange={(event) => setCustomFont(event.target.value)}
            placeholder={CUSTOM_FONT_HINT}
          />
        ) : null}
      </section>

      <section>
        <h3 className="mb-2 text-sm font-medium">Font colour</h3>
        <div className="flex flex-wrap gap-2">
          {INK_COLORS.map((option) => {
            const swatch =
              option.hue === null
                ? "hsl(var(--foreground))"
                : `hsl(${option.hue} 30% ${option.lightness! * 100}%)`;
            return (
              <button
                key={option.id}
                type="button"
                onClick={() => setInk(option.id as InkColorId)}
                title={option.label}
                aria-label={option.label}
                aria-pressed={ink === option.id}
                className={cn(
                  "flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors",
                  ink === option.id
                    ? "border-primary bg-primary/10"
                    : "border-input hover:bg-accent",
                )}
              >
                <span
                  className="h-3 w-3 rounded-full border border-border"
                  style={{ background: swatch }}
                />
                {option.label}
              </button>
            );
          })}
        </div>
      </section>

      <section>
        <h3 className="mb-2 text-sm font-medium">Font size</h3>
        <div className="flex gap-2">
          {SIZES.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setFontSize(option.value)}
              className={cn(
                "h-8 w-9 rounded-md border text-xs font-medium transition-colors",
                fontSize === option.value
                  ? "border-primary bg-primary/10"
                  : "border-input hover:bg-accent",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
