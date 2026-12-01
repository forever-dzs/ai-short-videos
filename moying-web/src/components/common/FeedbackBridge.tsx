import { App } from "antd";
import { useEffect } from "react";
import { bindErrorModal } from "@/utils/feedback";

export const FeedbackBridge = () => {
  const { modal, message } = App.useApp();

  useEffect(() => {
    const onAuthExpired = () => {
      message.error("登录状态已过期，请重新登录");
    };
    window.addEventListener("moying:auth-expired", onAuthExpired);
    const unbind = bindErrorModal((config) => {
      modal.error(config);
    });
    return () => {
      unbind();
      window.removeEventListener("moying:auth-expired", onAuthExpired);
    };
  }, [message, modal]);

  return null;
};