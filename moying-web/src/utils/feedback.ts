import type { ReactNode } from "react";

interface ErrorModalConfig {
  title: ReactNode;
  content: ReactNode;
  okText?: string;
}

type ErrorModal = (config: ErrorModalConfig) => void;

let errorModal: ErrorModal | null = null;

export const bindErrorModal = (callback: ErrorModal): (() => void) => {
  errorModal = callback;
  return () => {
    errorModal = null;
  };
};

export const showErrorModal = (config: ErrorModalConfig): void => {
  errorModal?.(config);
};
