export interface ReleaseAssetInfo {
  name: string;
  url: string;
}

export interface ReleaseAssetsByPlatform {
  macos: { arm64?: ReleaseAssetInfo };
  windows: { x64?: ReleaseAssetInfo; arm64?: ReleaseAssetInfo };
  linux: { x86_64?: ReleaseAssetInfo; aarch64?: ReleaseAssetInfo };
}

export interface ReleaseInfo {
  version: string;
  publishedAt: string;
  releaseUrl: string;
  assets: ReleaseAssetsByPlatform;
}

export interface GitHubReleaseAsset {
  name?: string;
  browser_download_url?: string;
}

interface GitHubLatestReleaseResponse {
  tag_name?: string;
  published_at?: string;
  html_url?: string;
  assets?: GitHubReleaseAsset[];
}

const REPO = 'Skyl9/AnkiDraft';
const LATEST_RELEASE_PAGE = `https://github.com/${REPO}/releases/latest`;
const LATEST_RELEASE_API = `https://api.github.com/repos/${REPO}/releases/latest`;
export const RELEASE_PAGE_URL = LATEST_RELEASE_PAGE;
export const RELEASE_API_URL = LATEST_RELEASE_API;

type AssetChoice = {
  platform: keyof ReleaseAssetsByPlatform;
  architecture: string;
  preferred: readonly string[];
  portable: readonly string[];
};

const ASSET_CHOICES: readonly AssetChoice[] = [
  { platform: 'macos', architecture: 'arm64', preferred: ['-macos-arm64.dmg'], portable: ['-macos-arm64.zip'] },
  { platform: 'windows', architecture: 'x64', preferred: ['-setup-x64.exe'], portable: ['-windows-x64.zip'] },
  { platform: 'windows', architecture: 'arm64', preferred: ['-setup-arm64.exe'], portable: ['-windows-arm64.zip'] },
  { platform: 'linux', architecture: 'x86_64', preferred: ['-x86_64.appimage'], portable: ['-linux-x86_64.tar.gz'] },
  { platform: 'linux', architecture: 'aarch64', preferred: ['-aarch64.appimage'], portable: ['-linux-aarch64.tar.gz'] },
];

function makeAsset(
  assets: GitHubReleaseAsset[],
  suffixes: readonly string[],
): ReleaseAssetInfo | undefined {
  for (const suffix of suffixes) {
    const match = assets.find((asset) => {
      const name = (asset.name || '').toLowerCase();
      return name.endsWith(suffix) && Boolean(asset.browser_download_url);
    });
    if (match?.name && match.browser_download_url) {
      return { name: match.name, url: match.browser_download_url };
    }
  }
  return undefined;
}

function pickAsset(assets: GitHubReleaseAsset[], choice: AssetChoice): ReleaseAssetInfo | undefined {
  return makeAsset(assets, choice.preferred) || makeAsset(assets, choice.portable);
}

export function resolveReleaseAssets(assets: GitHubReleaseAsset[]): ReleaseAssetsByPlatform {
  const result: ReleaseAssetsByPlatform = {
    macos: {},
    windows: {},
    linux: {},
  };
  for (const choice of ASSET_CHOICES) {
    const asset = pickAsset(assets, choice);
    if (asset) {
      (result[choice.platform] as Record<string, ReleaseAssetInfo>)[choice.architecture] = asset;
    }
  }
  return result;
}

export async function getLatestRelease(): Promise<ReleaseInfo> {
  const fallback: ReleaseInfo = {
    version: 'latest',
    publishedAt: new Date().toISOString().slice(0, 10),
    releaseUrl: LATEST_RELEASE_PAGE,
    assets: { macos: {}, windows: {}, linux: {} },
  };

  try {
    const response = await fetch(LATEST_RELEASE_API, {
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'AnkiDraft-Website-Builder',
      },
    });
    if (!response.ok) return fallback;

    const data = (await response.json()) as GitHubLatestReleaseResponse;
    const assets = Array.isArray(data.assets) ? data.assets : [];
    return {
      version: (data.tag_name || '').replace(/^v/i, '') || fallback.version,
      publishedAt: (data.published_at || fallback.publishedAt).slice(0, 10),
      releaseUrl: data.html_url || fallback.releaseUrl,
      assets: resolveReleaseAssets(assets),
    };
  } catch {
    return fallback;
  }
}
