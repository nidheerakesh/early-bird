import { useState } from "react";
import { keys, useApi, useChange } from "@/lib/api";
import { bridge } from "@/lib/bridge";
import { useConnection } from "@/lib/connection";
import { formatDay, today } from "@/lib/format";
import type { AdminUser, Me } from "@/lib/types";
import { errorText, Loaded, Section } from "@/screens/settings/parts";
import { Button, ConfirmDialog, Tag, TextField, useToast } from "@/ui";

export function UsersPage({ me }: { me: Me }) {
  const { online } = useConnection();
  const toast = useToast();
  const users = useApi<AdminUser[]>([...keys.admin, "users"], "/admin/users");
  const [search, setSearch] = useState("");
  const [chosen, setChosen] = useState<AdminUser | null>(null);
  const change = useChange<{ user: AdminUser; role: AdminUser["role"] }>(
    ({ user, role }) => bridge.request("PATCH", `/admin/users/${user.id}`, { body: { role } }),
    [[...keys.admin, "users"]],
  );
  const isAdmin = chosen?.role === "admin";
  return (
    <Section
      title="Users"
      intro={
        <p>
          Admins manage sources and openings. They cannot see anyone’s profile, resumes or
          applications.
        </p>
      }
    >
      <Loaded result={users} what="the users">
        {(all) => {
          const found = all.filter((user) =>
            user.email.toLowerCase().includes(search.trim().toLowerCase()),
          );
          return (
            <>
              <div className="max-w-md">
                <TextField
                  label="Find by email"
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </div>
              <p className="text-muted" role="status">
                {found.length === all.length
                  ? `${all.length} ${all.length === 1 ? "user" : "users"}`
                  : `${found.length} of ${all.length} users`}
              </p>
              {found.length > 0 && (
                <ul className="border-line divide-line divide-y border-y">
                  {found.map((user) => (
                    <li key={user.id} className="flex items-center justify-between gap-4 py-2">
                      <div className="min-w-0">
                        <p className="flex flex-wrap items-center gap-2 break-all">
                          {user.email}
                          {user.role === "admin" && <Tag tone="accent">Admin</Tag>}
                        </p>
                        <p className="text-muted">
                          Joined {formatDay(today(new Date(user.created_at)))}
                        </p>
                      </div>
                      {user.id === me.id ? (
                        <Tag>You</Tag>
                      ) : (
                        <Button
                          disabled={!online}
                          aria-label={
                            user.role === "admin"
                              ? `Remove admin: ${user.email}`
                              : `Make admin: ${user.email}`
                          }
                          onClick={() => setChosen(user)}
                        >
                          {user.role === "admin" ? "Remove admin" : "Make admin"}
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </>
          );
        }}
      </Loaded>
      <ConfirmDialog
        open={chosen !== null}
        title={isAdmin ? "Remove admin?" : "Make admin?"}
        confirmLabel={isAdmin ? "Remove admin" : "Make admin"}
        busy={change.isPending}
        onClose={() => setChosen(null)}
        onConfirm={() => {
          if (!chosen) return;
          change.mutate(
            { user: chosen, role: isAdmin ? "student" : "admin" },
            {
              onSuccess: () =>
                toast(
                  isAdmin
                    ? `${chosen.email} is no longer an admin`
                    : `${chosen.email} is now an admin`,
                ),
              onError: (error) => toast(errorText(error), "danger"),
              onSettled: () => setChosen(null),
            },
          );
        }}
      >
        <p className="break-words">
          {isAdmin
            ? `${chosen?.email} will no longer be able to manage sources, openings or users.`
            : `${chosen?.email} will be able to manage sources, correct openings, and make or remove other admins.`}
        </p>
      </ConfirmDialog>
    </Section>
  );
}
