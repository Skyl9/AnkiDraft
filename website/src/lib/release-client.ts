import {
  RELEASE_API_URL,
  RELEASE_PAGE_URL,
  resolveReleaseAssets,
  type GitHubReleaseAsset,
  type ReleaseAssetsByPlatform,
} from './release';

type Platform = keyof ReleaseAssetsByPlatform;
type Architecture = 'arm64' | 'x64' | 'x86_64' | 'aarch64';

interface HighEntropyNavigator extends Navigator {
  userAgentData?: {
    getHighEntropyValues?: (hints: string[]) => Promise<{ architecture?: string; bitness?: string }>;
  };
}

function normalizeArchitecture(value: string): Architecture | undefined {
  const architecture = value.toLowerCase();
  if (['amd64', 'x64', 'x86_64'].includes(architecture)) return 'x64';
  if (['arm64', 'aarch64'].includes(architecture)) return 'arm64';
  return undefined;
}

function detectPlatform(userAgent: string): Platform | undefined {
  if (/Windows/i.test(userAgent)) return 'windows';
  if (/Macintosh|Mac OS/i.test(userAgent)) return 'macos';
  if (/Linux/i.test(userAgent) && !/Android/i.test(userAgent)) return 'linux';
  return undefined;
}

function keyFor(platform: Platform, architecture: Architecture): string | undefined {
  if (platform === 'macos') return architecture === 'arm64' ? 'arm64' : undefined;
  if (platform === 'windows') return architecture === 'x64' || architecture === 'arm64' ? architecture : undefined;
  if (architecture === 'x64') return 'x86_64';
  if (architecture === 'arm64') return 'aarch64';
  return undefined;
}

function assetUrl(
  assets: ReleaseAssetsByPlatform,
  platform: Platform,
  architecture: Architecture,
): string | undefined {
  const key = keyFor(platform, architecture);
  if (!key) return undefined;
  return (assets[platform] as Record<string, { url: string } | undefined>)[key]?.url;
}

function updateLinks(assets: ReleaseAssetsByPlatform, releaseUrl: string): void {
  document.querySelectorAll<HTMLAnchorElement>('[data-release-asset]').forEach((link) => {
    const [platform, architecture] = (link.dataset.releaseAsset || '').split(':');
    if (platform && architecture && platform in assets) {
      link.href = assetUrl(assets, platform as Platform, architecture as Architecture) || releaseUrl;
    } else {
      link.href = releaseUrl;
    }
  });
}

async function detectArchitecture(platform: Platform): Promise<Architecture | undefined> {
  const navigatorWithHints = navigator as HighEntropyNavigator;
  const highEntropy = navigatorWithHints.userAgentData?.getHighEntropyValues;
  if (highEntropy) {
    try {
      const info = await highEntropy.call(navigatorWithHints.userAgentData, ['architecture', 'bitness']);
      const normalized = normalizeArchitecture(info.architecture || '')
        || (info.architecture === 'arm' && info.bitness === '64' ? 'arm64' : undefined)
        || (info.architecture === 'x86' && info.bitness === '64' ? 'x64' : undefined);
      if (normalized) return normalized;
    } catch {
      // Fall through to the user agent when the browser denies high-entropy hints.
    }
  }
  const userAgent = navigator.userAgent || '';
  if (/ARM64|AArch64/i.test(userAgent)) return 'arm64';
  if (/x86_64|x64/i.test(userAgent)) return 'x64';
  if (platform === 'macos' && /Macintosh/i.test(userAgent)) return undefined;
  return undefined;
}

async function updatePrimaryLink(assets: ReleaseAssetsByPlatform, releaseUrl: string): Promise<void> {
  const button = document.querySelector<HTMLAnchorElement>('#primary-dl');
  const label = document.querySelector<HTMLElement>('#primary-dl-label');
  if (!button) return;
  const platform = detectPlatform(navigator.userAgent || '');
  const architecture = platform ? await detectArchitecture(platform) : undefined;
  const url = platform && architecture ? assetUrl(assets, platform, architecture) : undefined;
  button.href = url || releaseUrl;
  if (label && (!platform || !architecture || !url)) {
    label.textContent = document.documentElement.lang === 'fr'
      ? 'Choisir un téléchargement sur GitHub'
      : 'Choose a download on GitHub';
  }
}

export function initReleaseDownloads(initialAssets: ReleaseAssetsByPlatform): void {
  let releaseUrl = RELEASE_PAGE_URL;
  updateLinks(initialAssets, releaseUrl);
  void updatePrimaryLink(initialAssets, releaseUrl);

  fetch(RELEASE_API_URL, { headers: { Accept: 'application/vnd.github+json' } })
    .then(async (response) => {
      if (!response.ok) throw new Error('Release API unavailable');
      const data = (await response.json()) as { assets?: GitHubReleaseAsset[]; html_url?: string };
      releaseUrl = data.html_url || RELEASE_PAGE_URL;
      const assets = resolveReleaseAssets(Array.isArray(data.assets) ? data.assets : []);
      updateLinks(assets, releaseUrl);
      void updatePrimaryLink(assets, releaseUrl);
    })
    .catch(() => {
      updateLinks({ macos: {}, windows: {}, linux: {} }, RELEASE_PAGE_URL);
      const button = document.querySelector<HTMLAnchorElement>('#primary-dl');
      if (button) button.href = RELEASE_PAGE_URL;
      const label = document.querySelector<HTMLElement>('#primary-dl-label');
      if (label) {
        label.textContent = document.documentElement.lang === 'fr'
          ? 'Consulter les téléchargements sur GitHub'
          : 'View downloads on GitHub';
      }
    });
}
