import type { ReactNode } from "react";

interface SafeMarkdownProps {
  value: string;
  className?: string;
}

type InlineToken = {
  index: number;
  length: number;
  node: ReactNode;
};

const MAX_MARKDOWN_LENGTH = 64_000;
const MAX_CODE_BLOCK_LINES = 400;

function safeExternalUrl(value: string): string | null {
  const candidate = value.trim();
  if (!candidate || candidate.length > 2048) {
    return null;
  }
  try {
    const parsed = new URL(candidate);
    if (parsed.protocol === "https:" || parsed.protocol === "http:" || parsed.protocol === "mailto:") {
      return parsed.toString();
    }
  } catch {
    return null;
  }
  return null;
}

function findInlineToken(value: string, offset: number): InlineToken | null {
  const candidates: InlineToken[] = [];
  const code = value.indexOf("`", offset);
  if (code >= 0) {
    const end = value.indexOf("`", code + 1);
    if (end > code + 1) {
      candidates.push({
        index: code,
        length: end - code + 1,
        node: <code>{value.slice(code + 1, end)}</code>
      });
    }
  }

  const link = /\[([^\]\n]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g;
  link.lastIndex = offset;
  const linkMatch = link.exec(value);
  if (linkMatch) {
    const href = safeExternalUrl(linkMatch[2]);
    candidates.push({
      index: linkMatch.index,
      length: linkMatch[0].length,
      node: href ? (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {renderInline(linkMatch[1], `${offset}-link`)}
        </a>
      ) : (
        linkMatch[0]
      )
    });
  }

  const strong = /\*\*([^*\n]+)\*\*|__([^_\n]+)__/.exec(value.slice(offset));
  if (strong) {
    const match = strong[0];
    candidates.push({
      index: offset + strong.index,
      length: match.length,
      node: <strong>{strong[1] ?? strong[2]}</strong>
    });
  }

  const emphasis = /\*([^*\n]+)\*|_([^_\n]+)_/.exec(value.slice(offset));
  if (emphasis) {
    const match = emphasis[0];
    candidates.push({
      index: offset + emphasis.index,
      length: match.length,
      node: <em>{emphasis[1] ?? emphasis[2]}</em>
    });
  }

  if (candidates.length === 0) {
    return null;
  }
  return candidates.sort((left, right) => left.index - right.index)[0];
}

function renderInline(value: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let offset = 0;
  let key = 0;
  while (offset < value.length) {
    const token = findInlineToken(value, offset);
    if (!token) {
      nodes.push(value.slice(offset));
      break;
    }
    if (token.index > offset) {
      nodes.push(value.slice(offset, token.index));
    }
    nodes.push(
      <span key={`${keyPrefix}-${key++}`} className="safe-markdown-inline-token">
        {token.node}
      </span>
    );
    offset = token.index + token.length;
  }
  return nodes;
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, "").replace(/\|$/, "");
  return trimmed.split("|").map((cell) => cell.trim());
}

function isTableDivider(line: string): boolean {
  const cells = splitTableRow(line);
  return cells.length > 0 && cells.every((cell) => /^:?-{3,}:?$/.test(cell));
}

function blockClassName(className: string | undefined): string {
  return className ? `safe-markdown ${className}` : "safe-markdown";
}

export function SafeMarkdown({ value, className }: SafeMarkdownProps) {
  const bounded = value.slice(0, MAX_MARKDOWN_LENGTH);
  const lines = bounded.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let index = 0;
  let paragraph: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length === 0) {
      return;
    }
    blocks.push(
      <p key={`paragraph-${blocks.length}`}>
        {paragraph.flatMap((line, lineIndex) => [
          ...(lineIndex > 0 ? [<br key={`break-${lineIndex}`} />] : []),
          ...renderInline(line, `paragraph-${blocks.length}-${lineIndex}`)
        ])}
      </p>
    );
    paragraph = [];
  };

  while (index < lines.length) {
    const line = lines[index];
    if (line.trim() === "") {
      flushParagraph();
      index += 1;
      continue;
    }

    const fence = line.match(/^\s*```\s*([\w-]*)\s*$/);
    if (fence) {
      flushParagraph();
      const language = fence[1] || undefined;
      const codeLines: string[] = [];
      index += 1;
      while (index < lines.length && !/^\s*```\s*$/.test(lines[index])) {
        if (codeLines.length < MAX_CODE_BLOCK_LINES) {
          codeLines.push(lines[index]);
        }
        index += 1;
      }
      if (index < lines.length) {
        index += 1;
      }
      blocks.push(
        <pre key={`code-${blocks.length}`} className="safe-markdown-code-block">
          <code className={language ? `language-${language}` : undefined}>
            {codeLines.join("\n")}
          </code>
        </pre>
      );
      continue;
    }

    const heading = line.match(/^\s*(#{1,3})\s+(.+?)\s*#*\s*$/);
    if (heading) {
      flushParagraph();
      const Heading = `h${heading[1].length}` as "h1" | "h2" | "h3";
      blocks.push(
        <Heading key={`heading-${blocks.length}`}>
          {renderInline(heading[2], `heading-${blocks.length}`)}
        </Heading>
      );
      index += 1;
      continue;
    }

    if (line.match(/^\s*>\s?/)) {
      flushParagraph();
      const quoteLines: string[] = [];
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        quoteLines.push(lines[index].replace(/^\s*>\s?/, ""));
        index += 1;
      }
      blocks.push(
        <blockquote key={`quote-${blocks.length}`}>
          {quoteLines.flatMap((quoteLine, quoteIndex) => [
            ...(quoteIndex > 0 ? [<br key={`quote-break-${quoteIndex}`} />] : []),
            ...renderInline(quoteLine, `quote-${blocks.length}-${quoteIndex}`)
          ])}
        </blockquote>
      );
      continue;
    }

    const unordered = line.match(/^\s*[-*+]\s+(.+)$/);
    const ordered = line.match(/^\s*\d+[.)]\s+(.+)$/);
    if (unordered || ordered) {
      flushParagraph();
      const items: string[] = [];
      const pattern = unordered ? /^\s*[-*+]\s+(.+)$/ : /^\s*\d+[.)]\s+(.+)$/;
      while (index < lines.length) {
        const item = lines[index].match(pattern);
        if (!item) {
          break;
        }
        items.push(item[1]);
        index += 1;
      }
      const List = unordered ? "ul" : "ol";
      blocks.push(
        <List key={`list-${blocks.length}`}>
          {items.map((item, itemIndex) => (
            <li key={`list-item-${itemIndex}`}>
              {renderInline(item, `list-${blocks.length}-${itemIndex}`)}
            </li>
          ))}
        </List>
      );
      continue;
    }

    if (line.includes("|") && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
      flushParagraph();
      const headers = splitTableRow(line);
      const rows: string[][] = [];
      index += 2;
      while (index < lines.length && lines[index].includes("|") && lines[index].trim() !== "") {
        rows.push(splitTableRow(lines[index]));
        index += 1;
      }
      blocks.push(
        <div key={`table-${blocks.length}`} className="safe-markdown-table-wrap">
          <table>
            <thead>
              <tr>
                {headers.map((header, headerIndex) => (
                  <th key={`table-head-${headerIndex}`}>
                    {renderInline(header, `table-head-${blocks.length}-${headerIndex}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={`table-row-${rowIndex}`}>
                  {headers.map((_, columnIndex) => (
                    <td key={`table-cell-${rowIndex}-${columnIndex}`}>
                      {renderInline(row[columnIndex] ?? "", `table-cell-${blocks.length}-${rowIndex}-${columnIndex}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
      continue;
    }

    paragraph.push(line);
    index += 1;
  }
  flushParagraph();

  return <div className={blockClassName(className)}>{blocks}</div>;
}

export default SafeMarkdown;
