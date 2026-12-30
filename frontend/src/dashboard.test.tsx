import React from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { Dashboard } from './main';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('shows scheduled observations and distinguishes missing source data', async () => {
  let failed = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/scheduled' && failed ? {ok:false, status:501} :
    {ok:true, json: async () => url === '/api/scheduled' ? [{task_id:'a', name:'send', queue:'mail', eta:'2026-01-01T12:00:00-05:00'}] : []}));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Tâches prévues'});
  expect(within(section).getByText(/send/)).toHaveTextContent('mail');
  expect(within(section).getByText('2026-01-01T12:00:00-05:00')).toHaveAttribute('datetime', '2026-01-01T12:00:00-05:00');
  failed = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Tâches prévues indisponibles.')).toBeInTheDocument();
});

test('shows empty scheduled snapshot without implying unavailable data', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => ({ok:true, json: async () => []})));
  render(<Dashboard />);
  expect(await screen.findByText('Aucune tâche prévue dans cet instantané.')).toBeInTheDocument();
});

test('summarizes filtered events and distinct tasks per queue without inventing data', async () => {
  let failed = false;
  const events = [
    {task_id:'task-a', state:'retry', occurred_at:'2026-01-01T00:00:00Z', queue:'mail', worker:'w'},
    {task_id:'task-a', state:'retry', occurred_at:'2026-01-01T00:01:00Z', queue:'mail', worker:'w'},
    {task_id:'task-a', state:'failure', occurred_at:'2026-01-01T00:02:00Z', queue:'mail', worker:'w'},
    {task_id:'task-b', state:'failure', occurred_at:'2026-01-01T00:03:00Z', queue:'other', worker:'w'},
  ];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/events' && failed
    ? {ok:false, status:503} : {ok:true, json: async () => url === '/api/events' ? events : []}));
  render(<Dashboard />);
  expect(await screen.findByText(/Échecs : 1 — Tentatives : 2 — Tâches distinctes : 1/)).toBeInTheDocument();
  expect(screen.getByRole('searchbox', {name:'File'}).compareDocumentPosition(screen.getByText('Synthèse des événements filtrés')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(/Échecs : 1 — Tentatives : 0 — Tâches distinctes : 1/)).toBeInTheDocument();
  fireEvent.change(screen.getByRole('combobox', {name:'État'}), {target:{value:'retry'}});
  expect(screen.getByText(/Échecs : 0 — Tentatives : 2 — Tâches distinctes : 1/)).toBeInTheDocument();
  expect(screen.queryByText(/Échecs : 1 — Tentatives : 0/)).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole('searchbox', {name:'File'}), {target:{value:'missing'}});
  expect(screen.getByText('Aucun événement ne correspond aux filtres.')).toBeInTheDocument();
  expect(screen.queryByText('Synthèse des événements filtrés')).not.toBeInTheDocument();
  failed = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await screen.findByText('Événements indisponibles.')).toBeInTheDocument();
  expect(screen.queryByText('Synthèse des événements filtrés')).not.toBeInTheDocument();
});

test('filters events by queue and state while preserving repeated events and reset', async () => {
  const events = [
    {task_id:'task-a', state:'retry', occurred_at:'2026-01-01T00:00:00Z', queue:'mail', worker:'w'},
    {task_id:'task-a', state:'retry', occurred_at:'2026-01-01T00:01:00Z', queue:'mail', worker:'w'},
    {task_id:'task-b', state:'failure', occurred_at:'2026-01-01T00:02:00Z', queue:'billing', worker:'w'},
  ];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () => url === '/api/events' ? events : []})));
  render(<Dashboard />);
  expect(await screen.findAllByText('task-a')).toHaveLength(2);
  fireEvent.change(screen.getByRole('searchbox', {name:'File'}), {target:{value:'MAIL'}});
  fireEvent.change(screen.getByRole('combobox', {name:'État'}), {target:{value:'retry'}});
  expect(screen.getAllByText('task-a')).toHaveLength(2);
  expect(screen.queryByText('task-b')).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole('combobox', {name:'État'}), {target:{value:'failure'}});
  expect(screen.getByText('Aucun événement ne correspond aux filtres.')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', {name:'Réinitialiser les filtres'}));
  expect(screen.getAllByText('task-a')).toHaveLength(2);
  expect(screen.getByText('task-b')).toBeInTheDocument();
  expect(screen.getByRole('searchbox', {name:'File'})).toHaveValue('');
  expect(screen.getByRole('combobox', {name:'État'})).toHaveValue('');
});

test('bounds session history and skips failed measurements until recovery', async () => {
  let depth = 0;
  let failed = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/queues' && failed
    ? {ok:false, status:503} : {ok:true, json: async () => url === '/api/queues' ? [{name:'mail', depth}] : []}));
  render(<Dashboard />);
  const history = await screen.findByRole('region', {name:'Historique de la session'});
  expect(await within(history).findByText('mail : 0')).toBeInTheDocument();
  failed = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await screen.findByText('Files indisponibles.')).toBeInTheDocument();
  expect(within(history).getAllByText(/mail :/)).toHaveLength(1);
  failed = false;
  for (depth = 1; depth <= 11; depth++) {
    fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
    await within(history).findByText(`mail : ${depth}`);
  }
  expect(within(history).getAllByText(/mail :/)).toHaveLength(10);
  expect(within(history).queryByText('mail : 0')).not.toBeInTheDocument();
  expect(within(history).queryByText('mail : 1')).not.toBeInTheDocument();
  expect(within(history).getByText('mail : 11')).toBeInTheDocument();
});

test('shows threshold alerts and recovery with text labels', async () => {
  let recovered = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () => url === '/api/queue-alerts' ? [
    {queue:'mail', threshold:3, depth:recovered ? 1 : 3, state:recovered ? 'normal' : 'alert'},
    {queue:'unknown-queue', threshold:5, depth:null, state:'unknown'}] : []})));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Alertes de profondeur'});
  expect(within(section).getByText(/Seuil atteint/)).toHaveTextContent('Seuil : 3');
  expect(within(section).getByText(/État inconnu/)).toHaveTextContent('Profondeur : inconnue');
  recovered = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await waitFor(() => expect(within(section).getByText(/Normal/)).toHaveTextContent('Profondeur : 1'));
});

test('distinguishes unconfigured alerts from endpoint failure', async () => {
  let failed = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/queue-alerts' && failed
    ? {ok:false, status:503} : {ok:true, json: async () => url === '/api/queues' ? [{name:'mail', depth:2}] : []}));
  render(<Dashboard />);
  expect(await screen.findByText('Aucun seuil configuré.')).toBeInTheDocument();
  failed = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await screen.findByText('Alertes indisponibles.')).toBeInTheDocument();
  expect(screen.getByRole('alert')).toHaveTextContent('queue-alerts : HTTP 503');
  expect(within(screen.getByRole('region', {name:'Files'})).getByText('mail')).toBeInTheDocument();
});

test('distinguishes unavailable queues from an empty queue after recovery', async () => {
  let available = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/queues' && !available) return {ok:false, status:503};
    if (url === '/api/wait-times') return {ok:true, json: async () => ({available:false, observations:[], summary:[]})};
    return {ok:true, json: async () => url === '/api/queues' ? [{name:'mail', depth:0}] : []};
  }));
  render(<Dashboard />);
  expect(await screen.findByRole('alert')).toHaveTextContent('queues : HTTP 503');
  const queues = screen.getByRole('region', {name:'Files'});
  expect(within(queues).getByText('Files indisponibles.')).toBeInTheDocument();
  expect(within(queues).queryByText('0')).not.toBeInTheDocument();
  expect(screen.queryByText('Messages en attente')).not.toBeInTheDocument();
  available = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(queues).findByText('mail')).toBeInTheDocument();
  expect(within(queues).getByText('0')).toBeInTheDocument();
  expect(screen.getByText('Messages en attente').nextElementSibling).toHaveTextContent('0');
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('shows inferred availability as text and refreshes after recovery', async () => {
  let recovered = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () => {
    if (url === '/api/workers') return [{name:'w1', status:'online', queues:[]}, {name:'w2', status:'online', queues:[]}];
    if (url === '/api/heartbeats') return [{worker:'w1', state: recovered ? 'fresh' : 'stale', last_heartbeat:null, availability: recovered ? 'online' : 'offline'}, {worker:'w2', state:'unknown', last_heartbeat:null, availability:'unknown'}];
    return [];
  }})));
  render(<Dashboard />);
  const row = await screen.findByRole('row', {name:/w1/});
  expect(within(row).getByText('Hors ligne')).toBeInTheDocument();
  expect(within(screen.getByRole('row', {name:/w2/})).getByText('Inconnu')).toBeInTheDocument();
  expect(screen.getByRole('columnheader', {name:'Disponibilité déduite'})).toBeInTheDocument();
  recovered = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await waitFor(() => expect(within(row).getByText('En ligne')).toBeInTheDocument());
});

test('shows availability unavailable when heartbeat endpoint fails', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/heartbeats'
    ? {ok:false, status:503} : {ok:true, json: async () => url === '/api/workers' ? [{name:'w1', status:'online', queues:[]}] : []}));
  render(<Dashboard />);
  const row = await screen.findByRole('row', {name:/w1/});
  expect(within(row).getByText('Indisponible')).toBeInTheDocument();
});

test('keeps the queue total exact beyond the safe integer range', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () =>
    url === '/api/queues' ? [{name:'a', depth:Number.MAX_SAFE_INTEGER}, {name:'b', depth:2}] : []
  })));
  render(<Dashboard />);
  expect(await screen.findByText('9007199254740993')).toBeInTheDocument();
});

test('shows snapshot data and refreshes on demand', async () => {
  const payloads: Record<string, unknown> = {
    '/api/workers': [{name:'w1', status:'online', queues:['mail']}],
    '/api/queues': [{name:'mail', depth:3}],
    '/api/heartbeats': [{worker:'w1', state:'stale', last_heartbeat:null}],
    '/api/events': [{task_id:'task-1', state:'retry', occurred_at:'2026-01-01T00:00:00Z', queue:'mail', worker:'w1'}],
    '/api/queue-alerts': [],
    '/api/scheduled': [],
    '/api/queue-worker-diagnostics': [],
    '/api/wait-times': {available:false, observations:[], summary:[]},
  };
  const fetcher = vi.fn(async (url: string) => ({ok:true, json: async () => payloads[url]}));
  vi.stubGlobal('fetch', fetcher);
  render(<Dashboard />);
  expect(await screen.findByText('task-1')).toBeInTheDocument();
  expect(screen.getByText('stale')).toBeInTheDocument();
  expect(screen.getByRole('region', {name:'Tableau des workers'})).toHaveAttribute('tabindex', '0');
  expect(screen.getByRole('region', {name:'Tableau des événements'})).toHaveAttribute('tabindex', '0');
  expect(screen.getAllByText('3')).toHaveLength(2);
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(16));
});

test('reports API errors and allows retry', async () => {
  const fetcher = vi.fn().mockResolvedValueOnce({ok:false, status:503}).mockResolvedValue({ok:true, json: async () => []});
  vi.stubGlobal('fetch', fetcher);
  render(<Dashboard />);
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 503');
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await screen.findByText('Aucune file dans cet instantané.')).toBeInTheDocument();
});

test('keeps Redis queue data visible when other endpoints are unsupported', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => url === '/api/queues'
    ? {ok:true, json: async () => [{name:'mail', depth:4}]}
    : {ok:false, status:501}));
  render(<Dashboard />);
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 501');
  expect(screen.getByText('mail')).toBeInTheDocument();
  expect(screen.getByText('Workers indisponibles.')).toBeInTheDocument();
  expect(screen.getByText('Événements indisponibles.')).toBeInTheDocument();
  expect(within(screen.getByRole('region', {name:'Workers'})).getByText('—')).toBeInTheDocument();
});

test('rejects malformed records without hiding other valid data', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () => {
    if (url === '/api/workers') return [{name:'w1', status:'online', queues:null}];
    if (url === '/api/queues') return [{name:'mail', depth:3}];
    return [];
  }})));
  render(<Dashboard />);
  expect(await screen.findByRole('alert')).toHaveTextContent('workers : réponse invalide');
  expect(screen.getByText('Workers indisponibles.')).toBeInTheDocument();
  expect(screen.getByText('mail')).toBeInTheDocument();
  expect(screen.queryByText('Aucun worker dans cet instantané.')).not.toBeInTheDocument();
});

test('a stalled endpoint times out and other data remains available', async () => {
  vi.useFakeTimers();
  try {
    vi.stubGlobal('fetch', vi.fn((url: string, options: {signal: AbortSignal}) => {
      if (url === '/api/workers') return new Promise((_resolve, reject) => {
        options.signal.addEventListener('abort', () => reject(new Error('aborted')), {once:true});
      });
      return Promise.resolve({ok:true, json: async () => url === '/api/queues' ? [{name:'mail', depth:3}] : []});
    }));
    render(<Dashboard />);
    expect(screen.getByRole('status')).toHaveTextContent('Chargement');
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(screen.getByRole('alert')).toHaveTextContent('workers : délai dépassé');
    expect(screen.getByText('mail')).toBeInTheDocument();
    expect(screen.getByText('Workers indisponibles.')).toBeInTheDocument();
    expect(screen.getByRole('button', {name:'Actualiser'})).toBeEnabled();
  } finally {
    vi.useRealTimers();
  }
});


test('shows worker coverage states and handles an absent endpoint', async () => {
  let missing = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/queue-worker-diagnostics') {
      if (missing) return {ok:false, status:404};
      return {ok:true, json: async () => [
        {queue:'waiting', depth:3, state:'unserved'},
        {queue:'uncertain', depth:2, state:'unknown'},
        {queue:'ready', depth:1, state:'served'},
        {queue:'empty', depth:0, state:'empty'},
      ]};
    }
    return {ok:true, json: async () => url === '/api/queues' ? [{name:'other', depth:1}] : []};
  }));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Couverture des files'});
  expect(within(section).getByText(/Aucun worker déclaré en ligne/)).toHaveTextContent('waiting');
  expect(within(section).getByText(/Couverture inconnue/)).toHaveTextContent('uncertain');
  expect(within(section).getByText(/Worker déclaré en ligne/)).toHaveTextContent('ready');
  expect(within(section).getByText(/File vide/)).toHaveTextContent('empty');
  missing = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Diagnostic de couverture indisponible.')).toBeInTheDocument();
  expect(within(screen.getByRole('region', {name:'Files'})).getByText('other')).toBeInTheDocument();
});


test('compares scheduled ETA instants against the visible reference and clears it on failure', async () => {
  let unavailable = false;
  const reference = Date.parse('2026-01-01T12:00:00Z');
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/scheduled') {
      if (unavailable) return {ok:false, status:501};
      return {ok:true, json: async () => [
        {task_id:'past', name:'past', queue:'a', eta:'2026-01-01T06:59:59-05:00'},
        {task_id:'equal', name:'equal', queue:'b', eta:'2026-01-01T13:00:00+01:00'},
        {task_id:'future', name:'future', queue:'c', eta:'2026-01-01T12:00:01Z'},
      ]};
    }
    return {ok:true, json: async () => []};
  }));
  render(<Dashboard now={() => reference} />);
  const section = await screen.findByRole('region', {name:'Tâches prévues'});
  expect(within(section).getByText(/Référence de comparaison/)).toHaveTextContent('2026-01-01T12:00:00.000Z');
  expect(within(section).getByText(/Échéance passée/)).toHaveTextContent('past');
  expect(within(section).getByText(/À l’instant de référence/)).toHaveTextContent('equal');
  expect(within(section).getByText(/Échéance future/)).toHaveTextContent('future');
  unavailable = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Tâches prévues indisponibles.')).toBeInTheDocument();
  expect(within(section).queryByText(/Référence de comparaison/)).not.toBeInTheDocument();
});


test('counts repeated retry tasks per queue using only filtered events', async () => {
  const events = [
    {task_id:'same', state:'retry', occurred_at:'2026-01-01T00:00:00Z', queue:'a', worker:'w'},
    {task_id:'same', state:'retry', occurred_at:'2026-01-01T00:01:00Z', queue:'a', worker:'w'},
    {task_id:'same', state:'retry', occurred_at:'2026-01-01T00:02:00Z', queue:'b', worker:'w'},
    {task_id:'other', state:'failure', occurred_at:'2026-01-01T00:03:00Z', queue:'a', worker:'w'},
    {task_id:'failure', state:'failure', occurred_at:'2026-01-01T00:04:00Z', queue:'c', worker:'w'},
    {task_id:'failure', state:'failure', occurred_at:'2026-01-01T00:05:00Z', queue:'c', worker:'w'},
  ];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ok:true, json: async () => url === '/api/events' ? events : []})));
  render(<Dashboard />);
  const summary = await screen.findByText('Synthèse des événements filtrés');
  const stats = within(summary.parentElement!);
  expect(stats.getByText(/Tentatives : 2 — Tâches distinctes : 2 — Tâches avec plusieurs tentatives : 1/)).toHaveTextContent('a');
  expect(stats.getByText(/Tentatives : 1 — Tâches distinctes : 1 — Tâches avec plusieurs tentatives : 0/)).toHaveTextContent('b');
  expect(stats.getByText(/Échecs : 2 — Tentatives : 0 — Tâches distinctes : 1 — Tâches avec plusieurs tentatives : 0/)).toHaveTextContent('c');
  fireEvent.change(screen.getByRole('searchbox', {name:'File'}), {target:{value:'b'}});
  expect(stats.queryByText(/plusieurs tentatives : 1/)).not.toBeInTheDocument();
  expect(stats.getByText(/plusieurs tentatives : 0/)).toHaveTextContent('b');
  fireEvent.change(screen.getByRole('searchbox', {name:'File'}), {target:{value:'a'}});
  fireEvent.change(screen.getByRole('combobox', {name:'État'}), {target:{value:'failure'}});
  expect(stats.getByText(/Tentatives : 0 — Tâches distinctes : 1 — Tâches avec plusieurs tentatives : 0/)).toBeInTheDocument();
});


test('warns about uncertain heartbeat freshness without changing declared coverage', async () => {
  let heartbeatFailure = false;
  const workers = [
    {name:'stale', status:'online', queues:['old', 'mixed']},
    {name:'fresh', status:'online', queues:['good', 'mixed']},
    {name:'future', status:'online', queues:['future']},
    {name:'missing', status:'online', queues:['missing']},
    {name:'unknown', status:'online', queues:['unknown']},
    {name:'offline', status:'offline', queues:['good']},
  ];
  const heartbeats = [
    {worker:'stale', state:'stale', last_heartbeat:'2026-01-01T00:00:00Z'},
    {worker:'fresh', state:'fresh', last_heartbeat:'2026-01-01T00:00:00Z'},
    {worker:'future', state:'future', last_heartbeat:'2026-01-01T00:00:00Z'},
    {worker:'unknown', state:'unknown', last_heartbeat:null},
  ];
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/heartbeats' && heartbeatFailure) return {ok:false, status:503};
    const payload = url === '/api/workers' ? workers : url === '/api/heartbeats' ? heartbeats :
      url === '/api/queue-worker-diagnostics' ? ['old','good','mixed','future','missing','unknown'].map(queue => ({queue, depth:1, state:'served'})) : [];
    return {ok:true, json: async () => payload};
  }));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Couverture des files'});
  const row = (name: string) => within(section).getByText(name).closest('li')!;
  for (const name of ['old','mixed','future','missing','unknown']) {
    expect(row(name)).toHaveTextContent('Worker déclaré en ligne');
    expect(row(name)).toHaveTextContent('Fraîcheur des heartbeats incertaine');
  }
  expect(row('good')).not.toHaveTextContent('Fraîcheur des heartbeats incertaine');
  heartbeatFailure = true;
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await waitFor(() => expect(row('good')).toHaveTextContent('Fraîcheur des heartbeats incertaine'));
  expect(row('good')).toHaveTextContent('Worker déclaré en ligne');
});

test('distinguishes wait measurements, missing, empty and unavailable source', async () => {
  let state = 'values';
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/wait-times') {
      if (state === 'error') return {ok:false, status:501};
      const summary = state === 'values' ? [{queue:'mail', count:2, mean_wait_seconds:0, max_wait_seconds:0}, {queue:'jobs', count:1, mean_wait_seconds:2.5, max_wait_seconds:2.5}, {queue:'legacy', count:1, mean_wait_seconds:1}] : [];
      return {ok:true, json: async () => ({available:state !== 'missing', observations:[], summary})};
    }
    return {ok:true, json: async () => url === '/api/queues' ? [{name:'other', depth:1}] : []};
  }));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Temps d’attente'});
  expect(within(section).getByText(/Moyenne : 0 secondes — Observations : 2/)).toHaveTextContent('mail');
  expect(within(section).getByText(/Moyenne : 2.5 secondes — Observations : 1/)).toHaveTextContent('jobs');
  expect(within(section).getByText(/Moyenne : 0 secondes — Observations : 2/)).toHaveTextContent('Maximum : 0 secondes');
  expect(within(section).getByText('legacy').closest('li')).toHaveTextContent('Maximum : indisponible');
  state = 'missing'; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Données de temps d’attente absentes.')).toBeInTheDocument();
  state = 'empty'; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Aucune observation de temps d’attente.')).toBeInTheDocument();
  state = 'error'; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText('Temps d’attente indisponibles.')).toBeInTheDocument();
  expect(within(screen.getByRole('region', {name:'Files'})).getByText('other')).toBeInTheDocument();
});


test('compares consecutive queue readings without inventing missing or failed values', async () => {
  let queues: {name:string; depth:number}[] = [{name:'stable', depth:0}, {name:'gone', depth:4}, {name:'large', depth:Number.MAX_SAFE_INTEGER}];
  let failed = false;
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url === '/api/queues') return failed ? {ok:false, status:503} : {ok:true, json: async () => queues};
    if (url === '/api/wait-times') return {ok:true, json: async () => ({available:false, observations:[], summary:[]})};
    return {ok:true, json: async () => []};
  }));
  render(<Dashboard />);
  const section = await screen.findByRole('region', {name:'Historique de la session'});
  expect(within(section).getByText(/Variation indisponible/)).toBeInTheDocument();
  queues = [{name:'stable', depth:0}, {name:'new', depth:0}, {name:'large', depth:0}];
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  const variation = await within(section).findByRole('heading', {name:/Variation entre/});
  const list = within(variation.parentElement!);
  expect(list.getByText(/Variation : 0 message/)).toHaveTextContent('stable');
  expect(list.getByText(/Nouvelle file/)).toHaveTextContent('new');
  expect(list.getByText(/Absente du dernier relevé/)).toHaveTextContent('gone');
  expect(list.getByText(/Variation : -9007199254740991/)).toHaveTextContent('large');
  failed = true; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText(/Variation indisponible/)).toBeInTheDocument();
  failed = false; queues = []; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await screen.findByText('Aucune file dans cet instantané.');
  await waitFor(() => expect(screen.getByRole('button', {name:'Actualiser'})).toBeEnabled());
  expect(within(section).getByText(/Variation indisponible/)).toBeInTheDocument();
  queues = [{name:'new', depth:0}]; fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  expect(await within(section).findByText(/Nouvelle file/)).toHaveTextContent('new');
});
