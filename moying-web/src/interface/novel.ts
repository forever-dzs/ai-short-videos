import type { ISODateString, UUID } from "@/interface/common";
import type { NovelParseStatus } from "@/interface/enums";

export interface NovelSummary {
  id: UUID;
  filename: string;
  word_count: number;
  chapter_count: number;
}

export interface NovelChapter {
  id: UUID;
  index: number;
  title: string;
  word_count: number;
  locked?: boolean;
}

export interface Novel {
  id: UUID;
  project_id: UUID;
  title: string;
  filename: string;
  media_object_id: UUID;
  word_count: number;
  chapter_count: number;
  parse_status: NovelParseStatus;
  chapters: NovelChapter[];
  parsed_metadata: Record<string, unknown>;
  created_at: ISODateString;
  updated_at: ISODateString;
}

/** MinIO 预签名直传初始化结果；创建上传记录的最终路径待 OpenAPI 确认。 */
export interface NovelUploadInit {
  novel_id: UUID;
  media_object_id: UUID;
  upload_url: string;
  upload_method: "PUT";
  upload_headers: Record<string, string>;
  expires_at: ISODateString;
}

/** 创建上传记录所需的最小文件元数据，最终字段以 OpenAPI 为准。 */
export interface CreateNovelUploadRequest {
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256?: string | null;
}

export interface CompleteNovelUploadRequest {
  size_bytes?: number;
  content_type?: string;
  checksum?: string | null;
}
