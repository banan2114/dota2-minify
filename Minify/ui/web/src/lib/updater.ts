import type { UpdateInfo } from "./types";
import { cleanVersion, compareVersions, isReleaseCandidate } from "./version";

// Patched fork build: updates must come from this repository, otherwise the app would
// offer an upstream release that silently drops the data-safety patch.
export const GITHUB_RELEASES_URL = "https://api.github.com/repos/banan2114/dota2-minify/releases";
const RELEASES_PAGE = "https://github.com/banan2114/dota2-minify/releases/tag";
/** Where to send someone who has to update by hand. */
export const LATEST_RELEASE_PAGE = "https://github.com/banan2114/dota2-minify/releases/latest";

export async function getAppVersion(): Promise<string | null> {
  try {
    if (window.pywebview?.api?.get_version) {
      const ver = await window.pywebview.api.get_version();
      if (ver && typeof ver === "string" && ver.trim().length > 0) {
        return ver.trim();
      }
    }
  } catch (e) {
    console.error("Failed to get version from API:", e);
  }
  return null;
}

export type InstallKind = "installed" | "portable" | "linux" | "source" | "unknown";

export async function getInstallKind(): Promise<InstallKind> {
  try {
    const kind = await window.pywebview?.api?.get_install_kind?.();
    if (kind === "installed" || kind === "portable" || kind === "linux" || kind === "source") {
      return kind;
    }
  } catch (e) {
    console.error("Failed to detect installation kind:", e);
  }
  return "unknown";
}

interface ReleaseAsset {
  name?: string;
  browser_download_url?: string;
  /** `sha256:<hex>` for assets uploaded recently. */
  digest?: string;
  size?: number;
}

/**
 * Picks the package that matches the running installation.
 *
 * Releases ship `Minify-Setup-*.exe` (upgrades in place, keeps mods/settings),
 * `Minify-Portable-*.exe` and a Linux `.zip`. Blindly taking the first `.exe` can hand a
 * portable package to an installed build (or the other way around), which looks like a
 * fresh install: new folder, no mods, no config, no downloaded tools.
 */
export function pickReleaseAsset(assets: ReleaseAsset[], kind: InstallKind): ReleaseAsset | undefined {
  const usable = assets.filter(
    (asset): asset is ReleaseAsset & { name: string; browser_download_url: string } =>
      typeof asset?.name === "string" && typeof asset?.browser_download_url === "string",
  );

  const byPattern = (pattern: RegExp) => usable.find((asset) => pattern.test(asset.name.toLowerCase()));
  const anyExe = () => byPattern(/\.exe$/);

  if (kind === "installed") {
    return byPattern(/setup.*\.exe$/) ?? anyExe() ?? usable[0];
  }

  if (kind === "portable") {
    return byPattern(/portable.*\.exe$/) ?? anyExe() ?? usable[0];
  }

  // Linux builds and source checkouts: the zip is the only usable package.
  return byPattern(/\.zip$/) ?? anyExe() ?? usable[0];
}

const UPDATE_PACK_NAME = /updatepack-(\d+(?:\.\d+)*(?:-[0-9a-z.]+)?)-to-(\d+(?:\.\d+)*(?:-[0-9a-z.]+)?)\.zip$/;

export function parseUpdatePackName(name: string): { from: string; to: string } | null {
  const match = UPDATE_PACK_NAME.exec(name.toLowerCase());
  return match ? { from: match[1], to: match[2] } : null;
}

/**
 * The differential pack that applies on top of exactly the running version, if the
 * release ships one. A pack from another version, or one no smaller than the setup
 * itself, is not worth offering - and the setup path stays the fallback either way,
 * because the app verifies the pack before it applies anything.
 */
export function pickUpdatePack(
  assets: ReleaseAsset[],
  currentVersion: string,
  targetVersion: string,
  setupSize?: number,
): (ReleaseAsset & { name: string; browser_download_url: string }) | undefined {
  return assets.find((asset): asset is ReleaseAsset & { name: string; browser_download_url: string } => {
    if (typeof asset?.name !== "string" || typeof asset?.browser_download_url !== "string") return false;
    const parsed = parseUpdatePackName(asset.name);
    if (!parsed) return false;
    if (compareVersions(parsed.from, currentVersion) !== 0) return false;
    if (compareVersions(parsed.to, targetVersion) !== 0) return false;
    return !(typeof asset.size === "number" && typeof setupSize === "number" && asset.size >= setupSize);
  });
}

export async function getIgnoredUpdate(): Promise<string | null> {
  try {
    const val = await window.pywebview?.api?.get_state?.("ignored_update");
    return typeof val === "string" && val.trim().length > 0 ? val.trim() : null;
  } catch (e) {
    console.error("Failed to read ignored update from states.json:", e);
    return null;
  }
}

export async function ignoreUpdate(version: string): Promise<void> {
  const cleaned = cleanVersion(version);
  try {
    await window.pywebview?.api?.set_state?.("ignored_update", cleaned);
  } catch (e) {
    console.error("Failed to save ignored update to states.json:", e);
  }
}

export async function checkForUpdates(
  options: {
    currentVersion?: string | null;
    optIntoRcs?: boolean;
    force?: boolean;
  } = {},
): Promise<UpdateInfo | null> {
  const current = options.currentVersion !== undefined ? options.currentVersion : await getAppVersion();
  if (!current) {
    return null;
  }

  try {
    const isFrozen = await window.pywebview?.api?.is_frozen?.();
    if (isFrozen === false) {
      return null;
    }
  } catch {
    // If the host can't report frozen state, continue with the normal update check.
  }

  const optIntoRcs = Boolean(options.optIntoRcs);
  const force = Boolean(options.force);
  const installKind = await getInstallKind();

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 4000);

  try {
    const res = await fetch(GITHUB_RELEASES_URL, {
      signal: controller.signal,
      headers: { Accept: "application/vnd.github.v3+json" },
    });
    clearTimeout(timeoutId);
    if (!res.ok) return null;

    const releases = await res.json();
    if (!Array.isArray(releases) || releases.length === 0) return null;

    const ignored = await getIgnoredUpdate();

    for (const rel of releases) {
      if (!rel || typeof rel !== "object") continue;
      const tag = String(rel.tag_name || "").trim();
      const remoteVer = cleanVersion(tag);
      if (!remoteVer) continue;

      // Stable builds are published as normal releases, so the flag and the tag agree.
      // Only a candidate tag - rc, alpha, beta - asks for the opt-in.
      const isCandidate = Boolean(rel.prerelease) && isReleaseCandidate(tag);
      const currentIsCandidate = isReleaseCandidate(current);
      if (isCandidate && !optIntoRcs && !currentIsCandidate) {
        continue;
      }

      if (compareVersions(remoteVer, current) > 0) {
        if (!force && ignored && ignored === remoteVer) {
          return null;
        }

        let downloadUrl = "";
        let downloadSha256: string | undefined;
        let updatePackUrl: string | undefined;
        let updatePackSha256: string | undefined;
        let updatePackFrom: string | undefined;
        let updatePackTo: string | undefined;
        let downloadName: string | undefined;
        let downloadSize: number | undefined;
        let updatePackName: string | undefined;
        let updatePackSize: number | undefined;
        if (Array.isArray(rel.assets)) {
          const chosen = pickReleaseAsset(rel.assets, installKind);
          if (chosen?.browser_download_url) {
            downloadUrl = chosen.browser_download_url;
            downloadName = chosen.name;
            downloadSize = chosen.size;
          }
          // GitHub reports `sha256:<hex>`; anything else is left unverified.
          if (typeof chosen?.digest === "string" && chosen.digest.toLowerCase().startsWith("sha256:")) {
            downloadSha256 = chosen.digest.slice("sha256:".length).trim();
          }
          // Installed builds may update from the differential pack instead: far fewer
          // bytes than the setup, for the files that actually changed.
          if (installKind === "installed") {
            const pack = pickUpdatePack(rel.assets, current, remoteVer, chosen?.size);
            const info = pack ? parseUpdatePackName(pack.name) : null;
            if (pack && info) {
              updatePackUrl = pack.browser_download_url;
              updatePackName = pack.name;
              updatePackSize = pack.size;
              updatePackFrom = info.from;
              updatePackTo = info.to;
              if (typeof pack.digest === "string" && pack.digest.toLowerCase().startsWith("sha256:")) {
                updatePackSha256 = pack.digest.slice("sha256:".length).trim();
              }
            }
          }
        }

        return {
          version: remoteVer,
          currentVersion: cleanVersion(current),
          title: rel.name || `Release v${remoteVer}`,
          body: rel.body || "",
          releaseUrl: rel.html_url || `${RELEASES_PAGE}/${tag}`,
          downloadUrl: downloadUrl || rel.html_url,
          downloadSha256,
          updatePackUrl,
          updatePackSha256,
          updatePackFrom,
          updatePackTo,
          downloadName,
          downloadSize,
          updatePackName,
          updatePackSize,
          installKind,
          isPrerelease: Boolean(rel.prerelease),
          publishedAt: rel.published_at,
        };
      }
    }

    return null;
  } catch {
    clearTimeout(timeoutId);
    return null;
  }
}
