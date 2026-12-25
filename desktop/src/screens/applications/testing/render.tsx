import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { ConnectionProvider } from "@/lib/connection";
import type { Application, ApplicationDetail, Opening, Resume } from "@/lib/types";
import { ApplicationsScreen } from "@/screens/applications";
import { OpeningsScreen } from "@/screens/openings";
import { ToastProvider } from "@/ui";

let address = "";
/** Where the app is now, with its search part. */
export const whereabouts = () => address;

function Watch() {
  const { pathname, search } = useLocation();
  address = pathname + search;
  return null;
}

export function open(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retryDelay: 1 } } });
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <ConnectionProvider>
          <MemoryRouter initialEntries={[path]}>
            <Watch />
            <Routes>
              <Route path="/openings/*" element={<OpeningsScreen />} />
              <Route path="/applications/*" element={<ApplicationsScreen />} />
            </Routes>
          </MemoryRouter>
        </ConnectionProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

export const makeOpening = (part: Partial<Opening> = {}): Opening => ({
  id: "o1",
  type: "internship",
  status: "open",
  organisation: "Samudra Systems",
  role: "Backend Intern",
  role_category: "software",
  location: "Bengaluru",
  work_mode: "hybrid",
  eligibility: "eligible",
  eligibility_reason: "",
  eligibility_text: "",
  eligible_batches: [],
  eligible_branches: [],
  eligible_semesters: [],
  min_cpi: null,
  opening_date: null,
  deadline: null,
  dates_expected: false,
  dates_source_url: null,
  stipend: "",
  is_unpaid: false,
  official_url: "https://samudra.example/jobs/1",
  team_size_min: null,
  team_size_max: null,
  prize: "",
  event_start: null,
  event_end: null,
  first_seen_at: "2027-01-02T01:35:00Z",
  last_checked_at: "2027-01-04T01:35:00Z",
  is_private: false,
  application_id: null,
  application_status: null,
  sources: [
    {
      source_id: "s1",
      source_name: "Samudra careers",
      url: "https://samudra.example/jobs/1",
      is_official: true,
      attribution_label: null,
      attribution_url: null,
    },
  ],
  ...part,
});

export const makeApplication = (part: Partial<Application> = {}): Application => ({
  id: "a1",
  opening_id: null,
  kind: "job",
  organisation: "Banyan Software",
  role: "Platform Intern",
  link: "",
  status: "applied",
  applied_on: "2026-01-02",
  resume_id: null,
  resume_label: null,
  deadline: null,
  notes: "",
  last_activity_at: "2027-01-02T05:00:00Z",
  created_at: "2027-01-02T05:00:00Z",
  updated_at: "2027-01-02T05:00:00Z",
  ...part,
});

export const withHistory = (
  application: Application,
  events: ApplicationDetail["events"] = [],
): ApplicationDetail => ({ ...application, events });

export const resumes: Resume[] = [
  ["r1", "Backend resume", true] as const,
  ["r2", "Research resume", false] as const,
].map(([id, label, is_default]) => ({
  id,
  label,
  is_default,
  filename: `${id}.pdf`,
  content_type: "application/pdf",
  size: 1000,
  created_at: "2027-01-01T05:00:00Z",
}));
