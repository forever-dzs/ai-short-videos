import { FileTextOutlined } from "@ant-design/icons";
import { Button, Modal, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ModelType } from "@/interface/enums";
import { MODEL_TYPE_LABEL } from "@/interface/enums";

interface GuideRow {
  key: string;
  field: string;
  description: string;
}

const basicRows: GuideRow[] = [
  {
    key: "schema_version",
    field: "schema_version",
    description: '协议版本，当前固定填写 "1.0"。',
  },
  {
    key: "endpoint_url",
    field: "endpoint_url",
    description: "模型提交接口的完整 URL，必须包含协议、域名和完整路径。",
  },
  {
    key: "method",
    field: "method",
    description: "提交任务使用的 HTTP 方法，例如 POST。",
  },
  {
    key: "auth",
    field: "auth",
    description:
      "鉴权配置。type 支持 NONE、BEARER、HEADER、QUERY；可配置 header_name、prefix、query_param。",
  },
  {
    key: "headers",
    field: "headers",
    description: "自定义请求 Header，值中可使用模板变量。",
  },
  {
    key: "request_template",
    field: "request_template",
    description: "提交任务的 JSON 请求体模板。",
  },
  {
    key: "response_mapping",
    field: "response_mapping",
    description: "从创建任务响应中提取任务 ID、错误信息等字段的 JSON 路径。",
  },
  {
    key: "test",
    field: "test",
    description:
      "可选连接测试配置。不配置时使用主协议 method 提交空对象进行连通性测试。",
  },
  {
    key: "video",
    field: "video",
    description: "异步视频查询协议，包括查询 URL、状态字段和结果字段。",
  },
  {
    key: "media_mappings",
    field: "media_mappings",
    description: "将参考图等媒体映射到请求体数组或字段的配置。",
  },
];

const llmRows: GuideRow[] = [
  {
    key: "max_completion_tokens",
    field: "request_template.max_completion_tokens",
    description:
      "语言模型建议显式配置输出 Token 上限，避免分集或分镜长 JSON 被截断。OpenAI 兼容接口通常使用该字段，旧接口可能使用 max_tokens。",
  },
  {
    key: "messages",
    field: "request_template.messages",
    description:
      "OpenAI Chat Completions 兼容接口使用 {{messages}}，系统会自动传入 system/user 消息。",
  },
  {
    key: "content_path",
    field: "response_mapping.content_path",
    description:
      "/v1/chat/completions 通常填写 choices.0.message.content。",
  },
  {
    key: "finish_reason_path",
    field: "response_mapping.finish_reason_path",
    description:
      "建议填写 choices.0.finish_reason。若返回 length，系统会明确提示 JSON 因长度限制被截断。",
  },
];

const responseRows: GuideRow[] = [
  {
    key: "content_path",
    field: "content_path",
    description: "语言模型返回 JSON 文本的路径，例如 choices.0.message.content。",
  },
  {
    key: "finish_reason_path",
    field: "finish_reason_path",
    description:
      "模型完成原因路径，例如 choices.0.finish_reason。用于识别 length 截断。",
  },
  {
    key: "error_message_path",
    field: "error_message_path",
    description: "HTTP 错误响应中错误文案的 JSON 路径，例如 error.message。",
  },
  {
    key: "video.task_id_path",
    field: "video.task_id_path",
    description: "创建成功响应中任务 ID 的路径，例如 task_id。",
  },
  {
    key: "video.status_path",
    field: "video.status_path",
    description: "查询响应中任务状态的路径，例如 task.status。",
  },
  {
    key: "video.result_url_path",
    field: "video.result_url_path",
    description: "查询成功后视频下载地址的路径，例如 task.content.url。",
  },
  {
    key: "video.error_message_path",
    field: "video.error_message_path",
    description: "查询响应中任务失败原因的路径，例如 task.error.message。",
  },
  {
    key: "video.status_mapping",
    field: "video.status_mapping",
    description:
      "供应商状态到系统状态的对象映射，系统状态支持 QUEUED、RUNNING、SUCCEEDED、FAILED、CANCELLED。",
  },
  {
    key: "video.supported_durations",
    field: "video.supported_durations",
    description: "模型支持的单镜头时长列表，单位为秒。",
  },
  {
    key: "video.max_duration_sec",
    field: "video.max_duration_sec",
    description: "模型支持的最大单镜头时长。",
  },
  {
    key: "video.max_reference_media",
    field: "video.max_reference_media",
    description: "单次任务允许发送的最大参考媒体数量。",
  },
];

const mediaRows: GuideRow[] = [
  {
    key: "source",
    field: "source",
    description:
      "媒体来源，例如 reference_images。当前页面会发送编辑提示词中勾选的资产参考图。",
  },
  {
    key: "target_path",
    field: "target_path",
    description: "写入请求体的目标路径，例如 content 或 input.references。",
  },
  {
    key: "operation",
    field: "operation",
    description:
      "写入方式：set、append、append_each、set_array、merge。多张参考图通常使用 append_each。",
  },
  {
    key: "item_template",
    field: "item_template",
    description:
      "每个媒体生成的对象模板，可使用 {{url}}、{{role}}、{{index}} 和媒体自身字段。",
  },
  {
    key: "value_template",
    field: "value_template",
    description: "set 操作写入的值模板，例如 {{url}}。",
  },
  {
    key: "max_items",
    field: "max_items",
    description: "该映射最多使用多少个媒体。",
  },
];

const columns: ColumnsType<GuideRow> = [
  {
    title: "字段",
    dataIndex: "field",
    width: 210,
    render: (value: string) => <Typography.Text code>{value}</Typography.Text>,
  },
  {
    title: "说明",
    dataIndex: "description",
  },
];

const videoExample = `{
  "schema_version": "1.0",
  "endpoint_url": "https://api.example.com/v2/video_generation",
  "method": "POST",
  "auth": {"type": "BEARER"},
  "request_template": {
    "model": "{{model_name}}",
    "content": [{"type": "text", "text": "{{prompt}}"}],
    "duration": "{{duration_sec}}",
    "ratio": "{{aspect_ratio}}"
  },
  "media_mappings": [{
    "source": "reference_images",
    "target_path": "content",
    "operation": "append_each",
    "max_items": 9,
    "item_template": {
      "type": "image_url",
      "image_url": {"url": "{{url}}"},
      "role": "reference_image"
    }
  }],
  "video": {
    "query_url": "https://api.example.com/v2/query/{{task_id}}",
    "query_method": "GET",
    "task_id_path": "task_id",
    "status_path": "task.status",
    "result_url_path": "task.content.url",
    "status_mapping": {
      "queued": "QUEUED",
      "running": "RUNNING",
      "succeeded": "SUCCEEDED",
      "failed": "FAILED",
      "cancelled": "CANCELLED"
    }
  }
}`;

const llmExample = `{
  "schema_version": "1.0",
  "endpoint_url": "https://api.example.com/v1/chat/completions",
  "method": "POST",
  "auth": {"type": "BEARER"},
  "request_template": {
    "model": "{{model_name}}",
    "messages": "{{messages}}",
    "temperature": 0.2,
    "response_format": {"type": "json_object"},
    "max_completion_tokens": 8192
  },
  "response_mapping": {
    "content_path": "choices.0.message.content",
    "finish_reason_path": "choices.0.finish_reason",
    "input_tokens_path": "usage.prompt_tokens",
    "output_tokens_path": "usage.completion_tokens",
    "request_id_path": "id"
  }
}`;

interface ProtocolConfigGuideProps {
  modelType?: ModelType;
}

export const ProtocolConfigGuide = ({
  modelType = "VIDEO",
}: ProtocolConfigGuideProps) => {
  const [open, setOpen] = useState(false);
  const title = `${MODEL_TYPE_LABEL[modelType]}协议配置说明`;
  return (
    <>
      <Button
        type="link"
        icon={<FileTextOutlined />}
        className="protocol-guide-button"
        onClick={() => setOpen(true)}
      >
        协议配置说明
      </Button>
      <Modal
        title={title}
        open={open}
        width={900}
        footer={null}
        onCancel={() => setOpen(false)}
        destroyOnHidden
      >
        <div className="protocol-guide">
          <Typography.Paragraph>
            任务会按下方协议组装 HTTP 请求。语言模型需要同时声明 JSON 输出格式和足够的
            max_completion_tokens；保存配置时连接测试会实际验证模型能否返回可解析 JSON。
          </Typography.Paragraph>

          <Typography.Title level={5}>基础字段</Typography.Title>
          <Table
            rowKey="key"
            size="small"
            pagination={false}
            columns={columns}
            dataSource={basicRows}
          />

          {modelType === "LLM" && (
            <>
              <Typography.Title level={5}>语言模型重点字段</Typography.Title>
              <Table
                rowKey="key"
                size="small"
                pagination={false}
                columns={columns}
                dataSource={llmRows}
              />
            </>
          )}

          <Typography.Title level={5}>请求模板变量</Typography.Title>
          <Typography.Paragraph>
            常用变量：<Typography.Text code>{"{{prompt}}"}</Typography.Text>、
            <Typography.Text code>{"{{model_name}}"}</Typography.Text>、
            <Typography.Text code>{"{{duration_sec}}"}</Typography.Text>、
            <Typography.Text code>{"{{aspect_ratio}}"}</Typography.Text>、
            <Typography.Text code>{"{{reference_media}}"}</Typography.Text>。
            变量必须存在于对应请求上下文，否则保存或执行时会报配置错误。
          </Typography.Paragraph>

          <Typography.Title level={5}>响应字段与异步查询</Typography.Title>
          <Table
            rowKey="key"
            size="small"
            pagination={false}
            columns={columns}
            dataSource={responseRows}
          />

          {modelType === "VIDEO" && (
            <>
              <Typography.Title level={5}>媒体映射</Typography.Title>
              <Table
                rowKey="key"
                size="small"
                pagination={false}
                columns={columns}
                dataSource={mediaRows}
              />

              <Typography.Title level={5}>参考图配置示例</Typography.Title>
              <pre className="protocol-guide-code">{videoExample}</pre>
            </>
          )}

          {modelType === "LLM" && (
            <>
              <Typography.Title level={5}>语言模型配置示例</Typography.Title>
              <pre className="protocol-guide-code">{llmExample}</pre>
            </>
          )}
        </div>
      </Modal>
    </>
  );
};
