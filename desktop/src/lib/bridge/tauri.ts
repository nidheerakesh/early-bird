import type { Bridge } from "./index";

const missing = (): never => {
  throw new Error("Not built yet");
};

export const tauriBridge: Bridge = {
  getServer: missing,
  setServer: missing,
  getUser: missing,
  signIn: missing,
  signOut: missing,
  request: missing,
  upload: missing,
  saveFile: missing,
  openFile: missing,
  openLink: missing,
  sync: missing,
  readOffline: missing,
  notify: missing,
  getSetting: missing,
  setSetting: missing,
};
