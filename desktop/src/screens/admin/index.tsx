import { Navigate, Route, Routes } from "react-router";
import { keys, useApi } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Loaded, OfflineNote, TabbedPage } from "@/screens/settings/parts";
import { PageHeader } from "@/ui";
import { CorrectOpeningPage } from "./correct";
import { ScansPage } from "./scans";
import { SourcesPage } from "./sources";
import { SuggestionsPage } from "./suggestions";
import { UsersPage } from "./users";

const TABS = [
  { to: "/admin/sources", label: "Sources" },
  { to: "/admin/suggestions", label: "Suggestions" },
  { to: "/admin/scans", label: "Scan history" },
  { to: "/admin/users", label: "Users" },
];

export function AdminScreen() {
  const me = useApi<Me>(keys.me, "/me");
  if (me.data?.role !== "admin") {
    return (
      <>
        <PageHeader title="Admin" />
        <Loaded result={me} what="this page">
          {() => <p>Only admins can use this page. An admin can give you access.</p>}
        </Loaded>
      </>
    );
  }
  return (
    <TabbedPage title="Admin" tabs={TABS}>
      <OfflineNote />
      <Routes>
        <Route path="sources" element={<SourcesPage />} />
        <Route path="suggestions" element={<SuggestionsPage />} />
        <Route path="scans" element={<ScansPage />} />
        <Route path="users" element={<UsersPage me={me.data} />} />
        <Route path="openings/:id" element={<CorrectOpeningPage />} />
        <Route path="*" element={<Navigate to="/admin/sources" replace />} />
      </Routes>
    </TabbedPage>
  );
}
