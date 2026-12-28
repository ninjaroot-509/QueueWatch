import React from 'react';
import { afterEach, expect, test, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { Dashboard } from './main';

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

test('shows snapshot data and refreshes on demand', async () => {
  const payloads: Record<string, unknown> = {
    '/api/workers': [{name:'w1', status:'online', queues:['mail']}],
    '/api/queues': [{name:'mail', depth:3}],
    '/api/heartbeats': [{worker:'w1', state:'stale', last_heartbeat:null}],
    '/api/events': [{task_id:'task-1', state:'retry', occurred_at:'2026-01-01T00:00:00Z', queue:'mail', worker:'w1'}],
  };
  const fetcher = vi.fn(async (url: string) => ({ok:true, json: async () => payloads[url]}));
  vi.stubGlobal('fetch', fetcher);
  render(<Dashboard />);
  expect(await screen.findByText('task-1')).toBeInTheDocument();
  expect(screen.getByText('stale')).toBeInTheDocument();
  expect(screen.getAllByText('3')).toHaveLength(2);
  fireEvent.click(screen.getByRole('button', {name:'Actualiser'}));
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(8));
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
