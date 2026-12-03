import { useCallback, useMemo, useState } from 'react';
import { readJSON, writeJSON } from '../../../adapters/storage.js';
import { historySession } from './historySession.js';
import { originLabel } from '../../../models/runOrigin.js';
import { settingsEffortText, settingsTemperatureValue } from '../../../models/runSettings.js';

export const FILTER_ALL = 'all';
const FILTERS_KEY = 'quodeq.history.filters';

/**
 * Each filter and the value a run shows for it. Effort and temperature come
 * from the run's settings record, so a run without one has no value and
 * drops out while either filter is on.
 */
export const RUN_FILTER_VALUES = Object.freeze({
  origin: (r) => originLabel(r.origin),
  model: (r) => r.model,
  effort: settingsEffortText,
  temperature: settingsTemperatureValue,
});
const FILTER_KEYS = Object.keys(RUN_FILTER_VALUES);
const NO_FILTERS = Object.freeze(Object.fromEntries(FILTER_KEYS.map((k) => [k, FILTER_ALL])));

function readAll() {
  const all = readJSON(FILTERS_KEY, {}, historySession());
  return all && typeof all === 'object' ? all : {};
}

function readFilters(project) {
  const stored = readAll()[project];
  return Object.fromEntries(FILTER_KEYS.map((k) => [k, typeof stored?.[k] === 'string' ? stored[k] : FILTER_ALL]));
}

const writeFilters = (project, filters) => writeJSON(FILTERS_KEY, { ...readAll(), [project]: filters }, historySession());

const passes = (run, filters) => FILTER_KEYS.every((k) => filters[k] === FILTER_ALL || RUN_FILTER_VALUES[k](run) === filters[k]);

/**
 * Origin, model, effort and temperature filters over the full log; `rows`
 * is what survives them. Kept per project for the session, so opening a
 * finding and coming back finds them still on. They narrow this list only:
 * which run is the latest elsewhere never changes.
 */
export function useRunFilters(runs, project) {
  const [filters, setFilters] = useState(() => readFilters(project));
  const update = useCallback((patch) => {
    const next = { ...filters, ...patch };
    setFilters(next);
    writeFilters(project, next);
  }, [filters, project]);
  const rows = useMemo(() => runs.filter((r) => passes(r, filters)), [runs, filters]);
  return {
    rows, filters,
    active: FILTER_KEYS.some((k) => filters[k] !== FILTER_ALL),
    set: (key, value) => update({ [key]: value }),
    clear: () => update(NO_FILTERS),
  };
}
