import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Worker = {name: string; status: string; queues: string[]};
type Queue = {name: string; depth: number};
type Heartbeat = {worker: string; state: string; last_heartbeat: string | null};
type Event = {task_id: string; state: string; occurred_at: string; queue: string; worker: string};
type Data = {workers: Worker[]; queues: Queue[]; heartbeats: Heartbeat[]; events: Event[]};
const paths = ['workers', 'queues', 'heartbeats', 'events'] as const;

export function Dashboard() {
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    setLoading(true); setError('');
    Promise.all(paths.map(async path => {
      const response = await fetch(`/api/${path}`, {signal: abort.signal});
      if (!response.ok) throw new Error(`${path} : HTTP ${response.status}`);
      const body: unknown = await response.json();
      if (!Array.isArray(body)) throw new Error(`${path} : réponse invalide`);
      return body;
    })).then(([workers, queues, heartbeats, events]) => {
      setData({workers, queues, heartbeats, events} as Data);
    }).catch((reason: unknown) => {
      if (!abort.signal.aborted) { setData(null); setError(reason instanceof Error ? reason.message : 'Erreur réseau'); }
    }).finally(() => { if (!abort.signal.aborted) setLoading(false); });
    return () => abort.abort();
  }, [revision]);
  const heartbeat = (name: string) => data?.heartbeats.find(item => item.worker === name)?.state ?? 'unknown';
  return <main className="shell">
    <header><div className="brand"><span className="mark" aria-hidden="true">Q</span><strong>QueueWatch</strong><span className="scope">Instantané local</span></div>
      <button onClick={() => setRevision(n => n + 1)} disabled={loading}>{loading ? 'Actualisation…' : 'Actualiser'}</button></header>
    <section className="intro"><div><p className="kicker">Vue de supervision</p><h1>Files et workers</h1><p>Consultez les données chargées au démarrage. Cet instantané ne reflète pas un broker en temps réel.</p></div>
      {data && <div className="total"><span>Messages en attente</span><strong>{data.queues.reduce((sum, item) => sum + item.depth, 0)}</strong><small>sur {data.queues.length} file(s)</small></div>}</section>
    {loading && !data && <p role="status">Chargement de l’instantané…</p>}
    {error && <div className="error" role="alert"><strong>Impossible de charger les données.</strong><p>{error}. Vérifiez que l’API est démarrée, puis actualisez.</p></div>}
    {data && <div className="content">
      <section aria-labelledby="queues"><div className="heading"><h2 id="queues">Files</h2><span>{data.queues.length}</span></div>
        {data.queues.length === 0 ? <p className="empty">Aucune file dans cet instantané.</p> : <ul className="queue-list">{data.queues.map(q => <li key={q.name}><span>{q.name}</span><strong>{q.depth}</strong><small>en attente</small></li>)}</ul>}</section>
      <section aria-labelledby="workers"><div className="heading"><h2 id="workers">Workers</h2><span>{data.workers.length}</span></div>
        {data.workers.length === 0 ? <p className="empty">Aucun worker dans cet instantané.</p> : <div className="table-wrap"><table><thead><tr><th>Nom</th><th>État</th><th>Heartbeat</th><th>Files</th></tr></thead><tbody>{data.workers.map(w => <tr key={w.name}><th scope="row">{w.name}</th><td>{w.status}</td><td><span className={`status ${heartbeat(w.name)}`}>{heartbeat(w.name)}</span></td><td>{w.queues.join(', ') || '—'}</td></tr>)}</tbody></table></div>}</section>
      <section className="events" aria-labelledby="events"><div className="heading"><h2 id="events">Échecs et tentatives</h2><span>{data.events.length}</span></div>
        {data.events.length === 0 ? <p className="empty">Aucun événement dans cet instantané.</p> : <div className="table-wrap"><table><thead><tr><th>Tâche</th><th>État</th><th>File</th><th>Worker</th><th>Horodatage</th></tr></thead><tbody>{data.events.map((e, i) => <tr key={`${e.task_id}-${i}`}><th scope="row">{e.task_id}</th><td>{e.state}</td><td>{e.queue}</td><td>{e.worker}</td><td><time dateTime={e.occurred_at}>{e.occurred_at}</time></td></tr>)}</tbody></table></div>}</section>
    </div>}
  </main>;
}

const root = document.getElementById('root');
if (root) createRoot(root).render(<Dashboard />);
