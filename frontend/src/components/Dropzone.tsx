import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { useDropTarget } from "@/lib/useDropTarget";

export interface DroppedFile {
  file: File;
  /** True when the user held Shift, which asks for the advanced panel. */
  advanced: boolean;
}

/** A dropped file is one we can parse. */
export function isPdf(file: File): boolean {
  return file.name.toLowerCase().endsWith(".pdf");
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
  children,
}: {
  onDrop: (dropped: DroppedFile) => void;
  disabled?: boolean;
  className?: string;
  children?: ReactNode;
}) {
  const { over, handlers } = useDropTarget({
    onFile: (file, advanced) => onDrop({ file, advanced }),
    accepts: isPdf,
    disabled,
  });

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
      {...handlers}
    >
      {children ?? (
        <>
          <p className="text-sm font-medium">
            {over ? "Drop to upload" : "Drag a PDF here"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Hold <kbd>Shift</kbd> while dropping to open the advanced settings
          </p>
        </>
      )}
    </div>
  );
}
