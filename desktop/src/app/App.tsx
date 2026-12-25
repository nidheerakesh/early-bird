/** Routes. The way in (server address, sign-in) comes before the main screens. */
import { HashRouter, Navigate, NavLink, Outlet, Route, Routes } from "react-router";
import { ConnectionProvider } from "@/lib/connection";
import { AdminScreen } from "@/screens/admin";
import { ApplicationsScreen } from "@/screens/applications";
import { OpeningsScreen } from "@/screens/openings";
import { ProfileScreen } from "@/screens/profile";
import { SettingsScreen } from "@/screens/settings";
import { ToastProvider } from "@/ui";

function Shell() {
  return (
    <div className="flex">
      <nav>
        <NavLink to="/openings">Openings</NavLink>
      </nav>
      <main className="flex-1 p-8">
        <Outlet />
      </main>
    </div>
  );
}

export function App() {
  return (
    <ToastProvider>
      <ConnectionProvider>
        <HashRouter>
          <Routes>
            <Route element={<Shell />}>
              <Route path="/openings/*" element={<OpeningsScreen />} />
              <Route path="/applications/*" element={<ApplicationsScreen />} />
              <Route path="/profile/*" element={<ProfileScreen />} />
              <Route path="/settings/*" element={<SettingsScreen />} />
              <Route path="/admin/*" element={<AdminScreen />} />
              <Route path="*" element={<Navigate to="/openings" replace />} />
            </Route>
          </Routes>
        </HashRouter>
      </ConnectionProvider>
    </ToastProvider>
  );
}
