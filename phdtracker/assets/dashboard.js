// Dashboard behaviour. Every action POSTs JSON to the tray app's localhost server
// (see phdtracker/server.py); the saved dashboard.html snapshot can only view.
const API = {s: ['/api/', 'date', 'start', 'end', 'minutes', 'tag'], p: ['/api/paper/', 'date', 'title']};
const OFFLINE = 'This only works when the dashboard is opened from the tray app ' +
  '(tray icon \u2192 Open dashboard), not from the saved HTML file.';

function tab(t) {
  document.querySelectorAll('.tab').forEach(e => e.hidden = e.id !== 'tab-' + t);
  document.querySelectorAll('.tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === t));
  try { history.replaceState(null, '', '#' + t); } catch (e) {}
}
tab(location.hash === '#papers' ? 'papers' : 'focus');

const q = s => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');

// POST and return {ok, ...json}, or null if the server isn't reachable.
async function call(url, body) {
  try {
    const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                body: JSON.stringify(body || {})});
    const d = await r.json().catch(() => ({}));
    return {...d, ok: r.ok};
  } catch (e) { alert(OFFLINE); return null; }
}
async function post(url, body) {
  const r = await call(url, body);
  if (!r) return;
  if (r.ok) location.reload(); else alert(r.message || 'Not saved.');
}

// ---- table rows (sessions: data-k="s", papers: data-k="p")
function edit(a) {
  const tr = a.closest('tr'), k = API[tr.dataset.k], c = tr.cells;
  if (tr.dataset.e) { save(tr); return; }
  tr.dataset.e = 1;
  for (let i = 0; i < k.length - 1; i++) c[i].innerHTML = '<input value="' + q(c[i].textContent) + '">';
  a.textContent = 'save';
}
function save(tr) {
  const k = API[tr.dataset.k], b = {i: +tr.dataset.i};
  k.slice(1).forEach((f, i) => b[f] = tr.cells[i].querySelector('input').value.trim());
  post(k[0] + 'update', b);
}
function del_(a) {
  const tr = a.closest('tr');
  if (confirm('Delete this entry?')) post(API[tr.dataset.k][0] + 'delete', {i: +tr.dataset.i});
}

// ---- forms
function addPaper(e) {
  e.preventDefault(); const f = e.target.elements;
  post('/api/paper/add', {date: f.pdate.value, title: f.ptitle.value.trim()});
}
function toggleGoals() {
  const f = document.getElementById('gform'); f.hidden = !f.hidden;
  if (!f.hidden) f.elements.hours.focus();
}
function saveGoals(e) {
  e.preventDefault(); const f = e.target.elements;
  post('/api/goals', {hours: f.hours.value, papers: f.papers.value});
}

// ---- data folder bar
async function importCsv(input) {
  const files = [...input.files]; input.value = '';
  if (!files.length) return;
  const payload = await Promise.all(files.map(async f => ({name: f.name, text: await f.text()})));
  const r = await call('/api/import', {files: payload});
  if (!r) return;
  alert(r.message || 'Import failed.');
  if (r.ok && r.added) location.reload();
}
async function changeFolder(btn) {
  const label = btn.textContent;
  btn.disabled = true; btn.textContent = 'Choose a folder in the dialog\u2026';
  const r = await call('/api/folder');
  btn.disabled = false; btn.textContent = label;
  if (!r) return;
  if (r.message) alert(r.message);
  if (r.changed) location.reload();
}
