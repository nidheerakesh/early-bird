/**
 * Shows the privacy policy, which arrives as Markdown. It knows headings, paragraphs, lists,
 * tables, bold, code and links. Anything else, HTML included, appears as the plain text it is.
 */
import { type ReactNode, useMemo } from "react";
import { bridge } from "@/lib/bridge";

type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "text"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "table"; head: string[]; rows: string[][] };

export function toBlocks(markdown: string): Block[] {
  const blocks: Block[] = [];
  let open: Block | null = null;
  for (const line of markdown.split(/\r?\n/)) {
    const text = line.trim();
    const heading = /^(#{1,6})\s+(.*?)\s*#*$/.exec(text);
    const item = /^(?:([-*+])|\d{1,3}[.)])\s+(.*)$/.exec(text);
    const cells = /^\|.*\|$/.test(text)
      ? text
          .slice(1, -1)
          .split("|")
          .map((cell) => cell.trim())
      : null;
    if (cells && open?.kind === "table") {
      if (!cells.every((cell) => /^:?-+:?$/.test(cell))) open.rows.push(cells);
    } else if (cells) {
      open = { kind: "table", head: cells, rows: [] };
      blocks.push(open);
    } else if (!text || /^([-*_])\1{2,}$/.test(text)) {
      open = null;
    } else if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      open = null;
    } else if (item) {
      const ordered = !item[1];
      if (open?.kind !== "list" || open.ordered !== ordered) {
        open = { kind: "list", ordered, items: [] };
        blocks.push(open);
      }
      open.items.push(item[2]);
    } else if (open?.kind === "list") {
      open.items[open.items.length - 1] += ` ${text}`;
    } else if (open?.kind === "text") {
      open.text += ` ${text}`;
    } else {
      open = { kind: "text", text };
      blocks.push(open);
    }
  }
  return blocks;
}

function inline(text: string): ReactNode[] {
  // Odd places hold what the pattern caught, even places the plain text in between.
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/).map((part, place) => {
    if (place % 2 === 0) return part;
    if (part.startsWith("**")) return <strong key={place}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`")) return <code key={place}>{part.slice(1, -1)}</code>;
    const [, label, address] = /^\[(.+)\]\((.+)\)$/.exec(part) ?? [];
    if (!/^https?:\/\//i.test(address)) return label;
    return (
      <a
        key={place}
        href={address}
        className="text-accent-strong underline"
        onClick={(event) => {
          event.preventDefault();
          void bridge.openLink(address);
        }}
      >
        {label}
      </a>
    );
  });
}

export function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => toBlocks(text), [text]);
  return (
    <div className="flex flex-col gap-3">
      {blocks.map((block, place) => {
        if (block.kind === "heading") {
          // The page already has its own title, so these start one level below.
          const Heading = block.level <= 1 ? "h2" : "h3";
          return (
            <Heading key={place} className="mt-2 font-semibold first:mt-0">
              {inline(block.text)}
            </Heading>
          );
        }
        if (block.kind === "text") return <p key={place}>{inline(block.text)}</p>;
        if (block.kind === "table") {
          return (
            <table key={place} className="border-line border-y text-left">
              <thead>
                <tr>
                  {block.head.map((cell, index) => (
                    <th key={index} scope="col" className="py-2 pr-4 font-semibold">
                      {inline(cell)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {block.rows.map((row, line) => (
                  <tr key={line} className="border-line border-t align-top">
                    {row.map((cell, index) => (
                      <td key={index} className="py-2 pr-4">
                        {inline(cell)}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          );
        }
        const List = block.ordered ? "ol" : "ul";
        return (
          <List
            key={place}
            className={`flex max-w-[62ch] flex-col gap-1 pl-5 ${block.ordered ? "list-decimal" : "list-disc"}`}
          >
            {block.items.map((item, index) => (
              <li key={index}>{inline(item)}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
