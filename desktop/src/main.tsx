import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { APP_NAME } from "./lib/branding";
import { startTheme } from "./lib/theme";
import "./styles.css";

document.title = APP_NAME;

const client = new QueryClient({
  defaultOptions: {
    // "always": the browser's own idea of being offline would pause requests, and then the
    // screens would wait forever instead of showing the offline copy.
    queries: { staleTime: 30_000, refetchOnWindowFocus: true, networkMode: "always" },
    mutations: { networkMode: "always" },
  },
});

void startTheme().finally(() => {
  createRoot(document.getElementById("root") as HTMLElement).render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
});
