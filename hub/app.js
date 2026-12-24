'use strict';
const $ = (id) => document.getElementById(id);
const labels = {
  recovery: 'Recuperação',
  app: 'Aplicação A',
  trial: 'Em teste',
  queued: 'Na fila',
  issued: 'Entregue',
  confirmed: 'Confirmada',
  failed: 'Falhou',
  cancelled: 'Cancelada',
};
const fmt = (ts) => new Date(ts * 1000).toLocaleString('pt-BR');
const mac = (hex) => hex.match(/../g).join(':');
let secret = '',
  active = '',
  fleet,
  pending,
  timer,
  seq = 0;
function node(tag, text, cls = '') {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function error(err) {
  const box = $('notice');
  (document.querySelector('dialog[open]') || document.body).append(box);
  box.textContent = err.message;
  box.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (box.hidden = true), 6500);
}
async function api(path, body) {
  const headers = { Authorization: 'Bearer ' + secret };
  if (body && !(body instanceof File)) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const res = await fetch('/admin/' + path, {
    headers,
    method: body ? 'POST' : 'GET',
    body,
    redirect: 'error',
    signal: AbortSignal.timeout(20000),
  });
  if (res.status === 401) throw Error('Chave inválida. Confira o acesso no omaserver.');
  if (res.status === 413) throw Error('Arquivo maior que o slot A (2.432 KiB).');
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === 'string' ? data.detail : 'Confira os dados e tente novamente.',
    );
  return data;
}
function online(b) {
  return !b.revoked && b.seen && fleet.now - b.seen <= 60;
}
function draw(points) {
  $('plot').replaceChildren();
  $('plot').toggleAttribute('hidden', points.length < 2);
  $('range').textContent = 'Aguardando amostras de sinal.';
  if (points.length < 2) return;
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  const r = points.map((p) => p.rssi),
    lo = Math.min(...r) - 3,
    hi = Math.max(...r) + 3;
  line.setAttribute(
    'points',
    points
      .map(
        (p, i) => `${4 + (312 * i) / (points.length - 1)},${60 - (54 * (p.rssi - lo)) / (hi - lo)}`,
      )
      .join(' '),
  );
  $('plot').append(line);
  $('range').textContent = `${points.length} amostras · ${lo + 3} a ${hi - 3} dBm`;
}
function render(b, h) {
  $('detail').hidden = false;
  $('title').textContent = b.name;
  $('address').textContent = mac(b.mac);
  $('metrics').replaceChildren();
  $('mode').textContent = statusOf(b) + (b.version ? ` · v${b.version}` : '');
  $('mode').className = online(b) ? (b.mode === 'app' ? 'online' : 'wait') : '';
  $('rssi').textContent = online(b) && b.rssi != null ? `${b.rssi} dBm` : 'Sem sinal atual';
  const metrics = {
    'Último contato': b.seen ? fmt(b.seen) : 'Nunca',
    'Heap livre': b.heap == null ? '—' : `${Math.round(b.heap / 1024)} KiB`,
    'Ligada há': b.uptime == null ? '—' : `${Math.floor(b.uptime / 60)} min ${b.uptime % 60} s`,
    'Reset (IDF)': b.reset ?? '—',
  };
  for (const [k, v] of Object.entries(metrics)) {
    const div = node('div', '');
    div.append(node('dt', k), node('dd', v));
    $('metrics').append(div);
  }
  draw(h.points);
  const prev = $('images').value;
  $('images').replaceChildren(new Option('Selecione uma versão', ''));
  for (const f of fleet.images) {
    const opt = new Option(`v${f.version} · ${f.size / 1024} KiB · ${f.sha.slice(0, 12)}`, f.sha);
    opt.disabled = b.mode === 'app' && f.version <= b.version;
    $('images').append(opt);
  }
  $('images').value = prev;
  const job = h.jobs[0];
  $('cancel').hidden = job?.state !== 'queued';
  $('cancel').onclick =
    job?.state === 'queued'
      ? () =>
          api('cancel/' + job.id, {})
            .then(refresh)
            .catch(error)
      : null;
  $('revoke').disabled = !!b.revoked;
  const blocked =
    !online(b) || b.mode === 'trial' || ['queued', 'issued', 'trial'].includes(job?.state);
  $('reason').textContent = !online(b)
    ? 'Aguardando contato da placa.'
    : blocked
      ? 'Aguarde a conclusão da ordem atual.'
      : '';
  $('images').onchange = () => {
    $('deploy').disabled = blocked || !$('images').value || $('images').selectedOptions[0].disabled;
  };
  $('images').onchange();
  $('jobs').replaceChildren();
  if (!job) $('jobs').textContent = 'Nenhum envio para esta placa.';
  for (const j of h.jobs) {
    const row = node('p', `#${j.id} · v${j.version}`);
    row.append(
      node('b', labels[j.state]),
      node('small', `${fmt(j.updated)} · ${j.sha.slice(0, 12)}`),
    );
    $('jobs').append(row);
  }
}
function statusOf(b) {
  return b.revoked
    ? 'Revogada'
    : !b.seen
      ? 'Não conectada'
      : !online(b)
        ? 'Offline'
        : labels[b.mode];
}
async function refresh() {
  const ticket = ++seq;
  const result = await api('fleet');
  if (ticket !== seq) return;
  fleet = result;
  $('counts').textContent =
    `${fleet.boards.filter(online).length} online de ${fleet.boards.length}`;
  $('empty').hidden = !!fleet.boards.length;
  if (!fleet.boards.some((b) => b.mac === active)) {
    active = '';
    $('detail').hidden = true;
  }
  $('hint').hidden = !fleet.boards.length || !!active;
  $('catalog').replaceChildren();
  if (!fleet.images.length)
    $('catalog').append(node('p', 'Selecione uma placa para validar o primeiro arquivo.'));
  for (const f of fleet.images) {
    const row = node('p', '');
    row.append(
      node('b', `v${f.version}`),
      node('code', f.sha.slice(0, 12)),
      node('small', `${f.size / 1024} KiB`),
    );
    $('catalog').append(row);
  }
  const focused = document.activeElement?.dataset?.mac;
  $('boards').replaceChildren();
  for (const b of fleet.boards) {
    const btn = node('button', '');
    btn.setAttribute('aria-pressed', String(active === b.mac));
    const left = node('span', ''),
      right = node('span', ''),
      last = node('span', '');
    left.append(node('b', b.name), node('small', mac(b.mac)));
    const status = statusOf(b);
    btn.dataset.mac = b.mac;
    right.append(
      node('b', status, online(b) ? (b.mode === 'app' ? 'online' : 'wait') : ''),
      node('small', b.version ? `v${b.version}` : '—'),
    );
    last.append(
      node('b', !online(b) || b.rssi == null ? '—' : `${b.rssi} dBm`),
      node('small', b.seen ? `há ${Math.max(0, fleet.now - b.seen)} s` : 'Sem contato'),
    );
    btn.append(left, right, last);
    btn.onclick = () => {
      active = b.mac;
      $('detail').hidden = true;
      $('images').value = '';
      refresh().catch(error);
    };
    $('boards').append(btn);
    if (focused === b.mac) btn.focus({ preventScroll: true });
  }
  const b = fleet.boards.find((b) => b.mac === active);
  if (b) {
    const history = await api('history/' + active);
    if (ticket === seq) render(b, history);
  }
}
$('key').oninvalid = (e) => {
  e.preventDefault();
  $('loginError').textContent = 'Informe a chave de administrador.';
  $('key').focus();
};
$('key').oninput = () => {
  $('loginError').textContent = '';
};
$('login').onsubmit = async (e) => {
  e.preventDefault();
  secret = $('key').value.trim();
  $('enter').disabled = true;
  try {
    await refresh();
    $('key').value = '';
    $('entry').hidden = true;
    $('panel').hidden = false;
    $('logout').hidden = false;
  } catch (err) {
    $('loginError').textContent = err.message;
    secret = '';
  } finally {
    $('enter').disabled = false;
  }
};
$('logout').onclick = () => {
  secret = '';
  $('issued').value = '';
  location.reload();
};
$('refresh').onclick = () => refresh().catch(error);
setInterval(() => {
  if (
    !$('panel').hidden &&
    !document.querySelector('dialog[open]') &&
    !document.hidden &&
    document.activeElement !== $('images')
  )
    refresh().catch(error);
}, 10000);
$('add').onclick = () => {
  $('enrol').showModal();
  $('name').focus();
};
$('close').onclick = () => $('enrol').close();
$('enrol').onclose = () => {
  $('issued').value = '';
  $('create').reset();
  $('credentials').hidden = true;
  $('create').hidden = false;
};
$('create').onsubmit = async (e) => {
  e.preventDefault();
  $('save').disabled = true;
  try {
    const addr = $('mac')
      .value.trim()
      .toLowerCase()
      .replace(/[:\s-]/g, '');
    if (!/^[0-9a-f]{12}$/.test(addr)) throw Error('Informe os 12 dígitos hexadecimais do MAC.');
    const r = await api('boards', { mac: addr, name: $('name').value.trim() });
    $('issued').value = r.token;
    $('credentials').hidden = false;
    $('create').hidden = true;
    $('issued').select();
    active = addr;
    $('detail').hidden = true;
    $('images').value = '';
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    $('save').disabled = false;
  }
};
$('file').onchange = () => {
  $('filename').textContent = $('file').files[0]?.name || 'Escolher arquivo';
  $('verify').disabled = !$('file').files.length;
};
$('verify').onclick = async () => {
  $('verify').disabled = true;
  $('verify').textContent = 'Verificando…';
  try {
    const target = active;
    const f = await api('images', $('file').files[0]);
    await refresh();
    if (target !== active) return;
    $('images').value = f.sha;
    $('images').onchange();
    $('file').value = '';
  } catch (err) {
    error(err);
  } finally {
    $('verify').textContent = 'Verificar assinatura';
    $('file').onchange();
  }
};
function review(revoke) {
  const b = fleet.boards.find((x) => x.mac === active);
  const image = fleet.images.find((x) => x.sha === $('images').value);
  $('action').textContent = revoke ? 'Revogar acesso?' : 'Substituir a aplicação A?';
  $('summary').textContent =
    `${b.name} · ${mac(b.mac)}\n\n` +
    (revoke
      ? 'O token deixará de funcionar. Será necessário provisionar a placa novamente por USB.'
      : `Versão ${image.version} · ${image.size / 1024} KiB\nSHA-256: ${image.sha}\n\nA placa ficará indisponível durante o envio. Se falhar, aguardará outra ordem na recuperação.`);
  pending = revoke
    ? ['revoke/' + b.mac, {}]
    : ['jobs', { mac: b.mac, sha: image.sha, confirm: true }];
  $('approve').textContent = revoke ? 'Revogar acesso' : 'Confirmar envio';
  $('confirm').showModal();
}
$('deploy').onclick = () => review(false);
$('revoke').onclick = () => review(true);
$('back').onclick = () => $('confirm').close();
$('approve').onclick = async () => {
  $('approve').disabled = true;
  try {
    await api(...pending);
    $('confirm').close();
    await refresh();
  } catch (err) {
    error(err);
  } finally {
    $('approve').disabled = false;
  }
};
