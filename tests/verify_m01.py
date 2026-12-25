"""Exercise two independent players against one running loopback server."""
import argparse
import shutil
from account_helper import test_server, register

from playwright.sync_api import sync_playwright


def wait_creator(page):
    page.wait_for_function("""() => !document.getElementById('start').hidden &&
        !document.getElementById('enter').disabled && document.getElementById('game').dataset.playerId""")


def create(page, name, body):
    wait_creator(page)
    page.fill('#name', name)
    page.select_option('#body', body)
    page.click('#enter')
    page.wait_for_function("name => document.getElementById('player').textContent === name", arg=name)
    page.wait_for_function("""async () => {
      const { E } = await import('/js/state.js');
      return document.getElementById('game').dataset.admission === 'active' &&
        E.mapa?.id === 51 && E.mapa.suelo && E.ents.has(E.yo);
    }""")


def snapshot(page):
    return page.evaluate("""async () => {
      const { E } = await import('/js/state.js');
      const text = id => document.getElementById(id).textContent;
      return {...document.getElementById('game').dataset, entity: E.yo,
        names: [...E.ents.values()].filter(e => e.tipo === 'jugador').map(e => e.nombre),
        name: text('player'), job: text('job'), stats: text('vitals'), line: text('text')};
    }""")


def act(page, choice):
    button = page.locator(f'#choices [data-choice="{choice}"]').element_handle()
    button.click()
    button.wait_for_element_state('hidden')


def resume(page, before):
    page.reload()
    page.wait_for_function("() => !document.getElementById('game').hidden")
    after = snapshot(page)
    for key in ('connectionId', 'sceneId'):
        assert after[key] != before[key], key
    for key in before.keys() - {'connectionId', 'sceneId'}:
        assert after[key] == before[key], (key, before[key], after[key])
    return after


def run_pair(browser, url, db, scenario):
    errors = []
    first, second = browser.new_context(), browser.new_context()
    a, b = first.new_page(), second.new_page()
    for page in (a, b):
        page.set_default_timeout(90000)
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('response', lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None)
        page.goto(url)
        register(page, db)
    scenario(a, b)
    first.close()
    second.close()
    assert not errors, errors[:5]


def check_ownership(a, b):
    first = a.context
    create(a, 'Raine', 'g')
    create(b, 'Sol', 'b')
    one, two = snapshot(a), snapshot(b)
    for key in ('playerId', 'connectionId', 'characterId', 'roomId', 'sceneId', 'entity'):
        assert one[key] and one[key] != two[key], key
    assert one['names'] == ['Raine'] and two['names'] == ['Sol']
    assert one['stage'] == two['stage'] == '51'
    print('Two simultaneous Guide Palace players with private rooms', flush=True)

    duplicate = first.new_page()
    duplicate.goto(a.url)
    duplicate.wait_for_selector('#toast:text("active in another tab")')
    assert duplicate.locator('#enter').is_disabled()
    duplicate.close()
    act(a, 'talk')
    assert 'Raine' in snapshot(a)['line']
    assert snapshot(b) == two
    act(b, 'talk')
    assert 'Sol' in snapshot(b)['line']
    resume(a, snapshot(a))
    print('Duplicate tab refused and mid-dialogue reconnect restored the owner', flush=True)

    for _ in range(5):
        act(a, 'next')
        act(b, 'next')
    act(a, 'Swordsman')
    act(b, 'Mage')
    assert snapshot(a)['job'] == 'Swordsman'
    assert snapshot(b)['job'] == 'Mage'
    act(b, 'talk')
    saved = snapshot(b)
    a.once('dialog', lambda dialog: dialog.accept())
    a.click('#restart')
    wait_creator(a)
    assert snapshot(b) == saved
    create(a, 'Nova', 'b')
    replacement = snapshot(a)
    assert replacement['playerId'] == one['playerId']
    assert replacement['job'] == 'Novice'
    for key in ('entity', 'characterId', 'roomId', 'sceneId'):
        assert replacement[key] not in (one[key], two[key]), key
    assert snapshot(b) == saved
    resume(b, saved)
    act(b, 'next')
    assert snapshot(a) == replacement
    print('Restart, character replacement and other player reconnect stayed isolated', flush=True)


def graduate(a, b):
    create(a, 'Indigo', 'b')
    create(b, 'Jade', 'g')
    stages = {a: [], b: []}
    for _ in range(60):
        for page, job in ((a, 'Bowman'), (b, 'Warrior')):
            phase = page.get_attribute('#game', 'data-phase')
            if phase == 'done':
                continue
            choice = job if phase == 'job' else page.locator('#choices button').first.get_attribute('data-choice')
            act(page, choice)
        one, two = snapshot(a), snapshot(b)
        if one['stage'] != '41' or two['stage'] != '41':
            assert one['roomId'] != two['roomId']
            assert one['names'] == ['Indigo'] and two['names'] == ['Jade']
        for page, state in ((a, one), (b, two)):
            if stages[page][-1:] != [state['stage']]:
                stages[page].append(state['stage'])
        if one['phase'] == two['phase'] == 'done':
            break
    for page in (a, b):
        assert stages[page] == ['51', '57', '41'], stages[page]
        assert snapshot(page)['phase'] == 'done'


def check_tutorial(a, b):
    graduate(a, b)
    for page in (a, b):
        page.wait_for_selector('#game[data-admission="active"]', state='attached')
    for page, job in ((a, 'Bowman'), (b, 'Warrior')):
        state = snapshot(page)
        assert state['phase'] == 'done' and state['job'] == job and '18 gold' in state['stats'], state
        resume(page, state)
        print(state['name'], job, 'reconnected in Angel Lyceum', state['stats'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8095)
    parser.add_argument('--client', help='Start an isolated temporary server with this client')
    args = parser.parse_args()
    with test_server(args) as (url, db), sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('chromium'))
        run_pair(browser, url, db, check_ownership)
        run_pair(browser, url, db, check_tutorial)
        browser.close()
    print('M01 browser verification passed.')
