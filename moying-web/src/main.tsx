import React from "react";
import ReactDOM from "react-dom/client";
import { startMockServer } from "@/mock";
import { App } from "@/app";
import "@/app.css";
import "@/components/layout/responsive.css";

const bootstrap = async (): Promise<void> => {
  if (import.meta.env.VITE_USE_MOCK === "true") {
    await startMockServer();
  } else if ("serviceWorker" in navigator) {
    const registrations = await navigator.serviceWorker.getRegistrations();
    await Promise.all(
      registrations
        .filter((registration) =>
          registration.active?.scriptURL.includes("/mockServiceWorker.js"),
        )
        .map((registration) => registration.unregister()),
    );
  }
  ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  );
};

void bootstrap();
