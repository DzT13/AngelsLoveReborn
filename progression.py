"""Versioned character data for the browser adapter. No native imports needed for migration."""
import secrets

VERSION = 1
BASE_FIELDS = (
    'char_id', 'entity_id', 'nombre', 'stage', 'hp', 'hp_max', 'mp', 'mp_max',
    'tutorial', 'class_id', 'nivel', 'exp', 'habilidades', 'barra', 'apariencia',
)
EXTRA_FIELDS = (
    'quests', 'checkpoint_stage', 'checkpoint_x', 'checkpoint_y', 'hablo_michael',
    'faction', 'permisos', 'creditos', 'rango',
)


def upgrade(data):
    """Assign missing identities once. Old clients stored no native instance bytes."""
    if 'version' in data:
        raise ValueError('Unexpected versioned row in an unversioned database')
    character = data['character']
    if set(character) != set(BASE_FIELDS) or not {
        'style', 'job', 'phase', 'gold', 'sp', 'bag', 'amounts', 'kills', 'monsters'
    } <= data.keys():
        raise ValueError('Incomplete legacy character')
    if character['stage'] not in (51, 57, 41) or len(data['style']) != 4:
        raise ValueError('Unrecognized character or map')
    character.update(quests=[], checkpoint_stage=0, checkpoint_x=0, checkpoint_y=0,
                     hablo_michael=False, faction='Heaven', permisos=[], creditos=0, rango=1,
                     banco_habilidades=[], hechizos_aprendidos=[], mejoras=[], quest_kills=[])
    data['version'] = VERSION
    data['instances'] = [[slot, secrets.token_hex(8)] for slot, _ in data['bag']]
    unpack(data)
    return data


def pack(p, session, style, job, phase, instances):
    character = {key: getattr(p, key) for key in BASE_FIELDS + EXTRA_FIELDS}
    # Preservation uses integer slots and both string and tuple quest keys.
    # Store pairs instead of JSON objects so keys round-trip without coercion.
    character.update(banco_habilidades=list(p.banco_habilidades.items()),
                     hechizos_aprendidos=sorted(p.hechizos_aprendidos),
                     mejoras=list(p.mejoras.items()), quest_kills=list(p.quest_kills.items()))
    return dict(version=VERSION, character=character, style=style, job=job, phase=phase,
                gold=session.oro, sp=session.sp, bag=list(session.inventario.items()),
                amounts=list(session.cantidades.items()),
                instances=[(slot, instances[slot].hex()) for slot in session.inventario],
                kills=session.slarm_kills,
                monsters=[(i, m.hp) for i, m in session.monstruos.items()
                          if p.stage == 57 and m.npc_type == 224])


def unpack(data):
    if data.get('version') != VERSION:
        raise ValueError('Unsupported character save version')
    bag = dict(data['bag'])
    ids = {slot: bytes.fromhex(value) for slot, value in data['instances']}
    if (len(bag) != len(data['bag']) or len(ids) != len(data['instances']) or
            ids.keys() != bag.keys() or len(set(ids.values())) != len(ids) or
            any(len(uid) != 8 or not any(uid) for uid in ids.values())):
        raise ValueError('Invalid or repeated inventory identity')
    character = dict(data['character'])
    character.update(inventario=bag, cantidades=dict(data['amounts']),
                     oro=data['gold'], sp=data['sp'],
                     habilidades=[tuple(row) for row in character['habilidades']],
                     quests=[tuple(row) for row in character['quests']],
                     banco_habilidades=dict(character['banco_habilidades']),
                     hechizos_aprendidos=set(character['hechizos_aprendidos']),
                     mejoras=dict(character['mejoras']),
                     quest_kills={tuple(k) if isinstance(k, list) else k: v
                                  for k, v in character['quest_kills']})
    return character, ids
