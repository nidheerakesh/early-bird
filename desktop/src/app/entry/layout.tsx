import type { ReactNode } from "react";
import { APP_NAME } from "@/lib/branding";

/** One step on the way in. */
export function EntryLayout({
  title,
  children,
  footer,
}: {
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <main className="mx-auto flex max-w-md flex-col gap-6 px-6 py-12">
      <header>
        <p className="text-muted">{APP_NAME}</p>
        <h1 className="text-title font-semibold">{title}</h1>
      </header>
      {children}
      {footer && <footer className="border-line text-muted border-t pt-4">{footer}</footer>}
    </main>
  );
}
