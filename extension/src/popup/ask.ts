import type { Reply, RequestName, Requests } from "../shared/types";

export class Refusal extends Error {
  constructor(
    message: string,
    readonly signedOut: boolean,
  ) {
    super(message);
  }
}

/** Asks the background, which is the only part that knows the sign-in token. */
export async function ask<Name extends RequestName>(
  name: Name,
  input: Requests[Name]["in"],
): Promise<Requests[Name]["out"]> {
  const reply = (await chrome.runtime.sendMessage({ name, input })) as
    Reply<Requests[Name]["out"]> | undefined;
  if (!reply) throw new Refusal("The extension did not answer. Close this window and try again.", false);
  if (!reply.ok) throw new Refusal(reply.message, reply.signedOut ?? false);
  return reply.value;
}
