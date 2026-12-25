import { Navigate, Route, Routes } from "react-router";
import { AccountPage } from "./account";
import { AlertsPage } from "./alerts";
import { DeletePage } from "./delete";
import { GeneralPage } from "./general";
import { OfflineNote, TabbedPage } from "./parts";
import { PrivacyPage } from "./privacy";

const TABS = [
  { to: "/settings", label: "General", end: true },
  { to: "/settings/alerts", label: "Job alerts" },
  { to: "/settings/account", label: "Account" },
  { to: "/settings/privacy", label: "Privacy and data" },
  { to: "/settings/delete", label: "Delete account" },
];

export function SettingsScreen() {
  return (
    <TabbedPage title="Settings" tabs={TABS}>
      <OfflineNote />
      <Routes>
        <Route index element={<GeneralPage />} />
        <Route path="alerts" element={<AlertsPage />} />
        <Route path="account" element={<AccountPage />} />
        <Route path="privacy" element={<PrivacyPage />} />
        <Route path="delete" element={<DeletePage />} />
        <Route path="*" element={<Navigate to="/settings" replace />} />
      </Routes>
    </TabbedPage>
  );
}
