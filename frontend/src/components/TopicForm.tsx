import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { ErrorNote } from "@/components/Layout";
import { Textarea } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

export function TopicForm() {
  const [topic, setTopic] = useState("");
  const [level, setLevel] = useState("beginner");
  const [lessons, setLessons] = useState(3);
  const navigate = useNavigate();
  const cache = useQueryClient();
  const create = useMutation({
    mutationFn: () => api.createTopic(topic.trim(), level, lessons),
    onSuccess: (project) => {
      void cache.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/projects/${project.id}`);
    },
  });
  return (
    <form onSubmit={(event) => {
      event.preventDefault();
      if (!create.isPending) create.mutate();
    }}>
      <fieldset disabled={create.isPending} className="space-y-4">
        <label className="block text-sm font-medium" htmlFor="topic">What do you want to understand?</label>
        <Textarea id="topic" rows={5} required maxLength={1200} value={topic}
          onChange={event => setTopic(event.target.value)}
          placeholder="Teach me how to read a balance sheet. I know basic accounting and want to compare two businesses." />
        <div className="grid grid-cols-[1fr_auto] gap-3 text-sm">
          <label>Starting level
            <select className="mt-1 block w-full rounded-md border bg-background p-2" value={level} onChange={e => setLevel(e.target.value)}>
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>
          </label>
          <label>Lessons
            <select className="mt-1 block w-full rounded-md border bg-background p-2" value={lessons} onChange={e => setLessons(Number(e.target.value))}>
              {[2, 3, 4, 5, 6].map(n => <option key={n}>{n}</option>)}
            </select>
          </label>
        </div>
        <p className="text-xs leading-relaxed text-muted-foreground">
          One request to your configured model creates the plan, short readings and examples. Fewer lessons cost fewer tokens.
        </p>
        {create.isError && <ErrorNote>{create.error.message}</ErrorNote>}
        <Button className="w-full" type="submit" disabled={topic.trim().length < 2}>
          {create.isPending ? "Writing lessons…" : "Create learning plan"}
        </Button>
      </fieldset>
    </form>
  );
}
