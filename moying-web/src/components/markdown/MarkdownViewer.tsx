import type { ComponentProps } from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";

export const MarkdownViewer = ({
  content,
  ...props
}: { content: string } & Omit<ComponentProps<typeof ReactMarkdown>, "children">) => (
  <article className="markdown-paper">
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeSanitize]}
      {...props}
    >
      {content}
    </ReactMarkdown>
  </article>
);
