import { MarkdownEditor } from "@/components/markdown";

interface EpisodeEditorProps {
  content: string;
  editing: boolean;
  onChange: (content: string) => void;
  onEditingChange: (editing: boolean) => void;
}

export const EpisodeEditor = ({
  content,
  editing,
  onChange,
  onEditingChange,
}: EpisodeEditorProps) => (
  <MarkdownEditor
    content={content}
    editing={editing}
    onEditingChange={onEditingChange}
    onChange={onChange}
    ariaLabel="单集 Markdown 内容"
    title="单集 Markdown"
    className="episode-editor"
  />
);
