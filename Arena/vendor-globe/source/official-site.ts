export const OFFICIAL_SITE = "https://physlib.io";

export function officialUrl(path: string) {
  return path.startsWith("/") ? new URL(path, OFFICIAL_SITE).href : path;
}
