// The first variant keeps the base name in the sheet, scene and exported files.
export const variantName = (asset, variant) => variant ? `${asset.name}-${variant + 1}` : asset.name;

export function readCatalog({ ASSETS, layout }, themeName) {
  const fail = (message) => { throw new Error(`theme "${themeName}": ${message}`); };
  if (!Array.isArray(ASSETS) || !ASSETS.length) fail('ASSETS must be a non-empty array');
  if (typeof layout !== 'function') fail('layout must be a function');

  const byName = new Map();
  const byVariant = new Map();
  const items = [];
  function register(name, item) {
    const previous = byVariant.get(name);
    if (previous) fail(`name "${name}" is shared by asset "${previous.a.name}" (variant ${previous.v + 1}) and asset "${item.a.name}" (variant ${item.v + 1})`);
    byVariant.set(name, item);
  }
  for (const [index, a] of ASSETS.entries()) {
    if (!a || typeof a !== 'object') fail(`ASSETS[${index}] must be an asset object`);
    const { name, kind, footprint, variants = 1, build, base = 0 } = a;
    if (typeof name !== 'string' || !/^[a-z0-9-]+$/.test(name) || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/.test(name))
      fail(`ASSETS[${index}] has invalid name ${JSON.stringify(name)} (use lowercase letters, digits and dashes, and avoid reserved filenames)`);
    if (!['tile', 'prop', 'structure', 'nature'].includes(kind)) fail(`${name}: invalid kind ${JSON.stringify(kind)}`);
    if (!Array.isArray(footprint) || footprint.length !== 2 || ![footprint[0], footprint[1]].every((n) => Number.isFinite(n) && n > 0))
      fail(`${name}: footprint must contain two positive finite dimensions`);
    if (!Number.isSafeInteger(variants) || variants < 1) fail(`${name}: variants must be a positive integer`);
    if (typeof build !== 'function') fail(`${name}: build must be a function`);
    if (!Number.isFinite(base)) fail(`${name}: base must be a finite number`);
    byName.set(name, a);
    for (let v = 0; v < variants; v++) {
      const item = { a, v };
      register(variantName(a, v), item);
      if (v === 0) register(`${name}-1`, item); // explicit first variant in layout()
      items.push(item);
    }
  }
  return { byName, byVariant, items };
}
