export function colours(css: string, selector: string): Record<string, string>;
export function manifest(options: {
  name: string;
  version: string;
  dev?: boolean;
  hosts?: string[];
}): chrome.runtime.ManifestV3;
export function buildExtension(options: {
  out: string;
  dev?: boolean;
  hosts?: string[];
}): Promise<{ name: string; version: string }>;
