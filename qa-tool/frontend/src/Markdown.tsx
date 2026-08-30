import { useMemo, type ReactNode } from "react";

export function Markdown({
  content,
  streaming,
}: {
  content: string;
  streaming?: boolean;
}) {
  const blocks = useMemo(() => parseBlocks(content), [content]);

  return (
    <div className="markdown space-y-2.5 text-sm leading-relaxed text-text-primary">
      {blocks.map((block, i) => {
        const isLast = i === blocks.length - 1;
        const cursor = streaming && isLast ? <span className="animate-pulse">|</span> : null;

        if (block.type === "code") {
          return (
            <pre
              key={i}
              className="overflow-x-auto rounded-lg bg-gray-50 p-3 text-xs leading-relaxed text-text-primary"
            >
              <code>{block.text}</code>
              {cursor}
            </pre>
          );
        }

        if (block.type === "heading") {
          const level = block.level ?? 1;
          const cls =
            level <= 1
              ? "text-base font-bold text-text-primary mt-3"
              : level === 2
                ? "text-sm font-bold text-text-primary mt-2"
                : "text-sm font-semibold text-text-secondary mt-1";
          return level <= 1 ? (
            <h2 key={i} className={cls}>{renderInline(block.text)}{cursor}</h2>
          ) : level === 2 ? (
            <h3 key={i} className={cls}>{renderInline(block.text)}{cursor}</h3>
          ) : (
            <h4 key={i} className={cls}>{renderInline(block.text)}{cursor}</h4>
          );
        }

        if (block.type === "list") {
          return (
            <ul key={i} className="list-disc space-y-0.5 pl-5 text-text-secondary">
              {block.items!.map((item, j) => (
                <li key={j}>
                  {renderInline(item)}
                  {cursor && j === block.items!.length - 1 ? cursor : null}
                </li>
              ))}
            </ul>
          );
        }

        if (block.type === "ordered-list") {
          return (
            <ol key={i} className="list-decimal space-y-0.5 pl-5 text-text-secondary">
              {block.items!.map((item, j) => (
                <li key={j}>
                  {renderInline(item)}
                  {cursor && j === block.items!.length - 1 ? cursor : null}
                </li>
              ))}
            </ol>
          );
        }

        if (block.type === "checkbox-list") {
          return (
            <ul key={i} className="space-y-0.5 pl-1 text-text-secondary">
              {block.items!.map((item, j) => {
                const checked = item.startsWith("[x] ");
                const text = item.replace(/^\[[ x]\] /, "");
                return (
                  <li key={j} className="flex items-start gap-2">
                    <span className={`mt-0.5 inline-block h-4 w-4 shrink-0 rounded border text-center text-xs leading-4 ${checked ? "bg-tea border-tea text-white" : "border-warm-border"}`}>
                      {checked ? "✓" : ""}
                    </span>
                    <span className={checked ? "line-through opacity-60" : ""}>
                      {renderInline(text)}
                    </span>
                  </li>
                );
              })}
            </ul>
          );
        }

        if (block.type === "table") {
          return (
            <div key={i} className="overflow-x-auto rounded-lg border border-warm-border">
              <table className="w-full text-xs">
                <thead>
                  <tr className="bg-tea-bg">
                    {block.tableHeader!.map((cell, ci) => (
                      <th
                        key={ci}
                        className="border-b border-warm-border px-3 py-2 text-left font-semibold text-tea"
                      >
                        {renderInline(cell)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {block.tableRows!.map((row, ri) => (
                    <tr key={ri} className={ri % 2 === 1 ? "bg-warm-white" : ""}>
                      {row.map((cell, ci) => (
                        <td
                          key={ci}
                          className="border-b border-warm-border/50 px-3 py-1.5 text-text-secondary"
                        >
                          {renderInline(cell)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              {cursor}
            </div>
          );
        }

        if (block.type === "blockquote") {
          return (
            <blockquote
              key={i}
              className="border-l-3 border-tea-light pl-3 text-text-secondary italic"
            >
              {renderInline(block.text)}
              {cursor}
            </blockquote>
          );
        }

        if (block.type === "hr") {
          return <hr key={i} className="border-warm-border" />;
        }

        return (
          <p key={i} className="text-text-secondary">
            {renderInline(block.text)}
            {cursor}
          </p>
        );
      })}
    </div>
  );
}

interface Block {
  type: "paragraph" | "code" | "heading" | "list" | "ordered-list" | "checkbox-list" | "table" | "blockquote" | "hr";
  text: string;
  level?: number;
  items?: string[];
  tableHeader?: string[];
  tableRows?: string[][];
}

function parseCells(line: string): string[] {
  return line
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((c) => c.trim());
}

function isTableSeparator(line: string): boolean {
  return /^\|?[\s:]*-{2,}[\s:]*(\|[\s:]*-{2,}[\s:]*)*\|?$/.test(line.trim());
}

function parseBlocks(md: string): Block[] {
  const lines = md.split("\n");
  const blocks: Block[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (line.match(/^```/)) {
      const codeLines: string[] = [];
      i++;
      while (i < lines.length && !lines[i].match(/^```/)) {
        codeLines.push(lines[i]);
        i++;
      }
      i++;
      blocks.push({ type: "code", text: codeLines.join("\n") });
      continue;
    }

    if (line.match(/^---+$/) || line.match(/^\*\*\*+$/) || line.match(/^___+$/)) {
      blocks.push({ type: "hr", text: "" });
      i++;
      continue;
    }

    const headingMatch = line.match(/^(#{1,4})\s+(.+)/);
    if (headingMatch) {
      blocks.push({ type: "heading", text: headingMatch[2], level: headingMatch[1].length });
      i++;
      continue;
    }

    if (line.match(/^\|/) && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const header = parseCells(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].match(/^\|/)) {
        rows.push(parseCells(lines[i]));
        i++;
      }
      blocks.push({ type: "table", text: "", tableHeader: header, tableRows: rows });
      continue;
    }

    if (line.match(/^\s*[-*]\s+\[[ x]\]\s/)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].match(/^\s*[-*]\s+\[[ x]\]\s/)) {
        const m = lines[i].match(/^\s*[-*]\s+(\[[ x]\]\s.*)$/);
        items.push(m ? m[1] : lines[i]);
        i++;
      }
      blocks.push({ type: "checkbox-list", text: "", items });
      continue;
    }

    if (line.match(/^\s*\d+\.\s+/)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].match(/^\s*\d+\.\s+/)) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
        i++;
      }
      blocks.push({ type: "ordered-list", text: "", items });
      continue;
    }

    if (line.match(/^\s*[-*]\s+/)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].match(/^\s*[-*]\s+/)) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
        i++;
      }
      blocks.push({ type: "list", text: "", items });
      continue;
    }

    if (line.match(/^>\s*/)) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].match(/^>\s*/)) {
        quoteLines.push(lines[i].replace(/^>\s*/, ""));
        i++;
      }
      blocks.push({ type: "blockquote", text: quoteLines.join(" ") });
      continue;
    }

    if (line.trim() === "") {
      i++;
      continue;
    }

    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() !== "" &&
      !lines[i].match(/^```|^#{1,4}\s|^---+$|^\*\*\*+$|^___+$|^\s*[-*]\s+|^\s*\d+\.\s+|^\|.*\|$|^>\s/)
    ) {
      paraLines.push(lines[i]);
      i++;
    }
    blocks.push({ type: "paragraph", text: paraLines.join(" ") });
  }

  return blocks;
}

function renderInline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const regex = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*|\[[^\]]+\]\([^)]+\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("`")) {
      parts.push(
        <code key={match.index} className="rounded bg-tea-bg px-1 py-0.5 text-tea text-xs">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("**")) {
      parts.push(<strong key={match.index}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*")) {
      parts.push(<em key={match.index}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith("[")) {
      const linkMatch = token.match(/\[([^\]]+)\]\(([^)]+)\)/);
      if (linkMatch) {
        parts.push(
          <a key={match.index} href={linkMatch[2]} className="text-tea underline" target="_blank" rel="noreferrer">
            {linkMatch[1]}
          </a>,
        );
      }
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return parts.length > 0 ? parts : [text];
}
