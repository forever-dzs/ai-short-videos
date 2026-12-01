import { AppBrand } from "@/components/layout";

export const LoginBrandPanel = () => (
  <section className="login-brand-panel">
    <div className="login-brand-top">
      <AppBrand />
    </div>
    <div className="login-brand-copy">
      <span className="login-kicker">从文字到画面</span>
      <h1>
        把一部小说，
        <br />
        变成可交付的短视频。
      </h1>
      <p>
        小说解析、剧本校对、分集分镜、资产生成与视频合成，
        在同一条可编辑、可回退的生产链路里完成。
      </p>
      <div className="login-feature-row">
        <span>阶段可编辑</span>
        <span>任务可追踪</span>
        <span>进度可回溯</span>
      </div>
    </div>
    <div className="login-brand-foot">
      <span>墨影 AI Workbench</span>
      <span>BYOK · 数据留存于你的工作区</span>
    </div>
  </section>
);
