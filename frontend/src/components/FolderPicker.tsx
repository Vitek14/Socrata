import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface BrowseResult {
  path: string;
  parent: string | null;
  directories: { name: string; path: string }[];
  files: { name: string; path: string }[];
}

/**
 * Pick a folder on the machine the backend runs on.
 *
 * The browser cannot reach the file system, so the backend is asked what is
 * in each folder.  The path can also be typed directly, which is what a
 * desktop build would fill in from a native dialog.
 */
export function FolderPicker({
  id,
  label,
  value,
  onChange,
  placeholder,
  hint,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (path: string) => void;
  placeholder: string;
  hint?: string;
}) {
  const [open, setOpen] = useState(false);
  const [browsePath, setBrowsePath] = useState("");

  const listing = useQuery({
    queryKey: ["browse", browsePath],
    queryFn: () =>
      request<BrowseResult>(
        `/api/settings/browse${browsePath ? `?path=${encodeURIComponent(browsePath)}` : ""}`,
      ),
    enabled: open,
  });

  return (
    <div className="space-y-1.5">
      <label className="text-sm font-medium" htmlFor={id}>
        {label}
      </label>
      <div className="flex gap-2">
        <Input
          id={id}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder={placeholder}
        />
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setBrowsePath(value);
            setOpen((current) => !current);
          }}
        >
          {open ? "Close" : "Browse"}
        </Button>
      </div>
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}

      {open ? (
        <div className="rounded-md border border-border">
          <div className="flex items-center gap-2 border-b border-border px-2 py-1.5">
            <button
              type="button"
              className="text-xs text-muted-foreground hover:text-foreground disabled:opacity-40"
              disabled={!listing.data?.parent}
              onClick={() => setBrowsePath(listing.data?.parent ?? "")}
            >
              ← up
            </button>
            <span className="truncate font-mono text-xs">
              {listing.data?.path || "This machine"}
            </span>
          </div>
          <div className="max-h-48 overflow-y-auto">
            {listing.isLoading ? (
              <p className="px-2 py-2 text-xs text-muted-foreground">Loading…</p>
            ) : listing.isError ? (
              <p className="px-2 py-2 text-xs text-red-600">
                {(listing.error as Error).message}
              </p>
            ) : (listing.data?.directories.length ?? 0) === 0 ? (
              <p className="px-2 py-2 text-xs text-muted-foreground">
                No sub-folders here.
              </p>
            ) : (
              <ul>
                {listing.data?.directories.map((entry) => (
                  <li key={entry.path}>
                    <button
                      type="button"
                      className="block w-full truncate px-2 py-1 text-left text-sm hover:bg-accent"
                      onClick={() => setBrowsePath(entry.path)}
                    >
                      {entry.name}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="flex gap-2 border-t border-border px-2 py-1.5">
            <Button
              type="button"
              size="sm"
              disabled={!listing.data?.path}
              onClick={() => {
                if (listing.data?.path) onChange(listing.data.path);
                setOpen(false);
              }}
            >
              Use this folder
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                onChange("");
                setOpen(false);
              }}
            >
              Clear
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** A small fetch wrapper so the query stays declarative. */
async function request<T>(path: string): Promise<T> {
  const response = await fetch(path);
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      if (typeof body?.detail === "string") detail = body.detail;
    } catch {
      /* keep the default */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}
