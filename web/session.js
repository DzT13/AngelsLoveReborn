// The import map routes both REMAO scene input and our guide through this
// wrapper. Keep the pinned network module as the sole WebSocket transport.
import { al, mandar as send } from '/js/network.js?transport';
export { al, conectar, recibir } from '/js/network.js?transport';

import { E } from '/js/state.js';

let scene = null, active = false, sequence = 0;
al('mueve', m => {
  if (m.id === E.yo && Number.isInteger(m.seq)) sequence = m.seq;
});
al('session', () => { scene = null; active = false; });
al('creator', () => { scene = null; active = false; });
al('mapa', m => { scene = m.scene_id; active = false; sequence = 0; });
al('active', m => { if (m.scene_id === scene) active = true; });

export function mandar(message) {
  if (scene === null) {
    if (message.t === 'create' || message.t === 'preview') send(message);
    return;
  }
  if (!active && message.t !== 'ready') return;
  const input = { ...message, scene_id: scene };
  if (input.t === 'mover') input.seq = sequence + 1;
  send(input);
}
