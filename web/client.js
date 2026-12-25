import { E, avisar } from '/js/state.js';
import { al, mandar, conectar, recibir } from '/js/network.js';
import { animarRetrato, ponerSilencio } from '/js/graphics.js';
import '/js/scene.js';

const $ = id => document.getElementById(id);
ponerSilencio(() => true);
Object.assign(E.ajustes, { sonido: false, musica: 0 });
let layers = [], timer, active = false, busy = false;
const steps = {
  tutor: 'Original controls', welcome: 'Orientation', job: 'Profession', training: 'Equipment', equip: 'Equipment',
  inspection: 'Inspection', aide: 'Trading', shop: 'Trading', exam: 'The exam',
  fight: 'Combat training', graduate: 'Graduation', done: 'Arrival'
};

function notice(text, persistent = false) {
  clearTimeout(timer);
  $('toast').textContent = text;
  $('toast').hidden = !text;
  if (!persistent) timer = setTimeout(() => $('toast').hidden = true, 3500);
}
function appearance() {
  return { body: $('body').value, hair: +$('hair').value, color: +$('color').value, skin: +$('skin').value };
}
for (const field of ['hair', 'color', 'skin']) {
  for (let i = 0; i < 8; i++) $(field).add(new Option('Style ' + (i + 1), i));
}
animarRetrato($('hero'), () => ({ capas: layers, dir: 7, escala: 3.6, ajustar: true }));
const preview = () => mandar({ t: 'preview', ...appearance() });
$('creator').onchange = e => { if (e.target.tagName === 'SELECT') preview(); };
$('creator').onsubmit = e => {
  e.preventDefault();
  $('enter').disabled = true;
  notice('Opening Guide Palace…', true);
  mandar({ t: 'create', name: $('name').value, ...appearance() });
};
$('restart').onclick = () => {
  if (confirm('Discard this character and start over?')) mandar({ t: 'reset' });
};
al('session', m => {
  // Public diagnostics only. The browser keeps the private reconnect cookie HttpOnly.
  $('game').dataset.playerId = m.player_id;
  $('game').dataset.connectionId = m.connection_id;
});
al('creator', () => {
  E.ents.clear();
  E.yo = null;
  for (const key of ['stage', 'phase', 'characterId', 'roomId', 'sceneId', 'admission']) delete $('game').dataset[key];
  busy = false;
  active = true;
  E.pantalla = 'login';
  $('start').hidden = false;
  $('game').hidden = true;
  notice('');
  preview();
});
al('preview', m => {
  layers = m.capas;
  $('enter').disabled = false;
});
al('notice', m => {
  $('enter').disabled = false;
  notice(m.text, m.persistent);
});
al('busy', () => {
  busy = true;
  $('enter').disabled = true;
  $('game').hidden = true;
  notice('This player is active in another tab. Use another browser profile or a private window for a second player.', true);
});
al('mapa', m => {
  $('game').dataset.characterId = m.character_id;
  $('game').dataset.roomId = m.room_id;
  $('game').dataset.sceneId = m.scene_id;
  $('game').dataset.admission = 'loading';
  busy = false;
  active = true;
  layers = [];
  E.pantalla = 'login';
  $('start').hidden = $('game').hidden = true;
  $('location').textContent = '✦  ' + m.nombre;
  notice('Loading ' + m.nombre + '…', true);
  // A previous load can clear REMAO's loading flag during a reconnect.
  // Require the new map object even on a same-stage reload.
  const previous = E.mapa;
  function checkMap() {
    if (!E.conectado || $('game').dataset.sceneId !== String(m.scene_id)) return;
    if (E.mapa === previous || E.cargando) return setTimeout(checkMap, 40);
    const map = E.mapa;
    const cells = map?.ancho * map?.alto;
    if (map?.id !== m.id || map.v !== m.revision || !cells ||
        map.suelo?.length !== cells || map.paso?.length !== cells ||
        map.objetos?.length !== map.object_count || !E.ents.has(m.yo)) {
      notice('Map data is incomplete or outdated. Refresh to retry.', true);
      return;
    }
    $('game').dataset.admission = 'ready';
    mandar({ t: 'ready', stage: map.id, revision: map.v });
  }
  checkMap();
});
al('active', m => {
  if ($('game').dataset.sceneId !== String(m.scene_id)) return;
  $('game').dataset.admission = 'active';
  E.pantalla = 'juego';
  $('game').hidden = false;
  notice('');
  avisar();
});
// Native 'pos' tolerates a small visual error. Snap to the exact server tile
// on arrival and use the interpolated start when rejoining a moving player.
al('pos', m => {
  const e = E.ents.get(m.id);
  if (e) { e.x = m.x; e.y = m.y; }
  if (m.id === E.yo && m.settled) document.body.classList.remove('walking');
});
al('mueve', m => {
  if (m.id === E.yo) document.body.classList.add('walking');
});
for (const event of ['creator', 'mapa']) {
  al(event, () => document.body.classList.remove('walking'));
}
al('guide', m => {
  $('game').dataset.stage = m.stage;
  $('game').dataset.phase = m.phase;
  $('player').textContent = m.name;
  $('job').textContent = m.job;
  $('vitals').textContent = 'HP ' + m.hp + ' / ' + m.maxHp + '     ·     ' + m.gold + ' gold';
  $('lesson').textContent = steps[m.phase];
  $('speaker').textContent = m.phase === 'done' ? 'Welcome to Angel Lyceum' : m.speaker;
  $('text').textContent = m.text;
  $('choices').replaceChildren();
  for (const [choice, label] of Object.entries(m.choices)) {
    const button = document.createElement('button');
    button.dataset.choice = choice;
    button.textContent = label;
    button.onclick = () => mandar({ t: 'action', choice, version: m.version });
    $('choices').append(button);
  }
});
setInterval(() => {
  if (active && !busy && !E.conectado) {
    active = false;
    $('enter').disabled = true;
    notice('Disconnected. Trying to rejoin…', true);
  }
}, 500);
conectar();

// Preservation has resolved the hit already. Replay it when the hero reaches the target.
al('strike', m => {
  const target = E.ents.get(m.tgt);
  const deadline = performance.now() + 4000;
  document.body.classList.add('striking');
  function impact() {
    if (E.ents.get(m.tgt) !== target || !target) {
      document.body.classList.remove('striking');
      return;
    }
    if (E.ents.get(m.src)?.ruta.length && performance.now() < deadline) {
      requestAnimationFrame(impact);
      return;
    }
    recibir({ ...m, t: 'golpe' });
    setTimeout(() => {
      if (m.dead && E.ents.get(m.tgt) === target) recibir({ t: 'desaparece', id: m.tgt });
      document.body.classList.remove('striking');
    }, 520);
  }
  requestAnimationFrame(impact);
});
