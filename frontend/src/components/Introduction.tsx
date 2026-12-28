import { useState } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { desktopBackendStatus } from "@/lib/desktop";
import { Button } from "@/components/ui/button";
import { MineruSetup } from "@/components/MineruSetup";

const STORAGE_KEY = "socrata-introduction-seen";

function firstVisit() {
  try { return !localStorage.getItem(STORAGE_KEY); }
  catch { return true; }
}

export function Introduction({ replay = false }: { replay?: boolean }) {
  const [open, setOpen] = useState(() => !replay && firstVisit());
  const [modelStep, setModelStep] = useState(false);
  const navigate = useNavigate();
  const desktop = useQuery({ queryKey: ["desktop-backend"], queryFn: desktopBackendStatus, enabled: open });
  const capabilities = useQuery({ queryKey: ["capabilities"], queryFn: api.getCapabilities, enabled: open });
  const folder = desktop.data?.data_dir;

  function changeOpen(next: boolean) {
    setOpen(next);
    if (next) setModelStep(false);
    else {
      try { localStorage.setItem(STORAGE_KEY, "1"); } catch { /* private browsing */ }
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      {replay && <Dialog.Trigger asChild><Button variant="outline">Setup guide</Button></Dialog.Trigger>}
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/50 backdrop-blur-sm" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[min(94vw,34rem)] -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-auto rounded-xl border bg-card p-6 text-sm text-card-foreground shadow-2xl">
          <div className="flex items-center gap-3">
            <img src="/socrata.png" alt="" className="size-12 rounded-xl" />
            <div>
              <p className="text-xs text-muted-foreground">Setup · {modelStep ? 2 : 1} of 2</p>
              <Dialog.Title className="text-xl font-semibold">{modelStep ? "Connect your AI tutor" : "Welcome to Socrata"}</Dialog.Title>
            </div>
          </div>
          <Dialog.Description className="text-muted-foreground">
            {modelStep ? "A model powers Learn a topic, tutor dialogues and AI card drafts. PDF reading and local plans work without one."
              : "Study a PDF or learn a topic from scratch. No separate Python installation is needed on desktop."}
          </Dialog.Description>
          {modelStep ? <>
            <div className="space-y-2 rounded-lg border p-4">
              <h3 className="font-semibold">Cloud · API key required</h3>
              <p>Create a key in your OpenRouter or Ollama Cloud account. In Settings, choose the matching provider, paste the key into API key and enter a model ID from its catalogue.</p>
              <p className="text-xs text-muted-foreground">Your key is stored in the local database. Cloud providers receive prompts and reading excerpts and may charge for use.</p>
            </div>
            <div className="space-y-2 rounded-lg border p-4">
              <h3 className="font-semibold">Local · usually no key</h3>
              <p>Start Ollama or llama.cpp with a model installed. Choose that provider, check the server address and press Retrieve models to select one.</p>
            </div>
            <p>Press <strong>Test connection</strong> to send a small test request, then <strong>Save changes</strong>. Return to the Library to start studying.</p>
          </> : <>
            {folder && <div className="rounded-lg bg-muted p-3 text-xs">
              <p className="font-medium">Study data and default model storage</p>
              <p className="mt-1 break-all">{folder}</p>
            </div>}
            <p><strong>Selectable PDF text:</strong> choose Built-in PDF text under Read with. No extraction models to install.</p>
            <div className="space-y-2 rounded-lg border p-3">
              <p><strong>Scans and complex pages:</strong> choose MinerU → Flash when uploading.</p>
              {capabilities.data?.mineru_available ? <p className="text-primary">MinerU is ready.</p> : capabilities.data ? <MineruSetup /> : null}
            </div>
            <p><strong>Docling:</strong> in Settings → Extraction libraries, install CPU or a compatible NVIDIA CUDA build, then restart Socrata. You only need one PDF extractor.</p>
          </>}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
            <Dialog.Close asChild><Button variant="ghost">{replay ? "Close" : "Skip setup"}</Button></Dialog.Close>
            {modelStep ? <div className="flex gap-2">
              <Button variant="outline" onClick={() => setModelStep(false)}>Back</Button>
              <Button onClick={() => { changeOpen(false); navigate("/settings#provider"); }}>Open model settings</Button>
            </div> : <Button onClick={() => setModelStep(true)}>Next: AI tutor</Button>}
          </div>
          {!replay && <p className="text-xs text-muted-foreground">Reopen this anytime in Settings → Setup guide.</p>}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
