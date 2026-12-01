import { MarkdownEditor } from "@/components/markdown";

interface ScriptEditorProps {
  content: string;
  editing: boolean;
  onEditingChange: (editing: boolean) => void;
  onChange: (value: string) => void;
}

export const ScriptEditor = ({
  content,
  editing,
  onEditingChange,
  onChange,
}: ScriptEditorProps) => (
  <MarkdownEditor
    content={content}
    editing={editing}
    onEditingChange={onEditingChange}
    onChange={onChange}
    ariaLabel="剧本 Markdown 内容"
  />
);
