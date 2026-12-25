/** Shows a screen inside everything the app puts around it, for tests. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { HashRouter, Link, Route, Routes } from "react-router";
import { ConnectionProvider } from "@/lib/connection";
import { AdminScreen } from "@/screens/admin";
import { ProfileScreen } from "@/screens/profile";
import { SettingsScreen } from "@/screens/settings";
import { ToastProvider } from "@/ui";

export function show(path: string) {
  window.location.hash = `#${path}`;
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 0 } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ConnectionProvider>
          <HashRouter>
            <Link to="/openings">Openings</Link>
            <Routes>
              <Route path="/openings" element={<h1>Openings list</h1>} />
              <Route path="/profile/*" element={<ProfileScreen />} />
              <Route path="/settings/*" element={<SettingsScreen />} />
              <Route path="/admin/*" element={<AdminScreen />} />
            </Routes>
          </HashRouter>
        </ConnectionProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}
