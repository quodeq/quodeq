import { useMemo, useState } from 'react';
import { ACTIVE_PROVIDER_KEY } from '../../../constants.js';
import { readString } from '../../../adapters/storage.js';
import { modelEffort, useClientModels } from '../../settings/hooks/useClientModels.js';
import { useEffortLevelsFor } from '../../settings/hooks/useProviderEffortLevels.js';
import { initialModel, readReviewerChoice, writeReviewerChoice } from '../reviewerChoice.js';
import { serverProviderId } from '../providerLabels.js';

// The fixed, neutral order the reviewer list shows detected providers in
// (detection ids). Not the preselection ranking in useProviderDetection: no
// provider is put forward as the better one.
const REVIEWER_ORDER = Object.freeze(['claude-code', 'codex-cli', 'copilot', 'ollama', 'openai', 'anthropic']);

// Detection or server id: both name the same provider.
function orderIndex(id) {
  const index = REVIEWER_ORDER.findIndex((entry) => serverProviderId(entry) === serverProviderId(id));
  return index === -1 ? REVIEWER_ORDER.length : index;
}

/** Sort comparator for provider ids (detection or server) in the neutral reviewer order. */
export function compareReviewerOrder(a, b) {
  return orderIndex(a) - orderIndex(b);
}

/**
 * The detected providers' server ids, in the neutral reviewer order.
 *
 * @param {Array<{id?: string, detected: boolean}>} detected
 * @returns {string[]}
 */
export function orderReviewers(detected) {
  return (detected || [])
    .filter((r) => r && r.detected && r.id)
    .sort((a, b) => compareReviewerOrder(a.id, b.id))
    .map((r) => serverProviderId(r.id));
}

/**
 * One provider's model, effort and temperature: what the user picked here,
 * else what Settings stored, else (model only) the catalog's default entry.
 */
export function resolveChoice({ stored, picked, catalog }) {
  return {
    model: picked?.model !== undefined ? picked.model : initialModel({ stored: stored?.model, catalog }),
    effort: picked?.effort !== undefined ? picked.effort : (stored?.effort || ''),
    temperature: picked?.temperature !== undefined ? picked.temperature : (stored?.temperature || ''),
  };
}

/** An effort the model does not take would be refused at start: drop it to Default. */
function effortFor(catalog, model, effort, staticLevels) {
  return effort && !modelEffort(catalog, model, staticLevels).levels.includes(effort) ? '' : effort;
}

/**
 * A reviewer being chosen among `providers` (server ids): which one, with
 * which model, effort and temperature. Starts on `initial` when it is listed, else the
 * first. Picks survive switching provider and back; nothing is stored until
 * `save` writes the selected one under the keys Settings reads. `changed`
 * says the user made an explicit pick here (selected a provider, or changed
 * a model or effort); a preselection alone never counts, so an untouched
 * draft never replaces the active provider.
 *
 * @param {{providers: string[], initial?: string|null, storage?: Storage}} options
 */
export function useReviewerDraft({ providers, initial = null, storage }) {
  const stored = useMemo(
    () => Object.fromEntries(providers.map((id) => [id, readReviewerChoice(id, storage)])),
    [providers, storage],
  );
  const [selected, setSelected] = useState(initial);
  const [touched, setTouched] = useState(false);
  const [picks, setPicks] = useState({});
  const providerId = providers.includes(selected) ? selected : (providers[0] || null);
  const { data: catalog } = useClientModels(providerId);

  const choiceFor = (id, providerCatalog) => resolveChoice({ stored: stored[id], picked: picks[id], catalog: providerCatalog });
  const { model, effort: picked, temperature } = providerId
    ? choiceFor(providerId, catalog) : { model: null, effort: '', temperature: '' };
  const { levels, perModel, fromModel, settled } = useEffortLevelsFor(providerId, model);
  // As the Settings effort row: a model server's levels are only known once
  // it lists the model's own, so the pick stands until then and only a level
  // the model itself lacks goes back to Default.
  const effort = perModel && fromModel && picked && !levels.includes(picked) ? '' : picked;
  const pick = (patch) => {
    setTouched(true);
    setPicks((prev) => ({ ...prev, [providerId]: { model, effort, temperature, ...prev[providerId], ...patch } }));
  };

  return {
    providerId,
    model,
    effort,
    temperature,
    catalog,
    choiceFor,
    select: (id) => {
      setTouched(true);
      setSelected(id);
    },
    // The levels in hand belong to the current model; a model server's next
    // model is checked once its own levels arrive (above), and nothing is
    // checked against definitions that have not answered yet.
    setModel: (next) => pick({
      model: next, effort: perModel || !settled ? picked : effortFor(catalog, next, effort, levels),
    }),
    setEffort: (next) => pick({ effort: next }),
    setTemperature: (next) => pick({ temperature: next }),
    ready: Boolean(providerId && model),
    changed: touched,
    save: () => writeReviewerChoice({ providerId, model, effort, temperature }, storage),
  };
}

/**
 * The reviewer being chosen after an add, among the detected providers in
 * the neutral order. A returning user starts on the provider Settings
 * already has active, when it is detected; otherwise the neutral first.
 *
 * @param {{detected: object[], storage?: Storage}} options
 */
export function useReviewerChoice({ detected, storage }) {
  const providers = useMemo(() => orderReviewers(detected), [detected]);
  const [initial] = useState(() => readString(ACTIVE_PROVIDER_KEY, '', storage) || null);
  return useReviewerDraft({ providers, initial, storage });
}
