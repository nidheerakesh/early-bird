/** Short names for the generated API types. Run `npm run api-types` after the API changes. */
import type { components } from "./api-types";

type S = components["schemas"];

export type Me = S["Me"];
export type AdminUser = S["AdminUser"];
export type SessionOut = S["SessionOut"];
export type PrivacyPolicy = S["PrivacyPolicy"];
export type ProfileData = S["ProfileData"];
export type Resume = S["ResumeOut"];
export type Opening = S["OpeningOut"];
export type OpeningPage = S["OpeningPage"];
export type OpeningType = S["OpeningType"];
export type OpeningStatus = S["OpeningStatus"];
export type WorkMode = S["WorkMode"];
export type RoleCategory = S["RoleCategory"];
export type CorrectOpening = S["CorrectOpening"];
export type Source = S["SourceOut"];
export type SourceKind = S["SourceKind"];
export type Suggestion = S["SuggestionOut"];
export type ScanRun = S["ScanRunOut"];
export type Application = S["ApplicationOut"];
export type ApplicationDetail = S["ApplicationDetail"];
export type ApplicationStatus = S["ApplicationStatus"];
export type ApplicationKind = S["ApplicationKind"];
export type AddApplication = S["AddApplication"];
export type UpdateApplication = S["UpdateApplication"];
export type ImportResult = S["ImportResult"];
export type Forwarding = S["ForwardingOut"];
export type Health = S["Health"];
