import { useCallback, useRef, useState } from "react";
import { cn } from "@/lib/utils";

export interface DroppedFile {
  file: File;
  /** True when the user held Shift, which asks for the advanced panel. */
  advanced: boolean;
}

/**
 * A drop zone for PDFs.
 *
 * Dropping a file while holding Shift flags it as "advanced", so the caller
 * can show the per-document settings before starting the upload.
 */
export function Dropzone({
  onDrop,
  disabled,
  className,
}: {
  onDrop: (dropped: DroppedFile) => void;
  disabled?: boolean;
  className?: string;
}) {
  const [over, setOver] = useState(false);
  const depth = useRef(0);

  const handleDrop = useCallback(
    (event: React.DragEvent) => {
      event.preventDefault();
      depth.current = 0;
      setOver(false);
      if (disabled) return;

      const file = event.dataTransfer.files?.[0];
      if (!file) return;
      if (!file.name.toLowerCase().endsWith(".pdf")) return;

      onDrop({ file, advanced: event.shiftKey });
    },
    [disabled, onDrop],
  );

  return (
    <div
      className={cn(
        "rounded-lg border-2 border-dashed px-4 py-6 text-center transition-colors",
        over
          ? "border-primary bg-primary/5"
          : "border-border hover:border-primary/50",
        disabled && "pointer-events-none opacity-50",
        className,
      )}
      onDragEnter={(event) => {
        event.preventDefault();
        depth.current += 1;
        setOver(true);
      }}
      onDragOver={(event) => {
        event.preventDefault();
        event.dataTransfer.dropEffect = "copy";
      }}
      onDragLeave={(event) => {
        event.preventDefault();
        depth.current -= 1;
        if (depth.current <= 0) {
          depth.current = 0;
          setOver(false);
        }
      }}
      onDrop={handleDrop}
    >
      <p className="text-sm font-medium">
        {over ? "Drop to upload" : "Drag a PDF here"}
      </p>
      <p className="mt-1 text-xs text-muted-foreground">
        Hold <kbd>Shift</kbd> while dropping to open the advanced settings
      </p>
    </div>
  );
}
