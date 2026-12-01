import { LockOutlined } from "@ant-design/icons";
import { Empty } from "antd";
import type { Novel } from "@/interface/novel";
import { formatWordCount } from "@/utils/format";

export const NovelChapterPreview = ({ novel }: { novel: Novel | null }) => {
  if (!novel) {
    return (
      <div className="chapter-panel">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="上传并解析小说后显示章节"
        />
      </div>
    );
  }
  return (
    <div className="chapter-panel">
      <div className="chapter-panel-head">
        <div>
          <h3>{novel.filename}</h3>
          <span>
            {formatWordCount(novel.word_count)} · 共 {novel.chapter_count} 章
          </span>
        </div>
        <span className="tag-soft">{novel.parse_status === "PARSED" ? "解析完成" : "解析中"}</span>
      </div>
      <div className="chapter-list">
        {novel.chapters.map((chapter) => (
          <div className="chapter-row" key={chapter.index}>
            <span className="chapter-index">{String(chapter.index).padStart(2, "0")}</span>
            <span>{chapter.title}</span>
            {chapter.locked && <LockOutlined className="chapter-lock" />}
            <span className="chapter-words">{formatWordCount(chapter.word_count)}</span>
          </div>
        ))}
      </div>
    </div>
  );
};
