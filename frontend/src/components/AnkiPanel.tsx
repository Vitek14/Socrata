import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ChevronDown, Layers, X } from "lucide-react";
import { api } from "@/api/client";
import type { Flashcard, ProjectDetail } from "@/api/types";
import { ErrorNote } from "@/components/Layout";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";

interface Draft extends Flashcard { selected: boolean }
const blank = (): Draft => ({ front: "", back: "", selected: true });

// Anki can import this as Basic notes even without the AnkiConnect add-on.
function importText(deck: string, cards: Flashcard[]) {
  const field = (value: string) => `"${value.replace(/"/g, '""')}"`;
  return ["#separator:tab", "#html:false", "#notetype:Basic", `#deck:${deck}`,
    ...cards.map(card => `${field(card.front)}\t${field(card.back)}`)].join("\n");
}

export function AnkiPanel({ project }: { project: ProjectDetail }) {
  const [chapterId, setChapterId] = useState(project.chapters[0]?.id);
  const [cards, setCards] = useState<Draft[]>([blank()]);
  const [deck, setDeck] = useState(`Socrata::${project.title.replace(/[<>\r\n\t]/g, " ")}`.slice(0, 160));
  const [notice, setNotice] = useState("");
  const selected = cards.filter(card => card.selected).map(({ front, back }) => ({ front: front.trim(), back: back.trim() }));
  const valid = !!deck.trim() && selected.length > 0 && selected.every(card => card.front && card.back);
  const draft = useMutation({
    mutationFn: () => api.draftCards(chapterId),
    onSuccess: (newCards) => {
      setCards(prev => [...prev.filter(c => c.front || c.back), ...newCards.map(c => ({ ...c, selected: true }))]);
      setNotice("Review the answers before adding them to your deck.");
    },
  });
  const send = useMutation({
    mutationFn: () => api.sendCards(deck.trim(), selected),
    onSuccess: ({ added, skipped }) => setNotice(`${added} added to Anki.${skipped ? ` ${skipped} skipped (duplicate or rejected).` : ""}`),
  });
  const busy = send.isPending || draft.isPending;
  const update = (index: number, patch: Partial<Draft>) => {
    setCards(prev => prev.map((c, i) => i === index ? { ...c, ...patch } : c));
    setNotice("");
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([importText(deck.trim(), selected)], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "Socrata-Anki.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  };
  return (
    <details className="group mb-6 rounded-lg border bg-card">
      <summary className="flex cursor-pointer list-none items-center gap-3 p-4 text-sm font-medium">
        <Layers className="size-4 text-primary" /> Anki flashcards
        <span className="hidden font-normal text-muted-foreground sm:inline">Write your own or draft from a reading</span>
        <ChevronDown className="ml-auto size-4 group-open:rotate-180" />
      </summary>
      <fieldset className="min-w-0 space-y-4 border-t p-4 text-sm" disabled={busy}>
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-0 flex-1 basis-60">Reading
            <select className="mt-1 block w-full rounded-md border bg-background p-2" value={chapterId} onChange={event => setChapterId(Number(event.target.value))}>
              {project.chapters.map(c => <option key={c.id} value={c.id}>{c.index + 1}. {c.title}</option>)}
            </select>
          </label>
          <Button variant="outline" disabled={!chapterId || cards.length > 25} onClick={() => { setNotice(""); draft.mutate(); }}>
            {draft.isPending ? "Drafting…" : "Draft with AI"}
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">AI drafting sends up to 3,600 characters from this reading to your model. Manual cards use no tokens. Drafts are temporary until exported.</p>
        {draft.isError && <ErrorNote>{draft.error.message}</ErrorNote>}
        <div className="max-h-96 space-y-3 overflow-y-auto p-1">
          {cards.map((card, i) => (
            <div key={i} className="grid grid-cols-[auto_1fr_auto] items-start gap-2 sm:grid-cols-[auto_1fr_1fr_auto]">
              <input type="checkbox" aria-label={`Include card ${i + 1}`} className="mt-3 accent-primary" checked={card.selected} onChange={e => update(i, { selected: e.target.checked })} />
              <Textarea rows={2} placeholder="Question" aria-label={`Question ${i + 1}`} maxLength={500} value={card.front} onChange={e => update(i, { front: e.target.value })} />
              <Textarea className="col-start-2 sm:col-start-auto" rows={2} placeholder="Answer" aria-label={`Answer ${i + 1}`} maxLength={1600} value={card.back} onChange={e => update(i, { back: e.target.value })} />
              <Button size="icon" variant="ghost" aria-label={`Remove card ${i + 1}`} onClick={() => setCards(prev => prev.filter((_, n) => n !== i))}><X className="size-4" /></Button>
            </div>
          ))}
        </div>
        <Button size="sm" variant="outline" disabled={cards.length >= 30} onClick={() => setCards(prev => [...prev, blank()])}>+ Add card</Button>
        <div className="flex flex-wrap items-end gap-2 border-t pt-4">
          <label className="min-w-0 flex-1 basis-52">Anki deck<Input className="mt-1" value={deck} maxLength={160} onChange={e => setDeck(e.target.value)} /></label>
          <Button disabled={!valid} onClick={() => { setNotice(""); send.mutate(); }}>{send.isPending ? "Sending…" : `Send to Anki (${selected.length})`}</Button>
          <Button variant="outline" disabled={!valid} onClick={download}>Save text file</Button>
          <Button variant="ghost" disabled={!valid} onClick={async () => {
            try {
              await navigator.clipboard.writeText(importText(deck.trim(), selected));
              setNotice("Copied. Save as a UTF-8 .txt file and import in Anki.");
            } catch { setNotice("Clipboard unavailable. Use Save text file instead."); }
          }}>Copy</Button>
        </div>
        <p className="text-xs text-muted-foreground">Open Anki with AnkiConnect (add-on 2055492159) on the backend computer, or use File → Import with the saved text file. Use the Basic note type.</p>
        {send.isError && <ErrorNote>{send.error.message}</ErrorNote>}
        {notice && <p role="status" className="font-medium">{notice}</p>}
      </fieldset>
    </details>
  );
}
