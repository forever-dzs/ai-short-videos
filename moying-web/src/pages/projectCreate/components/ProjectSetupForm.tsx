import { Alert, Button, Form, Input, InputNumber } from "antd";
import type { FormInstance } from "antd";
import type { ReactNode } from "react";
import type { CreateFormValues } from "@/pages/projectCreate/types";

interface ProjectSetupFormProps {
  form: FormInstance<CreateFormValues>;
  busy: boolean;
  hasLlm: boolean;
  modelsLoading: boolean;
  initialValues: Partial<CreateFormValues>;
  footer: ReactNode;
  onGoSettings: () => void;
  onSubmit: (values: CreateFormValues) => void;
}

export const ProjectSetupForm = ({
  form,
  busy,
  hasLlm,
  modelsLoading,
  initialValues,
  footer,
  onGoSettings,
  onSubmit,
}: ProjectSetupFormProps) => (
  <section className="surface-card">
    <div className="section-heading">
      <div>
        <span className="eyebrow">02 · 创作参数</span>
        <h2>创作参数</h2>
      </div>
      <span className="soft-label">先确认项目与剧本规模</span>
    </div>
    {!modelsLoading && !hasLlm && (
      <Alert
        type="warning"
        showIcon
        message="尚未配置可用的语言模型"
        description="生成剧本前需要先在设置页面配置可用的 LLM。"
        action={
          <Button size="small" onClick={onGoSettings}>
            去设置
          </Button>
        }
      />
    )}
    <Form
      id="project-create-form"
      form={form}
      layout="vertical"
      disabled={busy}
      initialValues={initialValues}
      onFinish={onSubmit}
    >
      <Form.Item
        label="项目名称"
        name="project_name"
        rules={[
          { required: true, message: "请输入项目名称" },
          { min: 1, max: 60, message: "项目名称需为 1–60 个字符" },
        ]}
      >
        <Input placeholder="例如：雪落长安" />
      </Form.Item>
      <Form.Item label="项目描述" name="description">
        <Input.TextArea rows={3} placeholder="一句话说明故事与目标风格" />
      </Form.Item>
      <Form.Item
        label="剧本集数"
        name="episode_count"
        rules={[
          { required: true, message: "请输入剧本集数" },
          { type: "number", min: 1, max: 60, message: "集数需为 1–60" },
        ]}
      >
        <InputNumber min={1} max={60} precision={0} suffix="集" />
      </Form.Item>
    </Form>
    {footer}
  </section>
);
