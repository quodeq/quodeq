/**
 * What the UI says about the settings a run was made with: its model(s),
 * effort and temperature. A run that recorded them carries `settings`
 * (core/run/settings_summary.py): `provider`, `models` (every model it
 * called), `effort` (the level asked for, null for the default), and, for
 * a local model server, `temperature` and `temperatureDefault`. A run
 * without a record carries none, so everything here returns null for it
 * and adds nothing to the page.
 */
import { t } from '../strings/index.js';
import { effortSummary } from '../features/settings/effortLabels.js';

const ONE = 1;

/** The run's recorded settings, or null. */
export function runSettings(run) {
  const s = run?.settings;
  return s && typeof s === 'object' ? s : null;
}

/** Every model the run called; empty without a record. */
export function settingsModels(run) {
  const models = runSettings(run)?.models;
  return Array.isArray(models) ? models.filter(Boolean) : [];
}

/**
 * The run's model in full: one model's name, or every model joined
 * ("qwen3:8b + gemma4:26b") for a run made with several; null without one.
 */
export function settingsModelText(run) {
  const models = settingsModels(run);
  return models.length ? models.join(t('run.settingsModelJoin')) : null;
}

/** The run's model, short: one model's name, or "2 models" (the names go in a tooltip). */
export function settingsModelShort(run) {
  const models = settingsModels(run);
  if (models.length <= ONE) return models[0] || null;
  return t('run.settingsSeveralModels', { count: models.length });
}

/** "low effort", "thinking off", or "default effort"; null without a record. */
export function settingsEffortText(run) {
  const s = runSettings(run);
  if (!s) return null;
  return s.effort ? effortSummary(s.effort, 'evaluate.modelEffortNamed') : t('evaluate.modelDefaultEffort');
}

/** The temperature as plain text ("0.3"); null when the provider takes none. */
export function settingsTemperatureValue(run) {
  const value = runSettings(run)?.temperature;
  return Number.isFinite(value) ? String(value) : null;
}

/** "temperature 0.3", or "temperature 0.1, default"; null when the provider takes none. */
export function settingsTemperatureText(run) {
  const value = settingsTemperatureValue(run);
  if (value === null) return null;
  return runSettings(run).temperatureDefault
    ? t('run.settingsTemperatureDefault', { value })
    : t('run.settingsTemperature', { value });
}

/**
 * The run's settings as one compact line for a list row ("low effort · temp
 * 0.3 · qwen3:8b"), and the full words for its tooltip; null without a
 * record. Effort and temperature lead, as what tells two runs of one model
 * apart; a long model name is what the row cuts.
 */
export function runSettingsCompact(run) {
  if (!runSettings(run)) return null;
  const temperature = settingsTemperatureValue(run);
  const parts = [settingsEffortText(run), temperature !== null && t('history.rowTemperature', { value: temperature }), settingsModelShort(run)];
  return { text: parts.filter(Boolean).join(t('violations.wbDot')), title: runSettingsParts(run).join(t('violations.wbDot')) };
}

/** The parts a page lists, in order: model, effort, temperature, leaving out what the run did not record. */
export function runSettingsParts(run) {
  return [settingsModelText(run), settingsEffortText(run), settingsTemperatureText(run)].filter(Boolean);
}
