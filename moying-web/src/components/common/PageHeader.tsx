import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  extra?: ReactNode;
}

export const PageHeader = ({ title, description, extra }: PageHeaderProps) => (
  <div className="page-header">
    <div>
      <h1 className="page-title">{title}</h1>
      {description && <p className="page-description">{description}</p>}
    </div>
    {extra && <div className="page-actions">{extra}</div>}
  </div>
);
