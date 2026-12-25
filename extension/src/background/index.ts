import type { Reply, RequestName } from "../shared/types";
import { Problem } from "./api";
import { forgetTab, handlers } from "./service";
import { lockStorage } from "./store";

void lockStorage();

/** Only the extension's own pages may ask for anything. Scripts in web pages have no say here. */
export function isOwnPage(sender: chrome.runtime.MessageSender): boolean {
  return (
    sender.id === chrome.runtime.id &&
    typeof sender.url === "string" &&
    sender.url.startsWith(chrome.runtime.getURL("popup.html"))
  );
}

async function answer(name: RequestName, input: never): Promise<Reply<unknown>> {
  try {
    return { ok: true, value: await handlers[name](input) };
  } catch (error) {
    if (error instanceof Problem) {
      return { ok: false, message: error.message, signedOut: error.signedOut };
    }
    // The kind only: messages can hold what was on the page.
    console.error(error instanceof Error ? error.name : "Unknown problem", "in", name);
    return { ok: false, message: "Something went wrong. Close this window and try again." };
  }
}

chrome.runtime.onMessage.addListener((message: unknown, sender, reply) => {
  if (!isOwnPage(sender)) return false;
  const { name, input } = (message ?? {}) as { name?: unknown; input?: unknown };
  if (typeof name !== "string" || !Object.hasOwn(handlers, name)) return false;
  void answer(name as RequestName, input as never).then(reply);
  return true;
});

chrome.tabs.onRemoved.addListener((tabId) => void forgetTab(tabId));
