const $ = id => document.getElementById(id);
const canvas = $('map'), ctx = canvas.getContext('2d');
const opened = performance.now();
let manifest, local, tile, moving = false, frame = 0;

// Compact JSON ignores indentation and Windows line endings. This check detects
// accidental content differences only. Server movement never relies on the file.
function checksum(data) {
  let a = 1, b = 0;
  for (const byte of new TextEncoder().encode(JSON.stringify(data))) {
    a = (a + byte) % 65521;
    b = (b + a) % 65521;
  }
  return b * 65536 + a;
}

async function readLocal(file) {
  if (file.size > 65536) throw Error('Choose the small JSON fixture, not a game installation.');
  const data = JSON.parse(await file.text());
  if (data?.revision !== manifest.revision || checksum(data) !== manifest.checksum)
    throw Error('Content mismatch. Choose the file for ' + manifest.revision + '.');
  if (data.tiles?.length !== 9 || !data.tiles.every(s => /^[~TGFP=SL]{15}$/.test(s)) ||
      data.fox?.length !== 2 || !data.fox.every(f => f.length === 14 && f.every(s => /^[.#oywdbtk]{16}$/.test(s))) ||
      !Object.values(data.palette).every(c => /^#[0-9a-f]{6}$/i.test(c)))
    throw Error('Invalid map or animation.');
  return data;
}

async function request(path, body) {
  const response = await fetch(path, body ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
  } : {});
  if (response.status === 409) throw Error('Server revision changed. Reload and select the current file.');
  if (!response.ok) throw Error('State request failed. Reload to reconnect.');
  return response.json();
}

function reset(message) {
  local = tile = null;
  cancelAnimationFrame(frame);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  $('picker').hidden = false;
  $('play').hidden = true;
  $('status').textContent = 'Entry paused';
  $('message').textContent = message;
  $('timing').textContent = '';
}

function apply(state) {
  if (state.revision !== manifest.revision) throw Error('Reload for the latest revision.');
  tile = state.tile;
  $('tile').textContent = 'Server tile  ' + tile.join(', ');
  $('hint').textContent = state.blocked ? 'Path blocked' : 'Walk with the arrow keys';
}

$('file').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  const started = performance.now();
  event.target.value = '';
  event.target.disabled = true;
  try {
    const data = await readLocal(file);
    // Only the server's revision token crosses the network.
    apply(await request('/enter', {revision: manifest.revision}));
    local = data;
    $('picker').hidden = true;
    $('play').hidden = false;
    $('status').textContent = 'Playing · Local graphics';
    draw(performance.now());
    $('timing').textContent = 'Selection to draw · ' + Math.round(performance.now() - started) + ' ms';
  } catch (error) {
    reset(error instanceof SyntaxError ? 'Choose a valid JSON file.' : error.message);
  } finally {
    event.target.disabled = false;
  }
};

async function move(direction) {
  if (!local || moving) return;
  moving = true;
  try {
    apply(await request('/step', {revision: manifest.revision, direction}));
  } catch (error) {
    reset(error.message);
  } finally {
    moving = false;
  }
}
for (const button of document.querySelectorAll('[data-move]'))
  button.onclick = () => move(button.dataset.move);
window.addEventListener('keydown', event => {
  if (local && ['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)) {
    event.preventDefault();
    move(event.key.slice(5).toLowerCase());
  }
});

function box(x, y, w, h, color) {
  ctx.fillStyle = color;
  ctx.fillRect(Math.round(x), Math.round(y), w, h);
}

function ground(code, x, y, seed, time) {
  const water = local.tiles;
  box(x, y, 32, 32, '#258c98');
  if (code === '~' || code === '=') {
    const gleam = Math.sin(time / 700 + seed);
    box(x + 9 + 4 * gleam, y + 6 + seed % 17, 11, 2, gleam > .45 ? '#87dcca' : '#41aeaf');
    box(x + 18 + 3 * gleam, y + 11 + seed % 17, 6, 1, '#5dc7c1');
    if (code === '~') return;
    box(x, y, 32, 32, '#663f37');
    for (let i = 1; i < 32; i += 8) {
      box(x + i, y + 1, 7, 29, '#cb8751');
      box(x + i, y + 2, 6, 24, '#edaf6d');
      box(x + i + 3, y + 5, 2, 2, '#905445');
    }
    return;
  }
  const shore = (dx, dy) => water[y/32 + dy]?.[x/32 + dx] === '~';
  box(x, y, 32, 32, seed % 3 ? '#8fbb62' : '#97c569');
  if (shore(0, 1)) {
    box(x, y + 22, 32, 10, '#805845');
    box(x, y + 22, 32, 5, '#d6985a');
    box(x, y + 19, 32, 4, '#639647');
  }
  if (shore(0, -1)) box(x, y, 32, 3, '#c1d974');
  if (shore(-1, 0)) box(x, y, 3, 32, '#639647');
  if (shore(1, 0)) box(x + 29, y, 3, 32, '#639647');
  if (code === 'P') {
    box(x, y, 32, 32, '#bb915b');
    for (let j = 0; j < 32; j += 16) {
      box(x + 1, y + j + 1, 30, 14, '#e4be7f');
      box(x + 2, y + j + 1, 27, 2, '#ffdf9d');
      box(x + (seed + j) % 21 + 6, y + j + 5, 2, 10, '#cfa568');
    }
    return;
  }
  for (let i = 0; i < 5; i++) {
    const a = x + 3 + (seed + i * 7) % 25, b = y + 4 + (seed * i + 9) % 16;
    box(a, b, 2, 4, '#699f50');
    box(a + 2, b + 1, 2, 3, '#c2dc77');
    if (code === 'F') {
      box(a - 2, b - 2, 5, 3, i % 2 ? '#fffad9' : '#ff9985');
      box(a, b - 1, 2, 2, '#efab31');
    }
  }
}

function prop(code, x, y, time) {
  if (!'TSL'.includes(code)) return;
  box(x - 12, y - 3, 25, 4, '#66964f');
  if (code === 'T') {
    box(x - 4, y - 21, 8, 20, '#704337');
    box(x - 3, y - 18, 3, 15, '#b37344');
    for (let n = 0; n < 3; n++) {
      const width = 15 - n * 3, top = y - 14 - n * 10;
      box(x - width, top - 7, width * 2, 10, '#24634b');
      box(x - width + 2, top - 10, width * 2 - 4, 9, '#368853');
      box(x - width + 4, top - 12, width, 7, '#6aaf54');
    }
    box(x - 3, y - 49, 6, 7, '#9ecc63');
  } else if (code === 'L') {
    box(x - 2, y - 24, 4, 24, '#703831');
    box(x - 6, y - 31, 12, 15, '#cb5940');
    box(x - 4, y - 28, 8, 10, Math.sin(time / 300) > 0 ? '#ffe384' : '#ffbe57');
    box(x - 8, y - 33, 16, 3, '#583737');
    box(x - 4, y - 36, 8, 3, '#6d4636');
  } else {
    box(x - 9, y - 10, 18, 9, '#617479');
    box(x - 7, y - 14, 13, 9, '#b2c4ae');
  }
}

function draw(time) {
  const rows = local.tiles;
  rows.forEach((line, j) => [...line].forEach((c, i) =>
    ground(c, i * 32, j * 32, (i * 31 + j * 73) % 137, time)));
  rows.forEach((line, j) => {
    [...line].forEach((c, i) => prop(c, i * 32 + 16, j * 32 + 24, time));
    if (j !== tile[1]) return;
    const x = tile[0] * 32, y = j * 32;
    box(x + 6, y + 24, 22, 4, '#42313955');
    const pose = Math.floor(time / 430) % local.fox.length;
    local.fox[pose].forEach((row, a) => [...row].forEach((c, b) => {
      if (c !== '.') box(x + 2*b, y - 2 + 2*a, 2, 2, local.palette[c]);
    }));
    canvas.dataset.pose = pose;
  });
  frame = requestAnimationFrame(draw);
}

try {
  manifest = await request('/manifest');
  $('revision').textContent = manifest.revision;
  $('timing').textContent = 'Manifest · ' + Math.round(performance.now() - opened) + ' ms';
  $('status').textContent = 'Server ready';
  $('file').disabled = false;
} catch {
  reset('Cannot reach the server. Reload to try again.');
}
