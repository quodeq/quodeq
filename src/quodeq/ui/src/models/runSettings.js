/**
 * What the UI says about the settings a run was made with: its model(s),
 * effort and temperature. A run that recorded them carries `settings`
 * (core/run/settings_summary.py): `provider`, `models` (every model it
 * called), `effort` (the level the calls went out with, null for the
 * default) or `efforts` when dimensions sent different levels, and, for a
 * local model server, `temperature` and `temperatureDefault`, or
 * `temperatures` when dimensions sent different ones. A run
 * without a record carries none, so everything here returns null for it
 * and adds nothing to the page.
 */
import { t } from '../strings/index.js';
import { effortSummary } from '../features/settings/effortLabels.js';
import { formatTemperature } from '../features/settings/temperature.js';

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

const listOf = (values) => (Array.isArray(values) && values.length > 1 ? values : null);

/**
 * "low effort", "thinking off", "default effort", or "effort varies: low,
 * high" when the dimensions sent different levels; null without a record.
 */
export function settingsEffortText(run) {
  const s = runSettings(run);
  if (!s) return null;
  const several = listOf(s.efforts);
  if (several) {
    return t('run.settingsEffortsSeveral', { list: several.map((l) => effortSummary(l, 'run.settingsEffortLevel')).join(t('run.settingsListJoin')) });
  }
  return s.effort ? effortSummary(s.effort, 'evaluate.modelEffortNamed') : t('evaluate.modelDefaultEffort');
}

/** The temperature as Settings writes it ("0.3"); null when the provider takes none or dimensions differ. */
export function settingsTemperatureValue(run) {
  return formatTemperature(runSettings(run)?.temperature);
}

/**
 * "temperature 0.3", "temperature 0.1, default", or "temperature varies:
 * 0.3, 0.7" when the dimensions sent different ones; null when the provider takes none.
 */
export function settingsTemperatureText(run) {
  const several = listOf(runSettings(run)?.temperatures);
  if (several) {
    return t('run.settingsTemperaturesSeveral', { list: several.map(formatTemperature).filter(Boolean).join(t('run.settingsListJoin')) });
  }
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
 * apart; a long model name is what the row cuts. *fallbackModel* (the run
 * log's model) stands in when the record names none.
 */
export function runSettingsCompact(run, fallbackModel = null) {
  if (!runSettings(run)) return null;
  const temperatures = listOf(runSettings(run).temperatures);
  const temperature = temperatures
    ? temperatures.map(formatTemperature).filter(Boolean).join(t('history.rowTemperatureJoin'))
    : settingsTemperatureValue(run);
  const parts = [settingsEffortText(run), temperature && t('history.rowTemperature', { value: temperature }), settingsModelShort(run) || fallbackModel];
  return { text: parts.filter(Boolean).join(t('violations.wbDot')), title: runSettingsParts(run, fallbackModel).join(t('violations.wbDot')) };
}

/**
 * The parts a page lists, in order: model, effort, temperature, leaving out
 * what the run did not record. *fallbackModel* (the run log's model) stands
 * in when the record names none, as for a CLI run on its provider's default model.
 */
export function runSettingsParts(run, fallbackModel = null) {
  return [settingsModelText(run) || fallbackModel, settingsEffortText(run), settingsTemperatureText(run)].filter(Boolean);
}
