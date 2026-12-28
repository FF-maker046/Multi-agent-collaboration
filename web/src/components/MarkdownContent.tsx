import { Check, Copy } from "lucide-react";
import { Fragment, useState, type ReactNode } from "react";

interface Props {
  content: string;
}

type BlockNode =
  | { type: "code"; lang: string; code: string }
  | { type: "heading"; level: number; text: string }
  | { type: "ul"; items: string[] }
  | { type: "ol"; items: string[] }
  | { type: "quote"; lines: string[] }
  | { type: "hr" }
  | { type: "paragraph"; lines: string[] };

const INLINE_TOKEN_RE = /(`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\((https?:\/\/[^\s)]+)\))/g;

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  INLINE_TOKEN_RE.lastIndex = 0;

  while ((match = INLINE_TOKEN_RE.exec(text)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    const key = `${keyPrefix}_${match.index}`;
    if (token.startsWith("`") && token.endsWith("`")) {
      nodes.push(
        <code key={key} className="md-inline-code">
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("**") && token.endsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else {
      const linkMatch = token.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
      if (linkMatch) {
        nodes.push(
          <a
            key={key}
            className="md-link"
            href={linkMatch[2]}
            target="_blank"
            rel="noopener noreferrer"
          >
            {linkMatch[1]}
          </a>
        );
      } else {
        nodes.push(token);
      }
    }
    lastIndex = match.index + token.length;
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }
  return nodes;
}

function parseBlocks(source: string): BlockNode[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: BlockNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    // 围栏代码块 ```lang ... ```（兼容未闭合围栏）
    const fenceMatch = line.match(/^\s*```([^\s`]*)\s*$/);
    if (fenceMatch) {
      const lang = (fenceMatch[1] || "text").trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !/^\s*```\s*$/.test(lines[i])) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length && /^\s*```\s*$/.test(lines[i])) {
        i += 1;
      }
      blocks.push({ type: "code", lang, code: codeLines.join("\n") });
      continue;
    }

    // 空行跳过
    if (!line.trim()) {
      i += 1;
      continue;
    }

    // 水平分割线
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
      blocks.push({ type: "hr" });
      i += 1;
      continue;
    }

    // 标题 # ~ ####
    const headingMatch = line.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      blocks.push({
        type: "heading",
        level: headingMatch[1].length,
        text: headingMatch[2].trim(),
      });
      i += 1;
      continue;
    }

    // 引用块 >
    if (/^\s*>\s?/.test(line)) {
      const quoteLines: string[] = [];
      while (i < lines.length && /^\s*>\s?/.test(lines[i])) {
        quoteLines.push(lines[i].replace(/^\s*>\s?/, ""));
        i += 1;
      }
      blocks.push({ type: "quote", lines: quoteLines });
      continue;
    }

    // 无序列表 - / *
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
        i += 1;
      }
      blocks.push({ type: "ul", items });
      continue;
    }

    // 有序列表 1.
    if (/^\s*\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+\.\s+/, ""));
        i += 1;
      }
      blocks.push({ type: "ol", items });
      continue;
    }

    // 普通段落
    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^\s*```/.test(lines[i]) &&
      !/^\s*([-*_])\1{2,}\s*$/.test(lines[i]) &&
      !/^(#{1,4})\s+/.test(lines[i]) &&
      !/^\s*>\s?/.test(lines[i]) &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i])
    ) {
      paraLines.push(lines[i]);
      i += 1;
    }
    blocks.push({ type: "paragraph", lines: paraLines });
  }

  return blocks;
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // 忽略剪贴板权限拒绝
    }
  };

  return (
    <div className="md-codeblock">
      <div className="md-code-head">
        <span className="md-code-lang">{lang || "text"}</span>
        <button
          type="button"
          className="md-copy-btn"
          onClick={() => void handleCopy()}
          title="复制代码"
        >
          {copied ? <Check size={11} /> : <Copy size={11} />}
          <span>{copied ? "已复制" : "复制"}</span>
        </button>
      </div>
      <pre className="md-code-pre">
        <code>{code}</code>
      </pre>
    </div>
  );
}

/**
 * 原创零依赖轻量安全 Markdown 渲染组件（不使用 dangerouslySetInnerHTML）。
 * 保持 Zinc 极简工程风格，支持标题、列表、引用、行内代码、加粗、安全链接及可一键复制的代码块。
 */
export function MarkdownContent({ content }: Props) {
  const blocks = parseBlocks(content || "");
  if (blocks.length === 0) return null;

  return (
    <div className="md-content">
      {blocks.map((block, idx) => {
        const key = `b_${idx}`;
        if (block.type === "code") {
          return <CodeBlock key={key} lang={block.lang} code={block.code} />;
        }
        if (block.type === "hr") {
          return <hr key={key} className="md-hr" />;
        }
        if (block.type === "heading") {
          const cls = `md-heading md-h${block.level}`;
          return (
            <div key={key} className={cls}>
              {renderInline(block.text, key)}
            </div>
          );
        }
        if (block.type === "quote") {
          return (
            <blockquote key={key} className="md-quote">
              {block.lines.map((ln, li) => (
                <Fragment key={`${key}_q_${li}`}>
                  {li > 0 && <br />}
                  {renderInline(ln, `${key}_q_${li}`)}
                </Fragment>
              ))}
            </blockquote>
          );
        }
        if (block.type === "ul") {
          return (
            <ul key={key} className="md-list">
              {block.items.map((item, li) => (
                <li key={`${key}_ul_${li}`}>{renderInline(item, `${key}_ul_${li}`)}</li>
              ))}
            </ul>
          );
        }
        if (block.type === "ol") {
          return (
            <ol key={key} className="md-list ordered">
              {block.items.map((item, li) => (
                <li key={`${key}_ol_${li}`}>{renderInline(item, `${key}_ol_${li}`)}</li>
              ))}
            </ol>
          );
        }
        return (
          <p key={key} className="md-p">
            {block.lines.map((ln, li) => (
              <Fragment key={`${key}_p_${li}`}>
                {li > 0 && <br />}
                {renderInline(ln, `${key}_p_${li}`)}
              </Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}
