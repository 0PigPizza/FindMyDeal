// Test-only adapters for local marketplace pages, images, and AI responses.
const childProcess = require('node:child_process');
const { randomFillSync } = require('node:crypto');
const sharp = require('/app/node_modules/sharp');
const originalSpawn = childProcess.spawn;
const originalSpawnSync = childProcess.spawnSync;
const originalFetch = globalThis.fetch;
const thumbnail = sharp(randomFillSync(Buffer.alloc(1800 * 1200 * 3)), {
  raw: { width: 1800, height: 1200, channels: 3 }
}).jpeg().toBuffer();

childProcess.spawn = (command, args, options) => {
  const search = command === 'python3' && args[0] === '-c' &&
    args[1].match(/import (facebook|kijiji|ebay)_search_test as s/);
  if (search) {
    console.log(`MEMORY_FIXTURE_START ${search[1]} ${Date.now()}`);
    args = ['/benchmark/marketplace.py', search[1], args[2]];
  }
  return originalSpawn(command, args, options);
};

childProcess.spawnSync = (command, args, options) => {
  if (command === 'python3' && /\/(facebook|kijiji|ebay)-session\.py$/.test(args[0])) {
    return { status: 0, stdout: 'yes' };
  }
  return originalSpawnSync(command, args, options);
};

globalThis.fetch = async (url, options) => {
  if (String(url) === 'https://openrouter.ai/api/v1/chat/completions') {
    const input = JSON.parse(JSON.parse(options.body).messages.at(-1).content);
    await new Promise(resolve => setTimeout(resolve, 200));
    const content = input.listings?.[0]?.id
      ? JSON.stringify({ items: input.listings.map(({ id }) => ({ id, deal: true, reason: 'Fixture' })) })
      : 'Fixture market analysis';
    return Response.json({ choices: [{ finish_reason: 'stop', message: { content } }] });
  }
  if (String(url).endsWith('/memory-fixture.jpg')) {
    return new Response(await thumbnail, { headers: { 'content-type': 'image/jpeg' } });
  }
  return originalFetch(url, options);
};
