/**
 * Put into the page when the user clicks Fill. It listens to nobody: the background calls it
 * through chrome.scripting, in a world the page's own scripts cannot reach.
 */
import { platformOf } from "../shared/sites";
import { PageSession } from "./session";

declare global {
  var formHelp: PageSession | undefined;
}

if (platformOf(location.href)) globalThis.formHelp ??= new PageSession(document);
