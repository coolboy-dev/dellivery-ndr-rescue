// Server-rendered fragments keep browser and ops views on one authoritative timeline.
const alertBox = document.querySelector('#alert');
const timeline = () => document.querySelector('.history, .scroll');
let busy = false;
let generation = 0;

function showError(message) {
  alertBox.textContent = message;
  alertBox.hidden = false;
}
function bottom() {
  const el = timeline();
  if (el) el.scrollTop = el.scrollHeight;
}
async function refresh() {
  const ticket = ++generation;
  const response = await fetch(location.href, {cache: 'no-store'});
  if (!response.ok) throw Error('Could not refresh. Check your connection or sign in again.');
  const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
  if (ticket !== generation) return;
  for (const old of document.querySelectorAll('[data-live]')) {
    const next = doc.querySelector('[data-live="' + old.dataset.live + '"]');
    if (!next || old.isEqualNode(next)) continue;
    const scroll = old.querySelector('.history') || old;
    const pinned = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 48;
    const draft = old.querySelector('[data-send]');
    if (draft) {
      const replacement = next.querySelector('[data-send]');
      if (replacement && draft.dataset.send === replacement.dataset.send) {
        replacement.replaceWith(draft);
      }
    }
    const top = scroll.scrollTop;
    old.replaceWith(next);
    const updated = next.querySelector('.history') || next;
    updated.scrollTop = pinned && !next.classList.contains('cases') ? updated.scrollHeight : top;
  }
  document.querySelector('.live')?.classList.remove('stale');
}
async function post(url, text = '', form = null) {
  if (busy) return;
  busy = true;
  generation++;
  alertBox.hidden = true;
  try {
    const response = await fetch(url, {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-NDR': 'browser'},
      body: JSON.stringify({text})
    });
    const result = await response.json();
    if (!response.ok) throw Error(result.detail || 'Request failed');
    if (result.chat_id) {
      location.assign('/chat/' + result.chat_id);
      return;
    }
    if (url.startsWith('/ops/')) {
      const selected = new URL(location.href);
      selected.searchParams.set('case', url.split('/')[2]);
      history.replaceState(null, '', selected);
    }
    if (form) form.reset();
    await refresh();
    bottom();
    form?.elements.text.focus();
  } catch (error) {
    showError(error.message);
  } finally {
    busy = false;
  }
}
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (button?.dataset.demo) post('/demo/' + button.dataset.demo);
  if (button?.dataset.try) {
    button.querySelector('small').textContent = 'Creating a sandbox shipment…';
    post('/try/' + button.dataset.try, document.querySelector('[name=lang]:checked').value);
  }
  if (button?.dataset.say) post(document.querySelector('[data-send]').dataset.send, button.dataset.say);
  if (button?.dataset.action) post(button.dataset.action);
});
document.addEventListener('submit', event => {
  const form = event.target;
  if (!form.dataset.send) return;
  event.preventDefault();
  const message = form.elements.text.value.trim();
  if (message) post(form.dataset.send, message, form);
});
if (document.querySelector('[data-poll]')) {
  bottom();
  setInterval(async () => {
    if (busy || document.hidden) return;
    try {
      await refresh();
    } catch (error) {
      document.querySelector('.live')?.classList.add('stale');
      showError(error.message);
    }
  }, 4000);
}
