import { useCallback, useRef, useState } from "react";
import type { DragEvent } from "react";

/**
 * Accept files dropped onto an element.
 *
 * Tauri replaces WebView2's drag and drop handler, so a drop never reaches
 * the page unless `dragDropEnabled` is off in the window configuration; with
 * it off, this is plain HTML5 drag and drop again.
 *
 * A file dropped anywhere else in the window would otherwise make the webview
 * navigate to the file and replace the app, so the caller spreads these
 * handlers over a wide area, and `App` swallows whatever is left.
 */
export function useDropTarget({
  onFile,
  onEmpty,
  accepts,
  disabled,
}: {
  onFile: (file: File, advanced: boolean) => void;
  /**
   * Called when a drop carried no file at all.
   *
   * WebKitGTK — the webview on Linux — does not hand over the files of a
   * dropped file, only the fact that something was dropped.  Without this
   * the drop is silently lost; the caller can open the file picker instead.
   */
  onEmpty?: (advanced: boolean) => void;
  /** Whether a dropped file is one we want. */
  accepts?: (file: File) => boolean;
  disabled?: boolean;
}) {
  const [over, setOver] = useState(false);
  // Dragging over a child fires dragleave on the parent, so the depth is
  // counted rather than assumed.
  const depth = useRef(0);

  const reset = useCallback(() => {
    depth.current = 0;
    setOver(false);
  }, []);

  const onDragEnter = useCallback(
    (event: DragEvent) => {
      if (disabled) return;
      event.preventDefault();
      depth.current += 1;
      setOver(true);
    },
    [disabled],
  );

  const onDragOver = useCallback(
    (event: DragEvent) => {
      if (disabled) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
    },
    [disabled],
  );

  const onDragLeave = useCallback(
    (event: DragEvent) => {
      if (disabled) return;
      event.preventDefault();
      depth.current -= 1;
      if (depth.current <= 0) reset();
    },
    [disabled, reset],
  );

  const onDrop = useCallback(
    (event: DragEvent) => {
      event.preventDefault();
      reset();
      if (disabled) return;

      // The inner drop target has had its turn; the page around it does
      // not need the same file again.
      event.stopPropagation();

      const file = event.dataTransfer.files?.[0];
      if (!file) {
        onEmpty?.(event.shiftKey);
        return;
      }
      if (accepts && !accepts(file)) return;

      onFile(file, event.shiftKey);
    },
    [accepts, disabled, onFile, onEmpty, reset],
  );

  return {
    over,
    handlers: { onDragEnter, onDragOver, onDragLeave, onDrop },
  };
}
