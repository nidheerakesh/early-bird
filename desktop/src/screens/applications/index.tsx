import { Route, Routes } from "react-router";
import { Detail } from "./Detail";
import { List } from "./List";

export function ApplicationsScreen() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":id" element={<Detail />} />
    </Routes>
  );
}
