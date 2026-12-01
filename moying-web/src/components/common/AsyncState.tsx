import { Alert, Button, Empty, Skeleton } from "antd";
import type { ReactNode } from "react";
import { getErrorMessage } from "@/utils/errorCode";

interface AsyncStateProps {
  loading: boolean;
  error: unknown;
  empty?: boolean;
  emptyText?: string;
  onRetry?: () => void;
  children: ReactNode;
}

export const AsyncState = ({
  loading,
  error,
  empty,
  emptyText = "暂无数据",
  onRetry,
  children,
}: AsyncStateProps) => {
  if (loading) {
    return (
      <div className="state-panel">
        <Skeleton active paragraph={{ rows: 6 }} />
      </div>
    );
  }
  if (error) {
    return (
      <div className="state-panel">
        <Alert
          type="error"
          showIcon
          message="数据加载失败"
          description={getErrorMessage(error)}
          action={
            onRetry ? (
              <Button size="small" onClick={onRetry}>
                重试
              </Button>
            ) : undefined
          }
        />
      </div>
    );
  }
  if (empty) {
    return (
      <div className="state-panel">
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={emptyText} />
      </div>
    );
  }
  return <>{children}</>;
};
