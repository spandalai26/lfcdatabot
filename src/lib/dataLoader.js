/**
 * dataLoader.js — Manifest-driven dataset loader (mirrors stiles/dodgers manifest_loader.js).
 */

let manifestPromise = null;
const datasetCache = new Map();

export async function loadManifest() {
  if (!manifestPromise) {
    manifestPromise = fetch('./data/manifest.json', { cache: 'no-cache' }).then((res) => {
      if (!res.ok) throw new Error(`Failed to load manifest.json (${res.status})`);
      return res.json();
    });
  }
  return manifestPromise;
}

export async function loadDataset(key) {
  if (datasetCache.has(key)) return datasetCache.get(key);
  const manifest = await loadManifest();
  const meta = manifest.datasets?.[key];
  const url = meta ? `${meta.path}?v=${meta.hash}` : `./data/${key}.json`;
  const promise = fetch(url).then((res) => {
    if (!res.ok) throw new Error(`Failed to load dataset ${key} (${res.status})`);
    return res.json();
  });
  datasetCache.set(key, promise);
  return promise;
}

export async function loadAllDatasets(keys) {
  const entries = await Promise.all(keys.map(async (k) => [k, await loadDataset(k)]));
  return Object.fromEntries(entries);
}
