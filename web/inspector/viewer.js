const $ = id => document.getElementById(id);
const names = {normal:'Normal', focus:'Focus', down:'Pressed', disable:'Disabled'};
const sets = [
  ['Character setup', [[2566,'Character shape'], [2548,'Character info'], [2529,'Server selection'],
    [2530,'Game branch'], [13300,'Profession skills']]],
  ['In game', [[158,'Player status'], [101,'Chat window'], [182,'Shortcut bar'], [293,'Team'],
    [50010,'Star blessing'], [14500,'Card book'], [12002,'System settings']]]
];
const labels = new Map(sets.flatMap(([,items]) => items.map(([k,v]) => [String(k),v])));
const glyphs = {
  2566:'M12 3a4 4 0 1 1-.01 0M4 21v-2a8 6 0 0 1 16 0v2Z',
  2548:'M3 4h18v16H3zM13 9h5m-5 5h5M6 15q2-5 4 0M8 8a1.5 1.5 0 1 1-.01 0',
  2529:'M3 4h18v6H3zM3 14h18v6H3zM7 7h1m-1 10h1',
  2530:'M5 4v16m0-5Q19 15 19 6M5 2a2 2 0 1 1-.01 0M19 2a2 2 0 1 1-.01 0',
  13300:'m12 2 3 7 7 3-7 3-3 7-3-7-7-3 7-3Z',
  158:'M2 12h5l3-8 4 16 3-8h5',
  101:'M3 4h18v13H9l-6 4zM7 9h10m-10 4h7',
  182:'M2 5h20v14H2zM6 10h1m4 0h1m4 0h1M8 15h8',
  293:'M8 4a3.5 3.5 0 1 1-.01 0M2 20v-2a6 5 0 0 1 12 0v2M15 4a3.5 3.5 0 0 1 0 7m2 3q5 0 5 6',
  50010:'m12 2 3 7 7 .5-5 5 1.5 7-6.5-4-6.5 4 1.5-7-5-5L9 9z',
  14500:'M12 6q-5-4-10-2v15q5-2 10 2 5-4 10-2V4q-5-2-10 2v15',
  12002:'M3 6h6m4 0h8M9 3v6h4V3zM3 17h11m4 0h3m-7-3v6h4v-6z'
};
const canvas = $('canvas'), ctx = canvas.getContext('2d');
let directory, view, current, selected, hover, pressed, sequence = 0;
let scale = innerWidth >= 1120 && innerHeight >= 895 ? 1.5 : 1;
let state = 'normal';

function node(tag, text) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  return el;
}
function error(message) {
  $('error').textContent = message;
  $('error').hidden = !message;
}
async function request(path) {
  const reply = await fetch(path);
  if (!reply.ok) throw Error('Could not load ' + path + ' (' + reply.status + ')');
  return reply;
}
function list() {
  const term = $('filter').value.toLowerCase().trim();
  const rows = $('entries');
  rows.replaceChildren();
  const add = (key, name) => {
    const id = String(key);
    const b = node('button');
    b.className = 'entry';
    b.dataset.id = id;
    b.setAttribute('aria-current', id === current);
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' +
      (glyphs[id] || 'M3 4h18v16H3zM3 9h18') + '"/></svg>';
    b.append(node('span', name), node('small', id));
    b.title = name + ' · ' + id;
    b.onclick = () => openLayout(id);
    rows.append(b);
  };
  if (!term) {
    for (const [title, items] of sets) {
      rows.append(node('h2', title));
      for (const [id,name] of items) if (directory.has(String(id))) add(id,name);
    }
  } else {
    const hits = [...directory.values()].filter(w =>
      [w.id,labels.get(w.id),w.kind,w.title,w.tooltext].join(' ').toLowerCase().includes(term));
    hits.sort((a,b) => Number(b.id === term) - Number(a.id === term));
    rows.append(node('h2', hits.length > 100 ? 'First 100 of ' + hits.length : hits.length + ' matches'));
    for (const w of hits.slice(0,100)) add(w.id,labels.get(w.id) || w.title || w.tooltext || w.kind || 'Control');
  }
  rows.scrollTop = 0;
}

async function imageFor(frame) {
  const bytes = new Uint8ClampedArray(await (await request('/art/' + frame.index)).arrayBuffer());
  const im = node('canvas');
  im.width = frame.width;
  im.height = frame.height;
  im.getContext('2d').putImageData(new ImageData(bytes, im.width, im.height), 0, 0);
  return im;
}
function caption(n) {
  return labels.get(n.id) || n.title || n.tooltext || n.kind.toLowerCase() || 'Control';
}
async function openLayout(id) {
  const task = ++sequence;
  current = id;
  document.querySelectorAll('.entry').forEach(b => b.setAttribute('aria-current', b.dataset.id === id));
  $('stage').setAttribute('aria-busy',true);
  $('hint').textContent = 'Reading local shapes…';
  error('');
  try {
    const model = await (await request('/window/' + id)).json();
    if (task !== sequence) return;
    const frames = new Map();
    for (const icon of Object.values(model.icons)) {
      for (const f of Object.values(icon.states)) if (!f.missing) frames.set(f.index, f);
    }
    const images = new Map();
    await Promise.all([...frames.values()].map(async f => {
      try { images.set(f.index, await imageFor(f)); }
      catch { model.gaps.push(f.path); }
    }));
    if (task !== sequence) return;
    view = {...model, images};
    const root = view.nodes[0];
    const [,,w,h] = root.rect;
    const art = view.icons[root.icon]?.states.normal;
    // A 1x1 range often marks a natural-size bitmap rather than a clipping rectangle.
    canvas.width = Math.min(4096, Math.max(w, art?.width || 0, 1));
    canvas.height = Math.min(4096, Math.max(h, art?.height || 0, 1));
    $('title').textContent = caption(root);
    $('dimensions').textContent = canvas.width + ' × ' + canvas.height + ' px';
    $('meta').replaceChildren();
    for (const [label, value] of [
      ['Window', '#' + root.id + ' · ' + (root.kind || 'derived')],
      ['Layout', root.source.path.split('/').pop()], ['Patch', root.source.pack],
      ['Range', root.range || 'No range'], ['Nodes', view.nodes.length + ' visible']
    ]) $('meta').append(node('dt',label),node('dd',value));
    const controls = view.nodes.filter(n => view.icons[n.icon]);
    controls.sort((a,b) => Number(b.kind === 'BUTTON') - Number(a.kind === 'BUTTON'));
    $('control').replaceChildren();
    for (const n of controls) {
      const name = n.tooltext || n.title || (n.kind === 'BUTTON' ? 'Button' : caption(n));
      $('control').add(new Option('#' + n.id + ' · ' + name, n.id));
    }
    $('control').hidden = !controls.length;
    const missing = new Set(view.gaps);
    for (const icon of Object.values(view.icons)) {
      for (const frame of Object.values(icon.states)) if (frame.missing) missing.add(frame.path);
    }
    $('coverage').textContent = images.size + ' shapes · ' + missing.size + ' unresolved';
    $('coverage').title = [...missing].join('\n');
    $('hint').textContent = controls.length ? 'Static preview · Select a control to inspect its artwork.' : 'Static layout · runtime content omitted';
    hover = pressed = null;
    select(controls[0] || root);
    zoom(scale);
    $('stage').dataset.window = id;
  } catch (e) {
    if (task === sequence) error(e.message);
  } finally {
    if (task === sequence) $('stage').setAttribute('aria-busy',false);
  }
}

function select(n) {
  selected = n;
  $('control').value = n.id;
  $('states').replaceChildren();
  const icon = view.icons[n.icon];
  if (icon) for (const [key,label] of Object.entries(names)) {
    const b = node('button'), frame = icon.states[key], im = view.images.get(frame.index);
    const thumb = node('div');
    thumb.className = 'thumb';
    b.dataset.state = key;
    b.title = frame.path + (icon.aliases.includes(key) ? ' · uses normal' : '');
    if (im) {
      const small = node('canvas');
      const ratio = Math.min(2, 96 / im.width, 40 / im.height);
      small.width = Math.max(1, Math.round(im.width * ratio));
      small.height = Math.max(1, Math.round(im.height * ratio));
      const c = small.getContext('2d');
      c.imageSmoothingEnabled = false;
      c.drawImage(im, 0, 0, small.width, small.height);
      thumb.append(small);
    } else thumb.textContent = 'Missing';
    b.append(thumb, node('span',label));
    b.onclick = () => setState(key);
    $('states').append(b);
  }
  setState('normal');
}
function setState(key) {
  state = key;
  const icon = view.icons[selected.icon];
  const frame = icon?.states[key];
  $('states').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', b.dataset.state === key));
  const info = frame && view.images.has(frame.index) ?
    [frame.path,frame.pack,frame.width + '×' + frame.height,'anchor ' + frame.anchor.join(','),
      'offset ' + icon.offset.join(','),icon.aliases.includes(key) ? 'uses normal' : ''].filter(Boolean).join(' · ')
    : frame ? 'Unresolved · ' + frame.path : 'No direct icon assigned to this control.';
  $('asset').textContent = info;
  $('asset').title = frame?.layers?.join(' → ') || '';
  draw();
}

function draw() {
  if (!view) return;
  ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.textBaseline = 'top';
  for (const n of view.nodes) {
    const [x,y,w,h] = n.rect, [ox,oy] = n.origin;
    const icon = view.icons[n.icon];
    const mode = pressed === n ? 'down' : hover === n ? 'focus' : selected === n ? state : 'normal';
    const im = view.images.get(icon?.states[mode].index);
    if (n.inset) {
      // Neutral preview chrome. The AO1 XML does not specify the native dialog frame.
      ctx.fillStyle = '#3d5065';
      ctx.fillRect(x,y,w,h);
      ctx.fillStyle = '#233245';
      ctx.fillRect(ox,oy,w-8,h-24);
    }
    if (im) ctx.drawImage(im,ox + icon.offset[0],oy + icon.offset[1]);
    if (n.title && (n.inset || ['BUTTON','STATIC','MSTATIC'].includes(n.kind))) {
      const center = n.inset || n.styles.some(s => s.endsWith('HCenter'));
      const right = n.styles.some(s => s.endsWith('Right'));
      const tx = Math.round(x + (center ? w/2 : right ? w : 0));
      const ty = y + (n.inset ? 4 : n.styles.some(s => s.endsWith('VCenter')) ? Math.max(0,Math.round((h-12)/2)) : 0);
      ctx.save();
      if (w > 1 && h > 1) {ctx.beginPath(); ctx.rect(x,y,w,h); ctx.clip();}
      ctx.font = n.inset ? '12px Arial,sans-serif' : '11px Arial,sans-serif';
      ctx.textAlign = center ? 'center' : right ? 'right' : 'left';
      ctx.fillStyle = 'rgb(' + n.color.join(',') + ')';
      const lines = n.title.replace(/\/c(?:#[a-f\d]{6}|\*|\$[a-f\d])/gi,'').split(/\\n|\n/);
      lines.forEach((line,i) => ctx.fillText(line,tx,ty+14*i));
      ctx.restore();
    }
  }
  if ($('bounds').checked) {
    for (const n of view.nodes) {
      const [x,y,w,h] = n.rect;
      ctx.strokeStyle = n === selected ? '#ffe28f' : '#5cf8e69c';
      ctx.strokeRect(x+.5,y+.5,Math.max(1,w-1),Math.max(1,h-1));
    }
  }
}
function zoom(value) {
  scale = value;
  canvas.style.width = canvas.width * value + 'px';
  canvas.style.height = canvas.height * value + 'px';
  document.querySelectorAll('[data-zoom]').forEach(b => b.setAttribute('aria-pressed', +b.dataset.zoom === value));
  const stage = $('stage');
  stage.scrollLeft = (stage.scrollWidth - stage.clientWidth)/2;
  stage.scrollTop = (stage.scrollHeight - stage.clientHeight)/2;
}
function hit(e) {
  if (!view) return null;
  const r = canvas.getBoundingClientRect();
  const px = (e.clientX-r.left)*canvas.width/r.width, py = (e.clientY-r.top)*canvas.height/r.height;
  return view.nodes.findLast(n => {
    const [x,y,w,h] = n.rect;
    return n.kind === 'BUTTON' && view.icons[n.icon] && px >= x && px < x+w && py >= y && py < y+h;
  });
}
canvas.onpointermove = e => {
  const target = hit(e);
  if (target === hover) return;
  hover = target;
  canvas.style.cursor = hover ? 'pointer' : 'crosshair';
  canvas.title = hover ? '#' + hover.id + ' · ' + caption(hover) : '';
  draw();
};
canvas.onpointerdown = e => {pressed = hit(e);draw();};
canvas.onpointerup = e => {
  const target = hit(e);
  if (target && pressed === target) select(target);
  pressed = null;
  draw();
};
canvas.onpointercancel = canvas.onpointerleave = () => {pressed = hover = null;draw();};
$('control').onchange = e => select(view.nodes.find(n => n.id === e.target.value));
$('bounds').onchange = draw;
document.querySelectorAll('[data-zoom]').forEach(b => b.onclick = () => zoom(+b.dataset.zoom));

function inventory(d) {
  const panel = $('inventory'), counts = d.counts;
  function table(headers, rows) {
    const t = node('table'), tr = t.insertRow();
    for (const title of headers) tr.append(node('th', title));
    for (const row of rows) {
      const line = t.insertRow();
      for (const field of row) line.insertCell().append(field);
    }
    panel.append(t);
  }
  function expand(title, body) {
    const item = node('details');
    item.append(node('summary', title),node('div',body));
    return item;
  }
  panel.append(node('h1','Source packs'),
    node('p','Later packs replace earlier files with the same path. Expand a file to see its patch history.'),
    expand(d.packs.length + ' packs in load order', d.packs.join(' → ')),
    node('h2','English interface'),
    node('p',counts.windows + ' windows and controls · ' + counts.buttons + ' direct buttons · ' +
      counts.templates + ' templates · ' + counts.colors + ' colors · ' + counts.labels + ' text entries with labels or tips'));
  table(['Resource','Winning pack','Layers','Size'], d.sources.filter(s => !s.path.startsWith('font/')).map(s =>
    [expand(s.path, s.layers.join(' → ')),s.pack,s.layers.length,Math.ceil(s.bytes/1024) + ' KiB']));
  panel.append(node('h2','Artwork and button states'),
    node('p',counts.icons + ' icons · ' + counts.offsets + ' declared offsets · ' + counts.shapes + ' distinct first frames found'));
  table(['State','Single image','Timed sequence','Uses normal'], Object.entries(d.states).map(([s,n]) =>
    [names[s],n.single || 0,n.sequence || 0,n.alias || 0]));
  panel.append(expand(counts.missing + ' unresolved first-frame paths', d.missing.join(' · ')),
    node('h2','Font resources'),
    node('p','Window font IDs and usage counts. Text in the preview uses a browser fallback.'),
    node('p',Object.entries(d.fonts).map(([id,n]) => '#' + id + ' (' + n + ')').join(' · ')));
  table(['Resource','Winning pack','Bytes'],d.sources.filter(s => s.path.startsWith('font/')).map(s =>
    [expand(s.path,s.layers.join(' → ')),s.pack,s.bytes]));
  panel.append(node('h2','Preview limits'), node('p','Static XML elements and first frames only. Dialog frames and text metrics are approximate. Lists, live values, portraits and game actions require runtime data. No scripts are executed.'));
}
function showSources(on) {
  $('inventory').hidden = !on;
  $('workspace').hidden = on;
  $('layouts').setAttribute('aria-pressed', !on);
  $('sources').setAttribute('aria-pressed', on);
}
$('sources').onclick = () => showSources(true);
$('layouts').onclick = () => showSources(false);
try {
  const data = await (await request('/catalog')).json();
  directory = new Map(data.windows.map(w => [w.id,w]));
  $('status').textContent = data.inventory.packs.length + ' packs · Local only';
  $('summary').textContent = directory.size.toLocaleString('en-US') + ' windows and controls';
  $('filter').oninput = list;
  list();
  inventory(data.inventory);
  await openLayout(directory.has('2566') ? '2566' : directory.keys().next().value);
} catch (e) {
  error(e.message);
}
