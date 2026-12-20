/**
 * Version helpers shared by the update check.
 *
 * Stable builds carry a plain version (`3.0.0`) and candidates add a marker
 * (`3.0.1-rc.1`), so the pre-release flag on GitHub and the tag now agree. A candidate
 * still asks for an explicit opt-in before it is offered.
 */

export function cleanVersion(v: string): string {
  if (!v) return "";
  return v.replace(/^(?:minify-?|v)+/i, "").trim();
}

const RELEASE_CANDIDATE = /(?:^|[.\-_])(?:rc\d*|alpha\d*|beta\d*)/i;

/** Whether a tag or version names a release candidate rather than a normal build. */
export function isReleaseCandidate(tagOrVersion: string): boolean {
  return RELEASE_CANDIDATE.test(cleanVersion(tagOrVersion));
}

/**
 * Compares two versions the way a human reads them: `3.0.1-rc.10` is newer than
 * `3.0.1-rc.9`. Runs of digits compare as numbers, everything else as text, and a
 * version without a suffix is newer than the same version with one.
 */
export function compareVersions(v1: string, v2: string): number {
  const first = splitVersion(cleanVersion(v1));
  const second = splitVersion(cleanVersion(v2));

  const mainLength = Math.max(first.main.length, second.main.length);
  for (let i = 0; i < mainLength; i++) {
    const diff = comparePart(first.main[i] ?? "0", second.main[i] ?? "0");
    if (diff !== 0) return diff;
  }

  if (!first.pre && second.pre) return 1;
  if (first.pre && !second.pre) return -1;
  if (!first.pre && !second.pre) return 0;

  const pre1 = tokenize(first.pre);
  const pre2 = tokenize(second.pre);
  const preLength = Math.max(pre1.length, pre2.length);
  for (let i = 0; i < preLength; i++) {
    const left = pre1[i];
    const right = pre2[i];
    // `rc` is older than `rc.1`, so a missing token counts as smaller.
    if (left === undefined) return -1;
    if (right === undefined) return 1;
    const diff = comparePart(left, right);
    if (diff !== 0) return diff;
  }

  return 0;
}

function splitVersion(version: string): { main: string[]; pre: string } {
  const [main, ...rest] = version.split("-");
  return { main: main.split("."), pre: rest.join("-") };
}

function tokenize(part: string): string[] {
  return part.split(/[.\-_+]/).filter((token) => token.length > 0);
}

function comparePart(left: string, right: string): number {
  const leftNumber = /^\d+$/.test(left) ? Number(left) : null;
  const rightNumber = /^\d+$/.test(right) ? Number(right) : null;

  if (leftNumber !== null && rightNumber !== null) {
    return Math.sign(leftNumber - rightNumber);
  }
  if (leftNumber !== null) return 1;
  if (rightNumber !== null) return -1;

  if (left === right) return 0;
  return left < right ? -1 : 1;
}
