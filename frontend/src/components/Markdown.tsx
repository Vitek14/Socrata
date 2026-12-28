import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import "katex/dist/katex.min.css";
import { assetUrl } from "@/api/client";
import { cn } from "@/lib/utils";

/**
 * Render Markdown (GFM) with the app's typography.
 *
 * The parsed document is Markdown already, so the reading view renders it
 * instead of showing raw text with `##` in it.
 */
export function Markdown({
  children,
  className,
}: {
  children: string;
  className?: string;
}) {
  // The parser emits HTML comments as placeholders.  Figures are shown
  // separately below the text, so those are dropped — but a formula it
  // could not decode is worth saying out loud instead of deleting, or the
  // paragraph simply reads as if a clause went missing.
  const source = (children ?? "")
    .replace(
      /<!--\s*formula-not-decoded\s*-->/g,
      '`formula not decoded`',
    )
    .replace(/<!--[\s\S]*?-->/g, "");

  return (
    <div className={cn("markdown", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeKatex]}
        components={{
          h1: ({ children: content }) => (
            <h1 className="mb-3 mt-6 text-xl font-semibold first:mt-0">{content}</h1>
          ),
          h2: ({ children: content }) => (
            <h2 className="mb-2 mt-6 border-b border-border pb-1 text-lg font-semibold first:mt-0">
              {content}
            </h2>
          ),
          h3: ({ children: content }) => (
            <h3 className="mb-1.5 mt-5 text-base font-semibold first:mt-0">{content}</h3>
          ),
          h4: ({ children: content }) => (
            <h4 className="mb-1 mt-4 text-sm font-semibold">{content}</h4>
          ),
          p: ({ children: content }) => (
            <p className="mb-3 leading-relaxed">{content}</p>
          ),
          ul: ({ children: content }) => (
            <ul className="mb-3 list-disc space-y-1 pl-6">{content}</ul>
          ),
          ol: ({ children: content }) => (
            <ol className="mb-3 list-decimal space-y-1 pl-6">{content}</ol>
          ),
          li: ({ children: content }) => <li className="leading-relaxed">{content}</li>,
          blockquote: ({ children: content }) => (
            <blockquote className="mb-3 border-l-2 border-border pl-4 italic text-muted-foreground">
              {content}
            </blockquote>
          ),
          code: ({ className: codeClass, children: content }) => {
            if (content === "formula not decoded") return <span className="formula-missing">{content}</span>;
            const isBlock = codeClass?.startsWith("language-");
            if (isBlock) {
              return (
                <pre className="mb-3 overflow-x-auto rounded-md bg-muted p-3 text-xs">
                  <code>{content}</code>
                </pre>
              );
            }
            return (
              <code className="rounded bg-muted px-1 py-0.5 text-[0.85em]">{content}</code>
            );
          },
          pre: ({ children: content }) => (
            <pre className="mb-3 overflow-x-auto rounded-md bg-muted p-3 text-xs">{content}</pre>
          ),
          table: ({ children: content }) => (
            <div className="mb-4 overflow-x-auto">
              <table className="w-full border-collapse text-sm">{content}</table>
            </div>
          ),
          th: ({ children: content }) => (
            <th className="border border-border bg-muted px-2 py-1 text-left font-semibold">
              {content}
            </th>
          ),
          td: ({ children: content }) => (
            <td className="border border-border px-2 py-1 align-top">{content}</td>
          ),
          a: ({ href, children: content }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="text-primary underline underline-offset-2"
            >
              {content}
            </a>
          ),
          img: ({ src, alt }) => typeof src === "string" && src.startsWith("/media/") ? (
            <img
              // Whatever the backend serves has to be asked of the backend.
              src={typeof src === "string" ? assetUrl(src) : src}
              alt={alt ?? ""}
              className="mb-3 max-w-full rounded-md"
            />
          ) : <span>{alt}</span>,
          hr: () => <hr className="my-5 border-border" />,
        }}
      >
        {source}
      </ReactMarkdown>
    </div>
  );
}
