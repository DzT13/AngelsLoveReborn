const $ = id => document.getElementById(id);
let register = false;

async function request(action, data) {
  const response = await fetch('/ws/account/' + action, data ? {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data)
  } : { cache: 'no-store' });
  if (!response.headers.get('Content-Type')?.includes('application/json')) {
    throw Error('Server unavailable. Please try again.');
  }
  const result = await response.json();
  if (!response.ok) throw Error(result.error);
  return result;
}

$('switchMode').onclick = () => {
  register = !register;
  $('accountTitle').textContent = $('submitAccount').textContent = register ? 'Create account' : 'Sign in';
  $('switchMode').textContent = register ? 'Back to sign in' : 'Register with an invite';
  $('registration').hidden = $('invite').disabled = !register;
  $('invite').required = register;
  $('password').autocomplete = register ? 'new-password' : 'current-password';
  $('error').textContent = $('password').value = $('invite').value = '';
  $('transfer').checked = false;
  $('username').focus();
};

$('credentials').onsubmit = async event => {
  event.preventDefault();
  $('submitAccount').disabled = $('switchMode').disabled = true;
  $('error').textContent = '';
  const data = { username: $('username').value, password: $('password').value };
  if (register) Object.assign(data, { invite: $('invite').value.trim(), import_save: $('transfer').checked });
  try {
    await request(register ? 'register' : 'login', data);
    location.reload();
  } catch (error) {
    $('error').textContent = error.message;
    $('submitAccount').disabled = $('switchMode').disabled = false;
  }
};

$('logout').onclick = async () => {
  try {
    await request('logout', {});
    location.reload();
  } catch {
    alert('Sign out failed. Reconnect and try again.');
  }
};

async function start() {
  const { username, legacy } = await request('status');
  if (!username) {
    $('legacy').hidden = !legacy;
    $('accountHint').textContent = legacy
      ? 'Local character found. You can import it when you register.'
      : 'Private server · Invitation required for new accounts';
    $('credentials').hidden = false;
    return;
  }
  $('logout').title = 'Signed in as ' + username;
  $('logout').hidden = false;
  $('account').hidden = true;
  $('toast').hidden = false;
  await import('/client.js');
  const { E } = await import('/js/state.js');
  // The pinned transport retries after a restart. Return to sign-in only
  // when the server actually confirms that the session has changed.
  setInterval(async () => {
    if (E.conectado) return;
    try {
      if ((await request('status')).username !== username) location.reload();
    } catch { /* Server may still be restarting. */ }
  }, 1200);
}

start().catch(() => {
  $('account').hidden = false;
  $('accountHint').textContent = 'Unable to connect. Reload this page to try again.';
});
