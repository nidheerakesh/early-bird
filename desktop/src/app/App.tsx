/** Routes. The way in (server address, sign-in) comes before the main screens. */
import { HashRouter, Navigate, Route, Routes } from "react-router";
import { ConnectionProvider } from "@/lib/connection";
import { AdminScreen } from "@/screens/admin";
import { ApplicationsScreen } from "@/screens/applications";
import { OpeningsScreen } from "@/screens/openings";
import { ProfileScreen } from "@/screens/profile";
import { SettingsScreen } from "@/screens/settings";
import { Button, Notice, Spinner, ToastProvider } from "@/ui";
import { EntryLayout } from "./entry/layout";
import { ServerStep } from "./entry/server";
import { SignedOutSteps } from "./entry/steps";
import { SessionProvider, useSession } from "./session";
import { Shell } from "./shell";

function Screens() {
  const { state, start } = useSession();
  switch (state.step) {
    case "starting":
      return (
        <div className="p-8">
          <Spinner label="Starting" />
        </div>
      );
    case "failed":
      return (
        <EntryLayout title="The app couldn't start">
          <Notice
            tone="danger"
            title={state.message}
            action={<Button onClick={start}>Try again</Button>}
          />
        </EntryLayout>
      );
    case "server":
      return <ServerStep />;
    case "signed-out":
      return <SignedOutSteps />;
    case "signed-in":
      return (
        <ConnectionProvider key={state.user.id}>
          <HashRouter>
            <Routes>
              <Route element={<Shell />}>
                <Route path="/openings/*" element={<OpeningsScreen />} />
                <Route path="/applications/*" element={<ApplicationsScreen />} />
                <Route path="/profile/*" element={<ProfileScreen />} />
                <Route path="/settings/*" element={<SettingsScreen />} />
                {state.user.role === "admin" && <Route path="/admin/*" element={<AdminScreen />} />}
                <Route path="*" element={<Navigate to="/openings" replace />} />
              </Route>
            </Routes>
          </HashRouter>
        </ConnectionProvider>
      );
  }
}

export function App() {
  return (
    <ToastProvider>
      <SessionProvider>
        <Screens />
      </SessionProvider>
    </ToastProvider>
  );
}
