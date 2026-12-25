/**
 * Shows a small part of Markdown: headings, paragraphs, lists, bold text, code and links.
 * Everything becomes React text, so HTML in the source is shown as written and never run.
 */
import { Fragment, type ReactNode } from "react";
import { ExternalLink } from "./parts";

const INLINE = /\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^()\s]+)\)|<(https?:\/\/[^\s>]+)>/g;

function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  let end = 0;
  for (const match of text.matchAll(INLINE)) {
    const [whole, bold, code, label, target, address] = match;
    parts.push(text.slice(end, match.index));
    if (bold) parts.push(<strong className="font-semibold">{inline(bold)}</strong>);
    else if (code) parts.push(<code className="bg-surface rounded-sm px-1 font-sans">{code}</code>);
    else parts.push(<ExternalLink url={target ?? address}>{label ?? address}</ExternalLink>);
    end = match.index + whole.length;
  }
  parts.push(text.slice(end));
  return parts.map((part, index) => <Fragment key={index}>{part}</Fragment>);
}

type Block =
  | { kind: "heading"; level: number; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "rule" };

export function parseBlocks(source: string): Block[] {
  const blocks: Block[] = [];
  let open: Extract<Block, { kind: "paragraph" | "list" }> | null = null;
  for (const line of source.split(/\r?\n/)) {
    const text = line.trim();
    const heading = /^(#{1,6})\s+(.*?)\s*#*$/.exec(text);
    const item = /^(?:([-*+])|\d+[.)])\s+(.*)$/.exec(text);
    if (!text) {
      open = null;
    } else if (heading) {
      blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      open = null;
    } else if (/^([-*_])(\s*\1){2,}$/.test(text)) {
      blocks.push({ kind: "rule" });
      open = null;
    } else if (item) {
      const ordered = item[1] === undefined;
      const last = blocks.at(-1);
      if (last?.kind === "list" && last.ordered === ordered) {
        last.items.push(item[2]);
        open = last;
      } else {
        open = { kind: "list", ordered, items: [item[2]] };
        blocks.push(open);
      }
    } else if (open?.kind === "list") {
      open.items[open.items.length - 1] += ` ${text}`;
    } else if (open) {
      open.text += ` ${text}`;
    } else {
      open = { kind: "paragraph", text };
      blocks.push(open);
    }
  }
  return blocks;
}

/** The page shows its own title, so a title at the very top of the text is left out. */
export function Markdown({ source }: { source: string }) {
  const [first, ...rest] = parseBlocks(source);
  if (!first) return null;
  const blocks = first.kind === "heading" && first.level === 1 ? rest : [first, ...rest];
  return (
    <div className="flex flex-col gap-3">
      {blocks.map((block, index) => {
        if (block.kind === "rule") return <hr key={index} className="border-line" />;
        if (block.kind === "paragraph") return <p key={index}>{inline(block.text)}</p>;
        if (block.kind === "heading") {
          const Heading = block.level <= 2 ? "h3" : "h4";
          return (
            <Heading key={index} className="mt-3 font-semibold first:mt-0">
              {inline(block.text)}
            </Heading>
          );
        }
        const List = block.ordered ? "ol" : "ul";
        return (
          <List
            key={index}
            className={`max-w-[62ch] space-y-1 pl-5 ${block.ordered ? "list-decimal" : "list-disc"}`}
          >
            {block.items.map((item, at) => (
              <li key={at}>{inline(item)}</li>
            ))}
          </List>
        );
      })}
    </div>
  );
}
