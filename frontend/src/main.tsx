import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Worker = {name: string; status: string; queues: string[]};
type Queue = {name: string; depth: number};
type QueueReading = {time: string; queues: Queue[]};
const historyLimit = 10;
type Heartbeat = {worker: string; state: string; last_heartbeat: string | null; availability?: 'online' | 'offline' | 'unknown'};
type Event = {task_id: string; state: string; occurred_at: string; queue: string; worker: string};
type QueueAlert = {queue: string; threshold: number; depth: number | null; state: 'alert' | 'normal' | 'unknown'};
type Coverage = {queue: string; depth: number; state: 'empty' | 'served' | 'unserved' | 'unknown'};
type WaitSummary = {queue: string; count: number; mean_wait_seconds: number; max_wait_seconds?: number};
type WaitData = {available: boolean; summary: WaitSummary[]};
type Scheduled = {task_id: string; name: string; queue: string; eta: string};
type Data = {workers: Worker[]; queues: Queue[]; heartbeats: Heartbeat[]; events: Event[]; alerts: QueueAlert[]; scheduled: Scheduled[]; coverage: Coverage[]; waits: WaitData[]};
const paths = ['workers', 'queues', 'heartbeats', 'events', 'queue-alerts', 'scheduled', 'queue-worker-diagnostics', 'wait-times'] as const;
const requestTimeoutMs = 10_000;
type Path = typeof paths[number];

function validRecord(path: Path, value: unknown): boolean {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const record = value as Record<string, unknown>;
  switch (path) {
    case 'workers': return typeof record.name === 'string' && typeof record.status === 'string' && Array.isArray(record.queues) && record.queues.every(item => typeof item === 'string');
    case 'queues': return typeof record.name === 'string' && Number.isSafeInteger(record.depth) && (record.depth as number) >= 0;
    case 'heartbeats': return typeof record.worker === 'string' && typeof record.state === 'string' && (record.last_heartbeat === null || typeof record.last_heartbeat === 'string') && (record.availability === undefined || record.availability === 'online' || record.availability === 'offline' || record.availability === 'unknown');
    case 'events': return ['task_id', 'state', 'occurred_at', 'queue', 'worker'].every(key => typeof record[key] === 'string');
    case 'queue-alerts': return typeof record.queue === 'string' && Number.isSafeInteger(record.threshold) && (record.threshold as number) >= 0 && (record.state === 'unknown' ? record.depth === null : (record.state === 'normal' || record.state === 'alert') && Number.isSafeInteger(record.depth) && (record.depth as number) >= 0);
    case 'queue-worker-diagnostics': return typeof record.queue === 'string' && Number.isSafeInteger(record.depth) && (record.depth as number) >= 0 && ['empty', 'served', 'unserved', 'unknown'].includes(record.state as string);
    case 'wait-times': return typeof record.available === 'boolean' && Array.isArray(record.observations) && Array.isArray(record.summary) && record.summary.every((item: unknown) => { if (!item || typeof item !== 'object' || Array.isArray(item)) return false; const row = item as Record<string, unknown>; return typeof row.queue === 'string' && Number.isSafeInteger(row.count) && (row.count as number) > 0 && typeof row.mean_wait_seconds === 'number' && Number.isFinite(row.mean_wait_seconds) && row.mean_wait_seconds >= 0 && (row.max_wait_seconds === undefined || (typeof row.max_wait_seconds === 'number' && Number.isFinite(row.max_wait_seconds) && row.max_wait_seconds >= 0)); }) && (record.available || (record.observations.length === 0 && record.summary.length === 0));
    case 'scheduled': return ['task_id', 'name', 'queue', 'eta'].every(key => typeof record[key] === 'string' && (record[key] as string).length > 0) && /(?:Z|[+-]\d{2}:\d{2})$/.test(record.eta as string) && !Number.isNaN(Date.parse(record.eta as string));
  }
}

export function Dashboard({now = Date.now}: {now?: () => number}) {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState('');
  const [failures, setFailures] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  const [history, setHistory] = useState<QueueReading[]>([]);
  const previousQueues = useRef<Queue[] | null>(null);
  const [comparison, setComparison] = useState<{before: Queue[]; after: Queue[]} | null>(null);
  const [scheduledReference, setScheduledReference] = useState<number | null>(null);
  const [eventQueue, setEventQueue] = useState('');
  const [eventState, setEventState] = useState('');
  useEffect(() => {
    const abort = new AbortController();
    setLoading(true); setError('');
    Promise.all(paths.map(async path => {
      const request = new AbortController();
      const cancelRequest = () => request.abort();
      abort.signal.addEventListener('abort', cancelRequest, {once: true});
      let timedOut = false;
      const timer = setTimeout(() => { timedOut = true; request.abort(); }, requestTimeoutMs);
      try {
        const response = await fetch(`/api/${path}`, {signal: request.signal});
        if (!response.ok) throw new Error(`${path} : HTTP ${response.status}`);
        const body: unknown = await response.json();
        const items = path === 'wait-times' ? [body] : body;
        if (!Array.isArray(items) || !items.every(item => validRecord(path, item))) throw new Error(`${path} : réponse invalide`);
        return {path, body: items, error: ''};
      } catch (reason: unknown) {
        return {path, body: [], error: timedOut ? `${path} : délai dépassé` : reason instanceof Error ? reason.message : `${path} : erreur réseau`};
      } finally {
        clearTimeout(timer);
        abort.signal.removeEventListener('abort', cancelRequest);
      }
    })).then(results => {
      if (abort.signal.aborted) return;
      const [workers, queues, heartbeats, events, alerts, scheduled, coverage, waits] = results.map(result => result.body);
      setData({workers, queues, heartbeats, events, alerts, scheduled, coverage, waits} as Data);
      setScheduledReference(results[5].error ? null : now());
      if (results[1].error) {
        previousQueues.current = null;
        setComparison(null);
      } else {
        const current = queues as Queue[];
        setComparison(previousQueues.current === null ? null : {before: previousQueues.current, after: current});
        previousQueues.current = current;
      }
      if (!results[1].error && queues.length > 0) {
        const reading: QueueReading = {time: new Date().toISOString(), queues: queues as Queue[]};
        setHistory(previous => [reading, ...previous].slice(0, historyLimit));
      }
      setFailures(results.filter(result => result.error).map(result => result.path));
      setError(results.filter(result => result.error).map(result => result.error).join('; '));
    }).finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [revision, now]);
  const heartbeat = (name: string) => data?.heartbeats.find(item => item.worker === name)?.state ?? (failures.includes('heartbeats') ? 'indisponible' : 'unknown');
  const availability = (name: string) => {
    if (failures.includes('heartbeats')) return 'Indisponible';
    const value = data?.heartbeats.find(item => item.worker === name)?.availability;
    return value === 'online' ? 'En ligne' : value === 'offline' ? 'Hors ligne' : 'Inconnu';
  };
  const uncertainCoverage = (queue: string) => {
    if (!data || failures.includes('workers') || failures.includes('heartbeats')) return true;
    const workers = data.workers.filter(worker => worker.status.toLowerCase() === 'online' && worker.queues.includes(queue));
    return workers.length === 0 || workers.some(worker => data.heartbeats.find(item => item.worker === worker.name)?.state !== 'fresh');
  };
  const filteredEvents = data?.events.filter(event => event.queue.toLocaleLowerCase().includes(eventQueue.trim().toLocaleLowerCase()) && (!eventState || event.state === eventState)) ?? [];
  const eventStats = new Map<string, {failures: number; retries: number; tasks: Set<string>; retriesByTask: Map<string, number>}>();
  for (const event of filteredEvents) {
    if (event.state !== 'failure' && event.state !== 'retry') continue;
    const stats = eventStats.get(event.queue) ?? {failures: 0, retries: 0, tasks: new Set<string>(), retriesByTask: new Map<string, number>()};
    if (event.state === 'failure') stats.failures++;
    else { stats.retries++; stats.retriesByTask.set(event.task_id, (stats.retriesByTask.get(event.task_id) ?? 0) + 1); }
    stats.tasks.add(event.task_id);
    eventStats.set(event.queue, stats);
  }
  return <main className="shell">
    <header><div className="brand"><span className="mark" aria-hidden="true">Q</span><strong>QueueWatch</strong><span className="scope">Source locale</span></div>
      <button onClick={() => setRevision(n => n + 1)} disabled={loading}>{loading ? 'Actualisation…' : 'Actualiser'}</button></header>
    <section className="intro"><div><p className="kicker">Vue de supervision</p><h1>Files et workers</h1><p>Actualisez pour relire la source. Les instantanés JSON sont chargés uniquement au démarrage.</p></div>
      {data && !failures.includes('queues') && <div className="total"><span>Messages en attente</span><strong>{data.queues.reduce((sum, item) => sum + BigInt(item.depth), 0n).toString()}</strong><small>sur {data.queues.length} file(s)</small></div>}</section>
    {loading && !data && <p role="status">Chargement de l’instantané…</p>}
    {error && <div className="error" role="alert"><strong>Certaines données sont indisponibles.</strong><p>{error}. Vérifiez que l’API est démarrée, puis actualisez.</p></div>}
    {data && <div className="content">
      <section aria-labelledby="queues"><div className="heading"><h2 id="queues">Files</h2><span>{failures.includes('queues') ? '—' : data.queues.length}</span></div>
        {failures.includes('queues') ? <p className="empty">Files indisponibles.</p> : data.queues.length === 0 ? <p className="empty">Aucune file dans cet instantané.</p> : <ul className="queue-list">{data.queues.map(q => <li key={q.name}><span>{q.name}</span><strong>{q.depth}</strong><small>en attente</small></li>)}</ul>}</section>
      <section aria-labelledby="wait-times"><div className="heading"><h2 id="wait-times">Temps d’attente</h2></div><p>Observations fournies, en secondes ; aucune estimation à partir des tentatives.</p>{failures.includes('wait-times') ? <p className="empty">Temps d’attente indisponibles.</p> : !data.waits[0]?.available ? <p className="empty">Données de temps d’attente absentes.</p> : data.waits[0].summary.length === 0 ? <p className="empty">Aucune observation de temps d’attente.</p> : <ul>{data.waits[0].summary.map(item => <li key={item.queue}><strong>{item.queue}</strong> — Moyenne : {item.mean_wait_seconds} secondes — Observations : {item.count} — Maximum : {item.max_wait_seconds === undefined ? 'indisponible' : `${item.max_wait_seconds} secondes`}</li>)}</ul>}</section>
      <section aria-labelledby="queue-history"><div className="heading"><h2 id="queue-history">Historique de la session</h2><span>{history.length}</span></div>
        <p>Derniers relevés dans cet onglet (10 maximum), effacés au rechargement ou à sa fermeture.</p>
        {comparison === null ? <p>Variation indisponible : deux relevés consécutifs réussis sont nécessaires.</p> : <div aria-labelledby="queue-variation"><h3 id="queue-variation">Variation entre les deux derniers relevés réussis consécutifs</h3>{comparison.before.length === 0 && comparison.after.length === 0 ? <p>Aucune file dans les deux relevés.</p> : <ul>{Array.from(new Set([...comparison.before.map(q => q.name), ...comparison.after.map(q => q.name)])).map(name => { const before = comparison.before.find(q => q.name === name); const after = comparison.after.find(q => q.name === name); const delta = before && after ? BigInt(after.depth) - BigInt(before.depth) : null; return <li key={name}><strong>{name}</strong> — {before === undefined ? 'Nouvelle file' : after === undefined ? 'Absente du dernier relevé' : `Variation : ${delta! > 0n ? '+' : ''}${delta} message(s)`}</li>; })}</ul>}</div>}
        {history.length === 0 ? <p className="empty">Aucun relevé disponible.</p> : <ol>{history.map((reading, i) => <li key={i}><time dateTime={reading.time}>{reading.time}</time><ul>{reading.queues.map(queue => <li key={queue.name}>{queue.name} : {queue.depth}</li>)}</ul></li>)}</ol>}</section>
      <section aria-labelledby="queue-alerts"><div className="heading"><h2 id="queue-alerts">Alertes de profondeur</h2><span>{failures.includes('queue-alerts') ? '—' : data.alerts.length}</span></div>
        {failures.includes('queue-alerts') ? <p className="empty">Alertes indisponibles.</p> : data.alerts.length === 0 ? <p className="empty">Aucun seuil configuré.</p> : <ul>{data.alerts.map(a => <li key={a.queue}><strong>{a.queue}</strong> — Seuil : {a.threshold} — Profondeur : {a.depth === null ? 'inconnue' : a.depth} — {a.state === 'alert' ? 'Seuil atteint' : a.state === 'normal' ? 'Normal' : 'État inconnu'}</li>)}</ul>}</section>
      <section aria-labelledby="coverage"><div className="heading"><h2 id="coverage">Couverture des files</h2><span>{failures.includes('queue-worker-diagnostics') ? '—' : data.coverage.length}</span></div>
        <p>Selon les statuts déclarés par la source, sans vérification de connexion.</p>
        {failures.includes('queue-worker-diagnostics') ? <p className="empty">Diagnostic de couverture indisponible.</p> : data.coverage.length === 0 ? <p className="empty">Aucune file à examiner.</p> : <ul>{data.coverage.map(item => <li key={item.queue}><strong>{item.queue}</strong> — Profondeur : {item.depth} — {item.state === 'empty' ? 'File vide' : item.state === 'served' ? <>Worker déclaré en ligne{uncertainCoverage(item.queue) && ' — Fraîcheur des heartbeats incertaine'}</> : item.state === 'unserved' ? 'Aucun worker déclaré en ligne' : 'Couverture inconnue'}</li>)}</ul>}</section>
      <section aria-labelledby="scheduled"><div className="heading"><h2 id="scheduled">Tâches prévues</h2><span>{failures.includes('scheduled') ? '—' : data.scheduled.length}</span></div><p>Observations fournies par la source ; aucune tâche n'est programmée ici. Une échéance passée ne signifie pas un échec.</p>{scheduledReference !== null && <p>Référence de comparaison : <time dateTime={new Date(scheduledReference).toISOString()}>{new Date(scheduledReference).toISOString()}</time> (UTC), au chargement.</p>}{failures.includes('scheduled') ? <p className="empty">Tâches prévues indisponibles.</p> : data.scheduled.length === 0 ? <p className="empty">Aucune tâche prévue dans cet instantané.</p> : <ul>{data.scheduled.map((s, i) => <li key={`${s.task_id}-${i}`}><strong>{s.queue}</strong> — {s.name} ({s.task_id}) — <time dateTime={s.eta}>{s.eta}</time> — {Date.parse(s.eta) < scheduledReference! ? "Échéance passée" : Date.parse(s.eta) > scheduledReference! ? "Échéance future" : "À l’instant de référence"}</li>)}</ul>}</section>
      <section aria-labelledby="workers"><div className="heading"><h2 id="workers">Workers</h2><span>{failures.includes('workers') ? '—' : data.workers.length}</span></div>
        {failures.includes('workers') ? <p className="empty">Workers indisponibles.</p> : data.workers.length === 0 ? <p className="empty">Aucun worker dans cet instantané.</p> : <><p className="scroll-hint" id="workers-scroll-hint">Faites défiler horizontalement si nécessaire.</p><p>Disponibilité déduite des données fournies, sans vérification de connexion.</p><div className="table-wrap" role="region" aria-label="Tableau des workers" aria-describedby="workers-scroll-hint" tabIndex={0}><table><thead><tr><th>Nom</th><th>État</th><th>Heartbeat</th><th>Disponibilité déduite</th><th>Files</th></tr></thead><tbody>{data.workers.map(w => <tr key={w.name}><th scope="row">{w.name}</th><td>{w.status}</td><td><span className={`status ${heartbeat(w.name)}`}>{heartbeat(w.name)}</span></td><td>{availability(w.name)}</td><td>{w.queues.join(', ') || '—'}</td></tr>)}</tbody></table></div></>}</section>
      <section className="events" aria-labelledby="events"><div className="heading"><h2 id="events">Échecs et tentatives</h2><span>{failures.includes('events') ? '—' : data.events.length}</span></div>
        {failures.includes('events') ? <p className="empty">Événements indisponibles.</p> : data.events.length === 0 ? <p className="empty">Aucun événement dans cet instantané.</p> : <><div className="event-filters"><label>File <input type="search" value={eventQueue} onChange={e => setEventQueue(e.target.value)} /></label><label>État <select value={eventState} onChange={e => setEventState(e.target.value)}><option value="">Tous les états</option><option value="failure">Échec</option><option value="retry">Nouvelle tentative</option></select></label><button onClick={() => { setEventQueue(''); setEventState(''); }}>Réinitialiser les filtres</button></div>{!failures.includes('events') && eventStats.size > 0 && <div aria-labelledby="event-stats"><h3 id="event-stats">Synthèse des événements filtrés</h3><p>Les tâches distinctes et celles avec plusieurs événements de tentative sont comptées par file sur les événements affichés.</p><ul className="event-stats">{Array.from(eventStats, ([queue, stats]) => <li key={queue}><strong>{queue}</strong> — Échecs : {stats.failures} — Tentatives : {stats.retries} — Tâches distinctes : {stats.tasks.size} — Tâches avec plusieurs tentatives : {Array.from(stats.retriesByTask.values()).filter(count => count > 1).length}</li>)}</ul></div>}{filteredEvents.length === 0 ? <p className="empty">Aucun événement ne correspond aux filtres.</p> : <><p className="scroll-hint" id="events-scroll-hint">Faites défiler horizontalement si nécessaire.</p><div className="table-wrap" role="region" aria-label="Tableau des événements" aria-describedby="events-scroll-hint" tabIndex={0}><table><thead><tr><th>Tâche</th><th>État</th><th>File</th><th>Worker</th><th>Horodatage</th></tr></thead><tbody>{filteredEvents.map((e, i) => <tr key={`${e.task_id}-${i}`}><th scope="row">{e.task_id}</th><td>{e.state}</td><td>{e.queue}</td><td>{e.worker}</td><td><time dateTime={e.occurred_at}>{e.occurred_at}</time></td></tr>)}</tbody></table></div></>}</>}</section>
    </div>}
  </main>;
}

const root = document.getElementById('root');
if (root) createRoot(root).render(<Dashboard />);
