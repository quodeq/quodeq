import { t } from '../../strings/index.js';

// The levels that turn a model server's thinking off, and on for a model
// whose thinking is a plain switch (core/run/effort.py).
const EFFORT_OFF = 'none';
const EFFORT_ON = 'on';

// Display-name keys for effort levels (from the live model catalog or
// ai_providers.json's `effort_levels`); a level missing here shows its raw id.
const EFFORT_LABEL_KEYS = Object.freeze({
  none: 'settings.effortNone',
  on: 'settings.effortOn',
  minimal: 'settings.effortMinimal',
  low: 'settings.effortLow',
  medium: 'settings.effortMedium',
  high: 'settings.effortHigh',
  xhigh: 'settings.effortXhigh',
  max: 'settings.effortMax',
  ultra: 'settings.effortUltra',
});

/** The display name for an effort level, or the raw level when unnamed. */
export function effortLabel(level) {
  const key = EFFORT_LABEL_KEYS[level];
  return key ? t(key) : level;
}

/** The "Default" option's label, naming the model's own default when known. */
export function defaultEffortLabel(defaultEffort) {
  return defaultEffort
    ? t('settings.effortDefaultNamed', { level: effortLabel(defaultEffort) })
    : t('settings.effortDefault');
}

/**
 * A chosen level as summary words: "thinking off" / "thinking on" for a
 * model server's `none` / `on`, else *namedKey* (a "{level} effort" string)
 * with the level's name.
 */
export function effortSummary(level, namedKey) {
  if (level === EFFORT_OFF) return t('settings.effortSummaryOff');
  if (level === EFFORT_ON) return t('settings.effortSummaryOn');
  return t(namedKey, { level: effortLabel(level).toLowerCase() });
}
