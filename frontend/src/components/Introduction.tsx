import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";

const STORAGE_KEY = "socrata-introduction-seen";

/**
 * A short introduction, shown the first time the app is opened.
 *
 * It explains what Socrata does and where the model and the settings live,
 * then gets out of the way.  The icon area is a placeholder for the app's
 * own artwork.
 */
export function Introduction() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    try {
      if (!window.localStorage.getItem(STORAGE_KEY)) setOpen(true);
    } catch {
      /* storage may be unavailable; showing it once more is harmless */
    }
  }, []);

  const close = () => {
    setOpen(false);
    try {
      window.localStorage.setItem(STORAGE_KEY, "1");
    } catch {
      /* nothing to do */
    }
  };

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="socrata-intro-title"
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-border bg-card p-6 shadow-2xl">
        <div className="mb-5 flex flex-col items-center text-center">
          {/* Placeholder for the app icon. */}
          <div className="mb-4 flex h-20 w-20 items-center justify-center rounded-2xl border-2 border-dashed border-border bg-muted/40">
            <svg
              viewBox="0 0 24 24"
              className="h-10 w-10 text-muted-foreground/60"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.5"
              aria-hidden="true"
            >
              <path
                d="M12 3v18M5 8l7-5 7 5M5 16l7 5 7-5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>

          <h2
            id="socrata-intro-title"
            className="text-xl font-semibold tracking-tight"
          >
            Welcome to Socrata
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">
            A study companion that questions you instead of lecturing you.
          </p>
        </div>

        <div className="space-y-4 text-sm">
          <p>
            Upload a paper or a book chapter. Socrata reads it, works out how
            to study it, and then asks you probing questions about each part
            to find out what you actually understood.
          </p>

          <ol className="space-y-2 text-muted-foreground">
            <li className="flex gap-2">
              <span className="font-medium text-foreground">1.</span>
              <span>
                <strong className="text-foreground">Upload</strong> a PDF. Drop
                it on the library page, or hold Shift while dropping it to
                choose the extraction model for that document.
              </span>
            </li>
            <li className="flex gap-2">
              <span className="font-medium text-foreground">2.</span>
              <span>
                <strong className="text-foreground">Plan</strong> your study
                sessions from the document&rsquo;s structure.
              </span>
            </li>
            <li className="flex gap-2">
              <span className="font-medium text-foreground">3.</span>
              <span>
                <strong className="text-foreground">Read</strong> a chapter, then
                answer the tutor&rsquo;s questions in your own words.
              </span>
            </li>
            <li className="flex gap-2">
              <span className="font-medium text-foreground">4.</span>
              <span>
                <strong className="text-foreground">Review</strong> what you
                did not get — every gap is collected for you.
              </span>
            </li>
          </ol>

          <div className="rounded-md border border-border bg-muted/40 p-3">
            <p className="font-medium">Before you start</p>
            <p className="mt-1 text-muted-foreground">
              Socrata needs a language model. Point it at a local
              llama.cpp or Ollama server, or use a cloud provider. Everything
              is configured in{" "}
              <Link
                to="/settings"
                onClick={close}
                className="font-medium text-primary underline underline-offset-2"
              >
                Settings
              </Link>
              .
            </p>
          </div>
        </div>

        <div className="mt-6 flex justify-end">
          <Button onClick={close}>Get started</Button>
        </div>
      </div>
    </div>
  );
}
