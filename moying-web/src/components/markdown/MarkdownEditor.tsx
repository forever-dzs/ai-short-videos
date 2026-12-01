import { EditOutlined, EyeOutlined } from "@ant-design/icons";
import { Segmented } from "antd";
import { MarkdownViewer } from "@/components/markdown/MarkdownViewer";

interface MarkdownEditorProps {
  content: string;
  editing: boolean;
  onChange: (content: string) => void;
  onEditingChange: (editing: boolean) => void;
  ariaLabel: string;
  title?: string;
  editingTitle?: string;
  className?: string;
}

export const MarkdownEditor = ({
  content,
  editing,
  onChange,
  onEditingChange,
  ariaLabel,
  title = "安全预览",
  editingTitle = "Markdown 编辑",
  className,
}: MarkdownEditorProps) => (
  <section className={["editor-surface", className].filter(Boolean).join(" ")}>
    <div className="editor-surface-head">
      <div>
        <span className="editor-dot" />
        <span>{editing ? editingTitle : title}</span>
      </div>
      <Segmented
        value={editing ? "edit" : "preview"}
        options={[
          { label: "预览", value: "preview", icon: <EyeOutlined /> },
          { label: "编辑", value: "edit", icon: <EditOutlined /> },
        ]}
        onChange={(value) => onEditingChange(value === "edit")}
      />
    </div>
    {editing ? (
      <textarea
        className="markdown-editor"
        value={content}
        onChange={(event) => onChange(event.target.value)}
        spellCheck={false}
        aria-label={ariaLabel}
      />
    ) : (
      <MarkdownViewer content={content} />
    )}
  </section>
);
