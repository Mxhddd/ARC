import { useCallback, useEffect, useMemo, useState } from 'react';
import { clsx } from 'clsx';
import { useAppStore } from './store';
import { AnchorRead, FixStepCandidate, RunLog } from './api';

const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="bg-slate-800/60 rounded-xl border border-slate-700 px-6 py-4 shadow-lg">
    <h2 className="text-lg font-semibold text-ghost-100 mb-2 tracking-wide uppercase">{title}</h2>
    {children}
  </section>
);

const FixStepDialog = ({
  open,
  candidates,
  loading,
  error,
  onClose
}: {
  open: boolean;
  candidates: FixStepCandidate[];
  loading: boolean;
  error?: string;
  onClose(): void;
}) => {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/80 backdrop-blur">
      <div className="w-full max-w-lg bg-slate-900 border border-slate-700 rounded-xl p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Fix Step Suggestions</h2>
          <button onClick={onClose} className="text-sm text-slate-400 hover:text-white">
            Close
          </button>
        </div>
        {loading ? <p className="text-sm text-slate-400">Analyzing anchors…</p> : null}
        {error ? <p className="text-sm text-rose-300">{error}</p> : null}
        <ul className="space-y-3 max-h-72 overflow-y-auto">
          {candidates.map((candidate) => (
            <li key={candidate.label} className="border border-slate-800 rounded-lg p-3 bg-slate-900/70">
              <p className="text-sm font-semibold text-white">{candidate.label}</p>
              <p className="text-xs text-slate-400">Score {(candidate.score * 100).toFixed(1)}%</p>
              <p className="text-xs text-slate-500">Sources: {candidate.sources.join(', ') || '—'}</p>
              {candidate.messages.length ? (
                <ul className="mt-2 space-y-1 text-xs text-slate-500">
                  {candidate.messages.map((message, index) => (
                    <li key={index}>• {message}</li>
                  ))}
                </ul>
              ) : null}
            </li>
          ))}
          {!candidates.length && !loading ? (
            <li className="text-sm text-slate-500">No viable anchors suggested.</li>
          ) : null}
        </ul>
      </div>
    </div>
  );
};

const StatusBadge = ({ label, tone }: { label: string; tone: 'ok' | 'warn' | 'error' }) => {
  const palette = {
    ok: 'bg-emerald-500/20 text-emerald-300 border-emerald-400/60',
    warn: 'bg-amber-500/20 text-amber-200 border-amber-400/60',
    error: 'bg-rose-500/20 text-rose-200 border-rose-400/60'
  };
  return (
    <span className={clsx('inline-flex items-center gap-2 px-3 py-1 rounded-full border text-xs font-semibold tracking-wide uppercase', palette[tone])}>
      {label}
    </span>
  );
};

export default function App() {
  const {
    client,
    refresh,
    status,
    healthMessage,
    baseUrl,
    setBaseUrl,
    recipes,
    selectRecipe,
    selectedRecipe,
    overlayActive,
    setOverlayActive,
    error,
    searchResults,
    search,
    drafts,
    settings,
    toggleAutoUpdate,
    fixStep,
    requestFixStep,
    closeFixStep
  } = useAppStore();
  const [anchors, setAnchors] = useState<AnchorRead[]>([]);
  const [runs, setRuns] = useState<RunLog[]>([]);
  const [detailError, setDetailError] = useState<string | undefined>();
  const [loadingDetails, setLoadingDetails] = useState(false);
  const [overlayBusy, setOverlayBusy] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [duplicateName, setDuplicateName] = useState('');
  const [exportBundle, setExportBundle] = useState<string>('');

  useEffect(() => {
    refresh().catch(() => undefined);
  }, [refresh]);

  useEffect(() => {
    if (!selectedRecipe) {
      setAnchors([]);
      setRuns([]);
      return;
    }
    setLoadingDetails(true);
    Promise.all([
      client.listAnchors(selectedRecipe.id),
      client.listRuns(selectedRecipe.id)
    ])
      .then(([anchorData, runData]) => {
        setAnchors(anchorData);
        setRuns(runData);
        setDetailError(undefined);
      })
      .catch((err: Error) => {
        setDetailError(err.message);
      })
      .finally(() => setLoadingDetails(false));
  }, [client, selectedRecipe]);

  useEffect(() => {
    if (searchQuery.length < 2) {
      search('').catch(() => undefined);
      return;
    }
    const handle = setTimeout(() => {
      search(searchQuery).catch(() => undefined);
    }, 200);
    return () => clearTimeout(handle);
  }, [search, searchQuery]);

  useEffect(() => {
    if (selectedRecipe) {
      setDuplicateName(`${selectedRecipe.name} Copy`);
    }
  }, [selectedRecipe]);

  const tone = useMemo(() => {
    if (status === 'error') return 'error';
    if (status === 'ready') return 'ok';
    return 'warn';
  }, [status]);

  const handleSelectRecipe = (id: number) => {
    selectRecipe(id);
  };

  const handleDuplicate = useCallback(async () => {
    if (!selectedRecipe || !duplicateName.trim()) return;
    await client.duplicateRecipe(selectedRecipe.id, duplicateName.trim());
    await refresh();
  }, [client, duplicateName, refresh, selectedRecipe]);

  const handleExport = useCallback(async () => {
    if (!selectedRecipe) return;
    const bundle = await client.exportRecipe(selectedRecipe.id);
    setExportBundle(JSON.stringify(bundle, null, 2));
  }, [client, selectedRecipe]);

  const handleImport = useCallback(async () => {
    if (!exportBundle.trim()) return;
    const data = JSON.parse(exportBundle);
    await client.importRecipe(data);
    await refresh();
  }, [client, exportBundle, refresh]);

  const autoUpdateEnabled = settings?.auto_update_enabled ?? false;

  const handleFixStep = useCallback(() => {
    if (!selectedRecipe) return;
    requestFixStep({ step_id: selectedRecipe.name, payload: { semantic_labels: ['Fix'] }, prompts: ['Fix', 'Confirm'] }).catch(
      () => undefined
    );
  }, [requestFixStep, selectedRecipe]);

  const toggleOverlay = async () => {
    setOverlayBusy(true);
    try {
      if (overlayActive) {
        await client.stopOverlay();
        setOverlayActive(false);
      } else {
        await client.startOverlay({ banner: 'Overlay ready' });
        setOverlayActive(true);
      }
    } catch (err) {
      setDetailError((err as Error).message);
    } finally {
      setOverlayBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-900 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-900/70 backdrop-blur supports-[backdrop-filter]:bg-slate-900/40 sticky top-0">
        <div className="max-w-6xl mx-auto px-8 py-5 flex items-center justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">GhostHand Control Center</h1>
            <p className="text-sm text-slate-400">Local-first automation cockpit for recording, testing, and executing recipes.</p>
          </div>
          <div className="flex items-center gap-4">
            <StatusBadge label={status.toUpperCase()} tone={tone as 'ok' | 'warn' | 'error'} />
            {healthMessage ? <p className="text-xs text-slate-400">{healthMessage}</p> : null}
          </div>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-8 py-8 space-y-6">
        <Section title="Connection">
          <div className="flex flex-wrap gap-4 items-center">
            <label className="flex flex-col text-xs uppercase tracking-wide text-slate-400">
              Backend URL
              <input
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                className="mt-1 bg-slate-900/70 border border-slate-700 rounded-md px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-ghost-500"
              />
            </label>
            <label className="flex flex-col text-xs uppercase tracking-wide text-slate-400">
              Recipe search
              <input
                value={searchQuery}
                onChange={(event) => setSearchQuery(event.target.value)}
                placeholder="Search recipes"
                className="mt-1 bg-slate-900/70 border border-slate-700 rounded-md px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-ghost-500"
              />
            </label>
            <button
              onClick={() => refresh()}
              className="px-4 py-2 bg-ghost-500 hover:bg-ghost-700 text-white rounded-md text-sm font-semibold"
            >
              Refresh
            </button>
            <button
              onClick={toggleOverlay}
              disabled={overlayBusy}
              className={clsx(
                'px-4 py-2 rounded-md text-sm font-semibold transition-all',
                overlayActive ? 'bg-rose-500 hover:bg-rose-600 text-white' : 'bg-emerald-500 hover:bg-emerald-600 text-white',
                overlayBusy && 'opacity-70 cursor-not-allowed'
              )}
            >
              {overlayActive ? 'Stop overlay' : 'Launch overlay'}
            </button>
            <label className="flex items-center gap-2 text-xs uppercase tracking-wide text-slate-400">
              <input
                type="checkbox"
                checked={autoUpdateEnabled}
                onChange={(event) => toggleAutoUpdate(event.target.checked).catch(() => undefined)}
                className="h-4 w-4 rounded border-slate-600"
              />
              Auto updates
            </label>
            {error ? <p className="text-sm text-rose-300">{error}</p> : null}
          </div>
          {searchQuery.length >= 2 ? (
            <div className="mt-4">
              <p className="text-xs text-slate-400 uppercase tracking-wide mb-2">Search results</p>
              <ul className="space-y-2 max-h-32 overflow-y-auto pr-1">
                {searchResults.map((result) => (
                  <li key={result.id} className="flex items-center justify-between bg-slate-900/60 border border-slate-800 rounded-lg px-3 py-2">
                    <div>
                      <p className="text-sm text-white">{result.name}</p>
                      <p className="text-xs text-slate-500">Score {(result.score * 100).toFixed(0)}%</p>
                    </div>
                    <button
                      onClick={() => handleSelectRecipe(result.id)}
                      className="text-xs bg-ghost-600 hover:bg-ghost-500 text-white px-3 py-1 rounded-md"
                    >
                      Inspect
                    </button>
                  </li>
                ))}
                {searchResults.length === 0 ? (
                  <li className="text-sm text-slate-500">No matches yet.</li>
                ) : null}
              </ul>
            </div>
          ) : null}
        </Section>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Section title="Recipes">
            <ul className="divide-y divide-slate-800 border border-slate-800 rounded-xl overflow-hidden">
              {recipes.map((recipe) => (
                <li
                  key={recipe.id}
                  className={clsx(
                    'px-4 py-3 cursor-pointer hover:bg-slate-800/60 transition-all',
                    selectedRecipe?.id === recipe.id && 'bg-slate-800'
                  )}
                  onClick={() => handleSelectRecipe(recipe.id)}
                >
                  <p className="text-sm font-semibold text-white">{recipe.name}</p>
                  <p className="text-xs text-slate-400">Version {recipe.version}</p>
                </li>
              ))}
              {recipes.length === 0 ? (
                <li className="px-4 py-6 text-center text-sm text-slate-500">No recipes yet. Use the recorder to capture your first flow.</li>
              ) : null}
            </ul>
            {selectedRecipe ? (
              <div className="mt-4 space-y-3">
                <div className="flex flex-wrap gap-3 items-end">
                  <label className="flex flex-col text-xs uppercase tracking-wide text-slate-400">
                    Duplicate as
                    <input
                      value={duplicateName}
                      onChange={(event) => setDuplicateName(event.target.value)}
                      className="mt-1 bg-slate-900/70 border border-slate-700 rounded-md px-3 py-2 text-sm text-slate-100 focus:outline-none focus:ring-2 focus:ring-ghost-500"
                    />
                  </label>
                  <button
                    onClick={handleDuplicate}
                    className="px-3 py-2 bg-slate-700 hover:bg-slate-600 text-white text-xs font-semibold rounded-md"
                  >
                    Duplicate
                  </button>
                  <button onClick={handleExport} className="px-3 py-2 bg-slate-700 hover:bg-slate-600 text-white text-xs font-semibold rounded-md">
                    Export JSON
                  </button>
                  <button onClick={handleImport} className="px-3 py-2 bg-slate-700 hover:bg-slate-600 text-white text-xs font-semibold rounded-md">
                    Import JSON
                  </button>
                </div>
                {exportBundle ? (
                  <textarea
                    value={exportBundle}
                    onChange={(event) => setExportBundle(event.target.value)}
                    className="w-full h-32 bg-slate-900/70 border border-slate-800 rounded-lg text-xs text-slate-300 px-3 py-2"
                  />
                ) : null}
              </div>
            ) : null}
          </Section>

          <Section title="Anchors">
            {loadingDetails ? (
              <p className="text-sm text-slate-400">Loading anchor metadata…</p>
            ) : detailError ? (
              <p className="text-sm text-rose-300">{detailError}</p>
            ) : anchors.length === 0 ? (
              <p className="text-sm text-slate-500">Select a recipe to inspect anchor evidence.</p>
            ) : (
              <div className="space-y-4">
                <button onClick={handleFixStep} className="text-xs bg-ghost-600 hover:bg-ghost-500 text-white px-3 py-2 rounded-md">
                  Request Fix Step
                </button>
                <ul className="space-y-3 max-h-96 overflow-y-auto pr-2">
                  {anchors.map((anchor) => (
                    <li key={anchor.id} className="bg-slate-900/80 border border-slate-800 rounded-lg px-4 py-3">
                      <p className="text-sm font-semibold text-white">{anchor.step_id}</p>
                      <p className="text-xs text-slate-400 uppercase tracking-wide">{anchor.kind}</p>
                      <p className="text-xs text-slate-500">Quality: {(anchor.quality_score * 100).toFixed(1)}%</p>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Section>

          <Section title="Run history">
            {loadingDetails ? (
              <p className="text-sm text-slate-400">Loading run history…</p>
            ) : runs.length === 0 ? (
              <p className="text-sm text-slate-500">No runs recorded.</p>
            ) : (
              <ul className="space-y-3 max-h-96 overflow-y-auto pr-2">
                {runs.map((run) => (
                  <li key={run.id} className="bg-slate-900/80 border border-slate-800 rounded-lg px-4 py-3">
                    <p className="text-sm font-semibold text-white">{run.status}</p>
                    <p className="text-xs text-slate-400">{new Date(run.started_at).toLocaleString()} • {run.mode}</p>
                    <p className="text-xs text-slate-500">Duration: {(run.duration_ms / 1000).toFixed(1)}s</p>
                  </li>
                ))}
              </ul>
            )}
          </Section>
        </div>

        <Section title="Drafts">
          {drafts.length === 0 ? (
            <p className="text-sm text-slate-500">No drafts captured yet. Record a flow to populate this list.</p>
          ) : (
            <ul className="grid gap-4 md:grid-cols-2">
              {drafts.map((draft) => (
                <li key={draft.path} className="border border-slate-800 rounded-lg p-4 bg-slate-900/70">
                  <p className="text-sm font-semibold text-white">{draft.name}</p>
                  <p className="text-xs text-slate-400">Version {draft.version}</p>
                  <p className="text-xs text-slate-500">Steps: {draft.steps.length}</p>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </main>
      <FixStepDialog
        open={fixStep.open}
        candidates={fixStep.candidates}
        loading={fixStep.loading}
        error={fixStep.error}
        onClose={closeFixStep}
      />
    </div>
  );
}
