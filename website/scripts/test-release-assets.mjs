import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';
import { transform } from 'esbuild';

const source = await readFile(new URL('../src/lib/release.ts', import.meta.url), 'utf8');
const { code } = await transform(source, { loader: 'ts', format: 'esm', target: 'es2022' });
const releaseModule = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`);
const { RELEASE_PAGE_URL, getLatestRelease, resolveReleaseAssets } = releaseModule;

const asset = (name) => ({ name, browser_download_url: `https://downloads.example/${encodeURIComponent(name)}` });

test('release assets resolve by architecture regardless of release order', () => {
  const mixedAssets = [
    asset('checksums.txt'),
    asset('AnkiDraft-Setup-arm64.exe'),
    asset('AnkiDraft-Setup-x64.exe'),
    asset('AnkiDraft-Setup-x64.exe.sha256'),
    asset('AnkiDraft-windows-x64.zip'),
    asset('AnkiDraft-linux-aarch64.tar.gz'),
    asset('AnkiDraft-aarch64.AppImage.sig'),
    asset('AnkiDraft-aarch64.AppImage'),
    asset('AnkiDraft-x86_64.AppImage'),
    asset('AnkiDraft-macos-arm64.dmg'),
  ];
  const forward = resolveReleaseAssets(mixedAssets);
  const reversed = resolveReleaseAssets([...mixedAssets].reverse());

  assert.deepEqual(forward, reversed);
  assert.equal(forward.macos.arm64?.name, 'AnkiDraft-macos-arm64.dmg');
  assert.equal(forward.windows.x64?.name, 'AnkiDraft-Setup-x64.exe');
  assert.equal(forward.windows.arm64?.name, 'AnkiDraft-Setup-arm64.exe');
  assert.equal(forward.linux.x86_64?.name, 'AnkiDraft-x86_64.AppImage');
  assert.equal(forward.linux.aarch64?.name, 'AnkiDraft-aarch64.AppImage');
});

test('portable archives are the fallback for the same architecture and absent architectures stay empty', () => {
  const resolved = resolveReleaseAssets([
    asset('AnkiDraft-windows-x64.zip'),
    asset('AnkiDraft-linux-aarch64.tar.gz'),
    asset('AnkiDraft-macos-arm64.zip'),
  ]);

  assert.equal(resolved.macos.arm64?.name, 'AnkiDraft-macos-arm64.zip');
  assert.equal(resolved.windows.x64?.name, 'AnkiDraft-windows-x64.zip');
  assert.equal(resolved.windows.arm64, undefined);
  assert.equal(resolved.linux.aarch64?.name, 'AnkiDraft-linux-aarch64.tar.gz');
  assert.equal(resolved.linux.x86_64, undefined);
});

test('latest release API metadata populates matching assets', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => ({
    ok: true,
    json: async () => ({
      tag_name: 'v2.4.0',
      published_at: '2026-12-01T10:00:00Z',
      html_url: 'https://github.com/Skyl9/AnkiDraft/releases/tag/v2.4.0',
      assets: [asset('AnkiDraft-Setup-x64.exe'), asset('AnkiDraft-windows-arm64.zip')],
    }),
  });
  try {
    const release = await getLatestRelease();
    assert.equal(release.version, '2.4.0');
    assert.equal(release.releaseUrl, 'https://github.com/Skyl9/AnkiDraft/releases/tag/v2.4.0');
    assert.equal(release.assets.windows.x64?.name, 'AnkiDraft-Setup-x64.exe');
    assert.equal(release.assets.windows.arm64?.name, 'AnkiDraft-windows-arm64.zip');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('unavailable release API returns the release page and no guessed artifacts', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => {
    throw new Error('simulated network failure');
  };
  try {
    const release = await getLatestRelease();
    assert.equal(release.releaseUrl, RELEASE_PAGE_URL);
    assert.deepEqual(release.assets, { macos: {}, windows: {}, linux: {} });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('non-success release API response returns the release page', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: false, json: async () => ({}) });
  try {
    const release = await getLatestRelease();
    assert.equal(release.releaseUrl, RELEASE_PAGE_URL);
    assert.deepEqual(release.assets, { macos: {}, windows: {}, linux: {} });
  } finally {
    globalThis.fetch = originalFetch;
  }
});
