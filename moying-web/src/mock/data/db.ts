import type { Asset, AssetVersion } from "@/interface/asset";
import type { CostRecord } from "@/interface/cost";
import type { Episode, EpisodeVersion } from "@/interface/episode";
import type { Job } from "@/interface/job";
import type { ModelConfig } from "@/interface/modelConfig";
import type { Novel } from "@/interface/novel";
import type { Project } from "@/interface/project";
import type { Script } from "@/interface/script";
import type { Shot, ShotAssetRef, ShotVersion } from "@/interface/shot";
import type { EpisodeVideo, VideoGenerationBatch, VideoSegment } from "@/interface/video";
import type { User } from "@/interface/auth";
import type { ModelType } from "@/interface/enums";

export const DEMO_PHONE = "13800000000";
export const DEMO_PASSWORD = "moying123";

export interface MockDatabase {
  user: User;
  projects: Project[];
  novels: Novel[];
  scripts: Script[];
  episodes: Episode[];
  episode_versions: EpisodeVersion[];
  shots: Shot[];
  shot_versions: ShotVersion[];
  assets: Asset[];
  asset_versions: AssetVersion[];
  videos: VideoSegment[];
  episode_videos: EpisodeVideo[];
  video_batches: VideoGenerationBatch[];
  jobs: Job[];
  model_configs: ModelConfig[];
  costs: CostRecord[];
}

const nowIso = (offsetMinutes = 0): string =>
  new Date(Date.now() + offsetMinutes * 60_000).toISOString();

const chapterTitles = [
  "雪落长安",
  "城南旧巷",
  "玉佩微光",
  "暗潮初起",
  "风雪归人",
  "灯下故人",
  "长街夜行",
  "一封旧信",
  "玉门关外",
  "千灯照夜",
  "故城春深",
  "雪尽天明",
];

const novelChapters = chapterTitles.map((title, index) => ({
  id: `chapter-${index + 1}`,
  index: index + 1,
  title,
  word_count: 2400 + index * 170,
  locked: index > 8,
}));

const scriptContent = `# 雪落长安

## 第一集 · 雪夜入城

**场景一：长安城南门**

夜雪压城，灯火在风里摇晃。沈砚牵着一匹瘦马停在城门前，衣襟上落满细雪。

**沈砚**：十二年了，长安的雪还是这样。

城楼上的守卫认出了他腰间的青玉，神色骤变。

**守卫**：这枚玉……你与顾家是什么关系？

**场景二：旧巷茶铺**

茶铺内炉火正暖。顾清欢拨动灯芯，听见门帘响动却没有抬头。

**顾清欢**：你迟了三年。

**沈砚**：路上有些事，不得不慢。

她把一只木匣推到桌边，匣中是一封被火燎去半边的旧信。

**顾清欢**：明日之前，离开长安。

**场景三：雪落长街**

沈砚走出茶铺，街角有人撑伞而立。伞面抬起，露出一双熟悉的眼睛。

**神秘人**：那封信，不该出现在你手里。
`;

const episodeContent = `# 雪夜入城

**场景一：长安城南门**

夜雪压城。沈砚牵马入城，腰间的青玉被守卫看见。

**场景二：旧巷茶铺**

炉火温暖，顾清欢将残缺的旧信推到沈砚面前。她要求他在明日之前离开长安。

**场景三：雪落长街**

街角的神秘人拦住沈砚，警告他不该持有那封信。
`;

const projects: Project[] = [
  {
    id: "project-snow",
    name: "雪落长安",
    description: "古风悬疑，改编自同名长篇小说。",
    status: "ACTIVE",
    episode_total: 20,
    episode_completed: 8,
    storyboard_episode_completed: 5,
    shot_total: 24,
    video_shot_total: 24,
    video_shot_completed: 8,
    video_segment_total: 8,
    video_segment_completed: 8,
    episode_video_total: 1,
    asset_total: 8,
    progress: 8.33,
    novel_name: "《雪落长安》",
    cost_by_currency: [
      {
        currency: "CNY",
        amount: 186.42,
        estimated_amount: 42.18,
        provider_reported_amount: 144.24,
      },
    ],
    created_at: nowIso(-10080),
    updated_at: nowIso(-18),
    deleted_at: null,
  },
  {
    id: "project-harbor",
    name: "烽港旧事",
    description: "民国海港群像，悬疑与家族旧案。",
    status: "ACTIVE",
    episode_total: 12,
    episode_completed: 5,
    storyboard_episode_completed: 3,
    shot_total: 18,
    video_shot_total: 18,
    video_shot_completed: 5,
    video_segment_total: 5,
    video_segment_completed: 5,
    episode_video_total: 0,
    asset_total: 5,
    progress: 6.94,
    novel_name: "《烽港旧事》",
    cost_by_currency: [
      {
        currency: "CNY",
        amount: 92.18,
        estimated_amount: 28.4,
        provider_reported_amount: 63.78,
      },
    ],
    created_at: nowIso(-5760),
    updated_at: nowIso(-65),
    deleted_at: null,
  },
  {
    id: "project-mist",
    name: "雾隐山海",
    description: "东方奇幻，山海异兽与少年旅途。",
    status: "ACTIVE",
    episode_total: 6,
    episode_completed: 0,
    storyboard_episode_completed: 0,
    shot_total: 0,
    video_shot_total: 0,
    video_shot_completed: 0,
    video_segment_total: 0,
    video_segment_completed: 0,
    episode_video_total: 0,
    asset_total: 2,
    progress: 0,
    novel_name: "《雾隐山海》",
    cost_by_currency: [
      {
        currency: "CNY",
        amount: 18.26,
        estimated_amount: 18.26,
        provider_reported_amount: 0,
      },
    ],
    created_at: nowIso(-2880),
    updated_at: nowIso(-240),
    deleted_at: null,
  },
];

const novels: Novel[] = [
  {
    id: "novel-snow",
    project_id: "project-snow",
    title: "雪落长安",
    filename: "雪落长安.txt",
    media_object_id: "media-novel-snow",
    word_count: 124000,
    chapter_count: 48,
    parse_status: "PARSED",
    chapters: novelChapters,
    parsed_metadata: {},
    created_at: nowIso(-10080),
    updated_at: nowIso(-10080),
  },
  {
    id: "novel-harbor",
    project_id: "project-harbor",
    title: "烽港旧事",
    filename: "烽港旧事.docx",
    media_object_id: "media-novel-harbor",
    word_count: 86000,
    chapter_count: 32,
    parse_status: "PARSED",
    chapters: novelChapters.slice(0, 8),
    parsed_metadata: {},
    created_at: nowIso(-5760),
    updated_at: nowIso(-5760),
  },
  {
    id: "novel-mist",
    project_id: "project-mist",
    title: "雾隐山海",
    filename: "雾隐山海.md",
    media_object_id: "media-novel-mist",
    word_count: 42000,
    chapter_count: 18,
    parse_status: "PARSED",
    chapters: novelChapters.slice(0, 6),
    parsed_metadata: {},
    created_at: nowIso(-2880),
    updated_at: nowIso(-2880),
  },
];

const scripts: Script[] = [
  {
    id: "script-snow",
    project_id: "project-snow",
    source_novel_id: "novel-snow",
    title: "雪落长安 · 剧本",
    content_markdown: scriptContent,
    content_json: {},
    version: 3,
    episode_count: 6,
    content_hash: "mock-script-snow",
    status: "READY",
    prompt_key: "script.writer",
    prompt_version: "1.0.0",
    created_at: nowIso(-10080),
    updated_at: nowIso(-18),
  },
  {
    id: "script-harbor",
    project_id: "project-harbor",
    source_novel_id: "novel-harbor",
    title: "烽港旧事 · 剧本",
    content_markdown: scriptContent.replaceAll("长安", "烽港").replaceAll("沈砚", "陆沉"),
    content_json: {},
    version: 2,
    episode_count: 3,
    content_hash: "mock-script-harbor",
    status: "READY",
    prompt_key: "script.writer",
    prompt_version: "1.0.0",
    created_at: nowIso(-5760),
    updated_at: nowIso(-65),
  },
];

const episodeSeed: Array<[string, string, number, number, number, number]> = [
  ["ep-1", "雪夜入城", 1, 90, 6, 3],
  ["ep-2", "一枚青玉佩", 2, 90, 6, 2],
  ["ep-3", "暗巷追踪", 3, 90, 4, 1],
  ["ep-4", "故人旧信", 4, 90, 4, 1],
  ["ep-5", "长街灯火", 5, 90, 4, 1],
  ["ep-6", "风雪归人", 6, 90, 0, 0],
  ["ep-h1", "雾港来信", 1, 90, 6, 2],
  ["ep-h2", "码头旧案", 2, 90, 6, 2],
  ["ep-h3", "雨夜枪声", 3, 90, 6, 1],
];

const episodes: Episode[] = episodeSeed.map((item, index) => {
  const scriptId = index < 6 ? "script-snow" : "script-harbor";
  return {
    id: item[0],
    script_id: scriptId,
    episode_no: item[2],
    title: item[1],
    target_duration_sec: item[3],
    current_version: 1,
    status: item[4] > 0 ? "SHOT_SPLIT" : "READY",
    shot_total: item[4],
    video_shot_total: item[4],
    video_shot_completed: Math.min(item[5], item[4]),
    video_segment_total: item[5],
    video_segment_completed: item[5],
    episode_video_total: index === 1 ? 1 : 0,
    progress: index === 0 ? 68 : index === 6 ? 42 : null,
    created_at: nowIso(-200 - index * 16),
    updated_at: nowIso(-20 - index * 16),
  };
});

const episodeVersions: EpisodeVersion[] = episodes.map((episode, index) => ({
  id: `episode-version-${episode.id}`,
  episode_id: episode.id,
  version: 1,
  content_markdown: episodeContent.replaceAll("雪夜入城", episode.title),
  content_json: {},
  content_hash: `mock-episode-hash-${episode.id}`,
  target_duration_sec: episode.target_duration_sec,
  source_script_version_id: null,
  created_at: nowIso(-120 - index),
}));

const shotDurations = [8, 12, 18, 15, 22, 15, 10, 14, 20, 12, 18, 14];
const shots: Shot[] = [];
const shotVersions: ShotVersion[] = [];

episodes.forEach((episode, episodeIndex) => {
  for (let shotIndex = 1; shotIndex <= episode.shot_total; shotIndex += 1) {
    const globalIndex = shots.length;
    const id = `shot-${episodeIndex + 1}-${shotIndex}`;
    const assetOffset = globalIndex % 6;
    const refs: ShotAssetRef[] = [
      {
        id: `relation-char-${id}`,
        asset_id: `asset-${(assetOffset % 3) + 1}`,
        asset_version_id: `asset-version-${(assetOffset % 3) + 1}-2`,
        asset_type: "CHARACTER" as const,
        asset_name: ["沈砚", "顾清欢", "陆沉"][assetOffset % 3],
        asset_prompt: "古风人物设定图，正面全身，统一服装与比例。",
        asset_description: "推动剧情的主要人物。",
        relation_type: "CHARACTER",
        relation_source: "SHOT",
        thumbnail_url: "/assets/asset-1.jpg",
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
      {
        id: `relation-scene-${id}`,
        asset_id: "asset-4",
        asset_version_id: "asset-version-4-1",
        asset_type: "SCENE" as const,
        asset_name: "长安雪夜",
        asset_prompt: "古代城门雪夜场景，冷蓝色调，空间层次清晰。",
        asset_description: "镜头发生的核心环境。",
        relation_type: "SCENE",
        relation_source: "SHOT",
        thumbnail_url: "/assets/asset-2.jpg",
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
      {
        id: `relation-prop-${id}`,
        asset_id: "asset-6",
        asset_version_id: "asset-version-6-1",
        asset_type: "PROP" as const,
        asset_name: "青玉佩",
        asset_prompt: "青玉佩道具设定，正面、侧面、背面，材质清晰。",
        asset_description: "关键剧情道具。",
        relation_type: "PROP",
        relation_source: "SHOT",
        thumbnail_url: "/assets/asset-3.jpg",
        prompt_reference_enabled: true,
        reference_status: "ACTIVE",
      },
    ];
    if (globalIndex === 0) {
      refs[2].thumbnail_url = null;
    }
    shots.push({
      id,
      project_id: episode.script_id === "script-harbor" ? "project-harbor" : "project-snow",
      episode_id: episode.id,
      shot_no: shotIndex,
      title: `镜头 ${shotIndex}`,
      status: "READY",
      current_version: 2,
      review_status: globalIndex === 4 ? "NEEDS_REVISION" : "APPROVED",
      scene_description: [
        "长安城南门在夜雪中缓缓开启，沈砚牵马停在灯影下。",
        "顾清欢拨动茶铺灯芯，门帘被风掀起，她没有抬头。",
        "青玉佩被推到桌面中央，窗外有人在雪中驻足。",
        "长街灯笼次第熄灭，神秘人的伞面遮住半张脸。",
        "旧信在火盆边卷曲，焦黑的边沿露出模糊印章。",
        "晨光越过城墙，雪地上只剩一串远去的脚印。",
      ][globalIndex % 6],
      current_version_id: `shot-version-${id}`,
      dialogue: globalIndex % 2 === 0 ? "@沈砚：长安的雪还是这样。" : null,
      duration_sec: shotDurations[globalIndex % shotDurations.length],
      camera_movement: ["缓慢推近", "横移跟拍", "固定机位", "俯拍下摇"][globalIndex % 4],
      image_prompt: "@沈砚 站在 #长安雪夜 的城门下，佩戴 $青玉佩，古风电影质感，冷蓝色调。",
      video_prompt: "@沈砚 牵马走入 #长安雪夜，镜头缓慢推近，风卷细雪，$青玉佩 微微反光。",
      shot_size: globalIndex % 2 === 0 ? "MEDIUM" : "CLOSE_UP",
      has_video: episode.video_segment_total > 0,
      video_count: episode.video_segment_total,
      assets: refs,
      created_at: nowIso(-200 - globalIndex),
      updated_at: nowIso(-15 - globalIndex),
    });
    shotVersions.push({
      id: `shot-version-${id}`,
      shot_id: id,
      version: 2,
      scene_description: [
        "长安城南门在夜雪中缓缓开启，沈砚牵马停在灯影下。",
        "顾清欢拨动茶铺灯芯，门帘被风掀起，她没有抬头。",
        "青玉佩被推到桌面中央，窗外有人在雪中驻足。",
        "长街灯笼次第熄灭，神秘人的伞面遮住半张脸。",
        "旧信在火盆边卷曲，焦黑的边沿露出模糊印章。",
        "晨光越过城墙，雪地上只剩一串远去的脚印。",
      ][globalIndex % 6],
      dialogue: globalIndex % 2 === 0 ? "@沈砚：长安的雪还是这样。" : null,
      camera_movement: ["缓慢推近", "横移跟拍", "固定机位", "俯拍下摇"][globalIndex % 4],
      image_prompt: "@沈砚 站在 #长安雪夜 的城门下，佩戴 $青玉佩，古风电影质感，冷蓝色调。",
      video_prompt: "@沈砚 牵马走入 #长安雪夜，镜头缓慢推近，风卷细雪，$青玉佩 微微反光。",
      video_prompt_override: null,
      duration_sec: shotDurations[globalIndex % shotDurations.length],
      shot_size: globalIndex % 2 === 0 ? "MEDIUM" : "CLOSE_UP",
      review_status: globalIndex === 4 ? "NEEDS_REVISION" : "APPROVED",
      source_episode_version_id: `episode-version-${episode.id}`,
      content_hash: `mock-shot-hash-${id}`,
      created_at: nowIso(-150 - globalIndex),
    });
  }
});

const assetSeeds: Array<
  [string, string, Asset["asset_type"], string, number, number, Asset["status"]]
> = [
  ["char-shen", "沈砚", "CHARACTER", "script-snow", 3, 6, "ACTIVE"],
  ["char-gu", "顾清欢", "CHARACTER", "script-snow", 2, 5, "ACTIVE"],
  ["char-lu", "陆沉", "CHARACTER", "script-harbor", 2, 4, "ACTIVE"],
  ["scene-snow", "长安雪夜", "SCENE", "script-snow", 1, 4, "ACTIVE"],
  ["scene-tea", "旧巷茶铺", "SCENE", "script-snow", 2, 3, "ACTIVE"],
  ["prop-jade", "青玉佩", "PROP", "script-snow", 1, 5, "ACTIVE"],
  ["scene-harbor", "雾港码头", "SCENE", "script-harbor", 1, 2, "ACTIVE"],
  ["prop-letter", "残缺旧信", "PROP", "script-snow", 1, 2, "ACTIVE"],
];

const assets: Asset[] = assetSeeds.map((seed, index) => ({
  id: `asset-${index + 1}`,
  project_id: index === 2 || index === 6 ? "project-harbor" : "project-snow",
  source_script_id: seed[3],
  script_title: seed[3] === "script-snow" ? "雪落长安 · 剧本" : "烽港旧事 · 剧本",
  asset_type: seed[2],
  name: seed[1],
  description: `${seed[1]}的视觉设定。`,
  current_version: seed[4],
  current_version_id: `asset-version-${index + 1}-${seed[4]}`,
  reference_count: seed[5],
  thumbnail_url: `/assets/asset-${(index % 3) + 1}.jpg`,
  status: seed[6],
  created_at: nowIso(-300 - index * 20),
  updated_at: nowIso(-60 - index * 20),
}));

const assetVersions: AssetVersion[] = assets.flatMap((asset, assetIndex) =>
  Array.from({ length: asset.current_version }, (_, versionIndex) => ({
    id: `asset-version-${assetIndex + 1}-${versionIndex + 1}`,
    asset_id: asset.id,
    version: versionIndex + 1,
    prompt: `${asset.name}，东方电影角色设定，细腻材质，柔和轮廓光。`,
    media_object_id: `media-${asset.id}-${versionIndex + 1}`,
    metadata: {},
    generation_job_id: null,
    thumbnail_url: `/assets/asset-${(assetIndex % 3) + 1}.jpg`,
    width: 768,
    height: 1024,
    created_at: nowIso(-200 - assetIndex * 30 - versionIndex),
  })),
);

const jobs: Job[] = [
  {
    id: "job-run-video",
    project_id: "project-snow",
    job_type: "GENERATE_SHOT_VIDEO",
    status: "RUNNING",
    progress: 34,
    stage: "生成视频片段",
    waiting_reason: "正在等待模型返回（已等待 00:42）",
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-1-2", aspect_ratio: "9:16" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-2),
    started_at: nowIso(-1),
    finished_at: null,
  },
  {
    id: "job-queue-assets",
    project_id: "project-harbor",
    job_type: "GENERATE_ASSET_IMAGE",
    status: "QUEUED",
    progress: 0,
    stage: "等待图片模型",
    waiting_reason: "前方 1 个图片任务",
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-8-2", asset_type: "CHARACTER" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-4),
    started_at: null,
    finished_at: null,
  },
  {
    id: "job-cancel-video",
    project_id: "project-snow",
    job_type: "GENERATE_SHOT_VIDEO",
    status: "CANCELLING",
    progress: 58,
    stage: "等待安全停止点",
    waiting_reason: "正在请求供应商停止任务",
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-1-3", aspect_ratio: "9:16" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-12),
    started_at: nowIso(-10),
    finished_at: null,
  },
  {
    id: "job-failed-timeout",
    project_id: "project-snow",
    job_type: "GENERATE_SHOT_VIDEO",
    status: "FAILED",
    progress: 72,
    stage: "供应商结果未知",
    waiting_reason: null,
    attempt_no: 2,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-1-5", aspect_ratio: "16:9" },
    error_code: "PROVIDER_TIMEOUT_UNKNOWN",
    error_message: "模型供应商未返回最终结果，等待对账。",
    created_at: nowIso(-48),
    started_at: nowIso(-46),
    finished_at: nowIso(-20),
  },
  {
    id: "job-succeeded-script",
    project_id: "project-snow",
    job_type: "GENERATE_SCRIPT",
    status: "SUCCEEDED",
    progress: 100,
    stage: "已完成",
    waiting_reason: null,
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { novel_id: "novel-snow", script_id: "script-snow" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-180),
    started_at: nowIso(-179),
    finished_at: nowIso(-150),
  },
  {
    id: "job-failed-assets",
    project_id: "project-harbor",
    job_type: "GENERATE_ASSET_IMAGE",
    status: "FAILED",
    progress: 46,
    stage: "模型生成失败",
    waiting_reason: null,
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: true,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-8-3", asset_type: "SCENE" },
    error_code: "PROVIDER_TASK_FAILED",
    error_message: "供应商返回生成失败。",
    created_at: nowIso(-95),
    started_at: nowIso(-94),
    finished_at: nowIso(-83),
  },
  {
    id: "job-waiting-provider",
    project_id: "project-snow",
    job_type: "GENERATE_SHOT_VIDEO",
    status: "WAITING_PROVIDER",
    progress: 61,
    stage: "等待供应商返回",
    waiting_reason: "供应商任务正在排队，已等待 01:12",
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-1-4", aspect_ratio: "9:16" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-16),
    started_at: nowIso(-15),
    finished_at: null,
  },
  {
    id: "job-waiting-review",
    project_id: "project-harbor",
    job_type: "GENERATE_ASSET_IMAGE",
    status: "WAITING_REVIEW",
    progress: 52,
    stage: "等待内容审核",
    waiting_reason: "素材需要人工复核",
    attempt_no: 1,
    max_attempts: 3,
    parent_job_id: null,
    retryable: false,
    has_retry_child: false,
    retry_child_job_id: null,
    input_summary: { shot_id: "shot-8-4", asset_type: "SCENE" },
    error_code: null,
    error_message: null,
    created_at: nowIso(-22),
    started_at: nowIso(-21),
    finished_at: null,
  },
];

const videoBatches: VideoGenerationBatch[] = [
  {
    id: "batch-1",
    user_id: "user-demo",
    project_id: "project-snow",
    episode_id: "ep-1",
    source_episode_version_id: "episode-version-ep-1",
    job_id: "job-run-video",
    retry_of_batch_id: null,
    status: "RUNNING",
    aspect_ratio: "9:16",
    segment_total: 6,
    segment_completed: 3,
    input_snapshot: {
      episode_version_id: "episode-version-ep-1",
      aspect_ratio: "9:16",
    },
    created_at: nowIso(-8),
    updated_at: nowIso(-2),
  },
];

const videoSegments: VideoSegment[] = Array.from({ length: 8 }, (_, index) => {
  const episodeId = index < 5 ? "ep-1" : "ep-2";
  const shotId = index < 5 ? `shot-1-${index + 1}` : `shot-2-${index - 4}`;
  return {
    id: `video-segment-${index + 1}`,
    generation_batch_id: "batch-1",
    project_id: "project-snow",
    episode_id: episodeId,
    shot_id: shotId,
    shot_version_id: `shot-version-${shotId}`,
    segment_no: index + 1,
    name: `镜头 ${index + 1} · 片段${index + 1}`,
    provider_task_id: `provider-segment-${index + 1}`,
    media_object_id: `media-segment-${index + 1}`,
    duration_sec: shotDurations[index],
    aspect_ratio: "9:16",
    preview_url:
      "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
    thumbnail_url: null,
    status: "SUCCEEDED",
    label_status: index === 4 ? "FAILED" : index === 3 ? "PENDING" : "APPLIED",
    created_at: nowIso(-240 - index * 30),
    updated_at: nowIso(-230 - index * 30),
  };
});

const episodeVideos: EpisodeVideo[] = [
  {
    id: "episode-video-1",
    project_id: "project-snow",
    episode_id: "ep-2",
    generation_batch_id: "batch-1",
    name: "第2集 风雪归人 整集视频",
    media_object_id: "media-episode-video-1",
    preview_url:
      "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
    thumbnail_url: null,
    width: 1080,
    height: 1920,
    aspect_ratio: "9:16",
    duration_sec: 90,
    codec: "h264",
    status: "READY",
    label_status: "APPLIED",
    downloadable: true,
    created_at: nowIso(-90),
    updated_at: nowIso(-89),
  },
];

const modelConfigs: ModelConfig[] = [
  {
    id: "model-llm-deepseek",
    provider: "DeepSeek",
    model_type: "LLM",
    model_name: "deepseek-chat",
    base_url: "https://api.deepseek.com",
    api_key_masked: "sk-••••••••••••f2a",
    enabled: true,
    is_default: true,
    last_test_status: "SUCCEEDED",
    last_tested_at: nowIso(-80),
    created_at: nowIso(-9000),
    updated_at: nowIso(-80),
  },
  {
    id: "model-llm-qwen",
    provider: "通义千问",
    model_type: "LLM",
    model_name: "qwen-max",
    base_url: null,
    api_key_masked: "sk-••••••••••••c11",
    enabled: true,
    is_default: false,
    last_test_status: "SUCCEEDED",
    last_tested_at: nowIso(-100),
    created_at: nowIso(-8000),
    updated_at: nowIso(-100),
  },
  {
    id: "model-image-jimeng",
    provider: "即梦",
    model_type: "IMAGE",
    model_name: "jimeng-4.0",
    base_url: null,
    api_key_masked: "ak-••••••••••••b73",
    enabled: true,
    is_default: true,
    last_test_status: "SUCCEEDED",
    last_tested_at: nowIso(-120),
    created_at: nowIso(-7000),
    updated_at: nowIso(-120),
  },
  {
    id: "model-video-seedance",
    provider: "即梦",
    model_type: "VIDEO",
    model_name: "seedance-1.0",
    base_url: null,
    api_key_masked: "ak-••••••••••••b73",
    enabled: true,
    is_default: true,
    last_test_status: "SUCCEEDED",
    last_tested_at: nowIso(-130),
    created_at: nowIso(-6000),
    updated_at: nowIso(-130),
  },
];

const costs: CostRecord[] = jobs.map((job, index) => {
  const modelType: ModelType = job.job_type.includes("VIDEO")
    ? "VIDEO"
    : job.job_type.includes("ASSET")
      ? "IMAGE"
      : "LLM";
  const usageType =
    modelType === "VIDEO" ? "VIDEO_SECONDS" : modelType === "IMAGE" ? "IMAGE_COUNT" : "TOKENS";
  return {
    id: `cost-${index + 1}`,
    job_id: job.id,
    project_id: job.project_id,
    provider: modelType === "LLM" ? "DeepSeek" : "即梦",
    model_name: modelType === "VIDEO" ? "seedance-1.0" : modelType === "IMAGE" ? "jimeng-4.0" : "deepseek-chat",
    model_type: modelType,
    usage_type: usageType,
    input_tokens: modelType === "LLM" ? 6400 : null,
    output_tokens: modelType === "LLM" ? 2800 : null,
    image_count: modelType === "IMAGE" ? 1 : null,
    video_seconds: modelType === "VIDEO" ? 15 : null,
    currency: "CNY",
    price_version: "2026-11",
    amount: index % 3 === 0 ? 18.2 : modelType === "VIDEO" ? 18.6 : 0.4,
    source: index % 3 === 0 ? "ESTIMATED" : "PROVIDER_REPORTED",
    provider_task_id: `provider-${index + 1}`,
    created_at: job.finished_at ?? job.created_at,
  };
});

export const createMockDatabase = (): MockDatabase => ({
  user: {
    id: "user-demo",
    phone: DEMO_PHONE,
    status: "ACTIVE",
    created_at: nowIso(-20000),
  },
  projects,
  novels,
  scripts,
  episodes,
  episode_versions: episodeVersions,
  shots,
  shot_versions: shotVersions,
  assets,
  asset_versions: assetVersions,
  videos: videoSegments,
  episode_videos: episodeVideos,
  video_batches: videoBatches,
  jobs,
  model_configs: modelConfigs,
  costs,
});

export const db = createMockDatabase();
