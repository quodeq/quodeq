import { ACTIVE_PROVIDER_KEY, providerKey, PROVIDER_SETTING_KEY } from '../../constants.js';
import { readString, removeKey, writeString } from '../../adapters/storage.js';

/**
 * Read the model, effort and temperature saved for a provider. Settings
 * writes the same keys; an empty effort or temperature means the default.
 *
 * @returns {{providerId: string, model: string|null, effort: string, temperature: string}}
 */
export function readReviewerChoice(providerId, storage) {
  return {
    providerId,
    model: readString(providerKey(providerId, PROVIDER_SETTING_KEY.MODEL), null, storage),
    effort: readString(providerKey(providerId, PROVIDER_SETTING_KEY.EFFORT), '', storage),
    temperature: readString(providerKey(providerId, PROVIDER_SETTING_KEY.TEMPERATURE), '', storage),
  };
}

/** Write one setting, removing the key when the value is empty. */
function writeOrClear(key, value, storage) {
  if (value) writeString(key, value, storage);
  else removeKey(key, storage);
}

/** Persist the chosen reviewer under the keys Settings reads. */
export function writeReviewerChoice({ providerId, model, effort, temperature }, storage) {
  writeString(ACTIVE_PROVIDER_KEY, providerId, storage);
  writeOrClear(providerKey(providerId, PROVIDER_SETTING_KEY.MODEL), model, storage);
  writeOrClear(providerKey(providerId, PROVIDER_SETTING_KEY.EFFORT), effort, storage);
  writeOrClear(providerKey(providerId, PROVIDER_SETTING_KEY.TEMPERATURE), temperature, storage);
}

/** The id of the catalog entry flagged `isDefault`, or null. */
export function catalogDefaultModel(catalog) {
  const entry = (catalog || []).find((m) => m.isDefault);
  return entry ? entry.id : null;
}

/** A stored model wins; otherwise the catalog default (null when none). */
export function initialModel({ stored, catalog }) {
  return stored || catalogDefaultModel(catalog);
}
