import { useQuery } from '@tanstack/react-query';
import { useApi } from '../../../api/ApiContext.jsx';
import { settingsKeys } from '../../../api/queryKeys.js';
import { PROVIDER_TYPE } from '../../../vocab/providerType.js';

// The provider definitions only change with a new version of the app.
const PROVIDER_CONFIGS_STALE_MS = 300_000;
// A model's levels only change when it is pulled again.
const MODEL_LEVELS_STALE_MS = 300_000;
const NO_LEVELS = Object.freeze([]);
// The answer's `source` when the levels are the model's own (core/run/effort.py).
const LEVELS_FROM_MODEL = 'model';

/**
 * The effort levels *model* offers on *providerId*: the model's own when its
 * server lists them (Ollama), else *providerLevels*. While the answer loads,
 * or when it fails, the provider's levels stand, so nothing waits on it.
 * @returns {{levels: string[], fromModel: boolean}}
 */
export function useModelEffortLevels(providerId, model, providerLevels) {
  const api = useApi();
  const { data } = useQuery({
    queryKey: settingsKeys.effortLevels(providerId, model),
    queryFn: () => api.getEffortLevels(providerId, model),
    enabled: Boolean(providerId && model && providerLevels.length),
    staleTime: MODEL_LEVELS_STALE_MS,
    retry: false,
  });
  return data?.source === LEVELS_FROM_MODEL
    ? { levels: data.levels, fromModel: true }
    : { levels: providerLevels, fromModel: false };
}

/**
 * The effort levels for *providerId* and *model*, and how far they are the
 * model's own. `levels` is ai_providers.json's list, or, for a model server
 * (`perModel`), the selected model's own levels once the server lists them
 * (`fromModel`). Levels are empty while the definitions load, when they
 * cannot be read, or when the provider takes no effort; `settled` says the
 * definitions have answered (or failed), so the levels are not just pending.
 * @returns {{levels: string[], perModel: boolean, fromModel: boolean, settled: boolean}}
 */
export function useEffortLevelsFor(providerId, model = null) {
  const api = useApi();
  const { data, isError } = useQuery({
    queryKey: settingsKeys.providerConfigs(),
    queryFn: () => api.getProviderConfigs(),
    staleTime: PROVIDER_CONFIGS_STALE_MS,
    retry: false,
  });
  const config = data?.[providerId];
  const providerLevels = config?.effort_levels || NO_LEVELS;
  const perModel = config?.type === PROVIDER_TYPE.API;
  const { levels, fromModel } = useModelEffortLevels(providerId, perModel ? model : null, providerLevels);
  return { levels, perModel, fromModel, settled: data !== undefined || isError };
}

/** The effort levels for *providerId* and *model* (see `useEffortLevelsFor`). */
export function useProviderEffortLevels(providerId, model = null) {
  return useEffortLevelsFor(providerId, model).levels;
}
