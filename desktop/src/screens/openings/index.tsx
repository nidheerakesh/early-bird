import { Route, Routes } from "react-router";
import { Detail } from "./Detail";
import { List } from "./List";

/** The details open over the list, so the list keeps its place. */
export function OpeningsScreen() {
  return (
    <Routes>
      <Route element={<List />}>
        <Route index element={null} />
        <Route path=":id" element={<Detail />} />
      </Route>
    </Routes>
  );
}
