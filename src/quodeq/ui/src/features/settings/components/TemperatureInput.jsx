import { useEffect, useId, useState } from 'react';
import { DEFAULT_TEMPERATURE, TEMPERATURE_MAX, TEMPERATURE_MIN, readTemperature } from '../temperature.js';
import { t } from '../../../strings/index.js';

/**
 * A temperature field: blank means the default (shown as the placeholder).
 * Typing edits a draft; leaving the field commits it as a string, or '' when
 * blank. A decimal comma becomes a point in the field before it is saved.
 * Text that is not a number in range is never saved or changed into one: an
 * inline error says so and the saved value stays. While it shows, the field
 * takes the error border the model field uses when it needs a value, and is
 * marked invalid and described by the message for assistive technology.
 */
export function TemperatureInput({ value, onCommit, className = 'settings-model-input' }) {
  const [draft, setDraft] = useState(value || '');
  const [invalid, setInvalid] = useState(false);
  const errorId = useId();
  useEffect(() => { setDraft(value || ''); setInvalid(false); }, [value]);
  const commit = () => {
    const read = readTemperature(draft);
    setInvalid(Boolean(read.error));
    if (read.error) return;
    setDraft(read.value);
    if (read.value !== (value || '')) onCommit(read.value);
  };
  const saved = value || t('settings.temperatureDefaultValue', { value: DEFAULT_TEMPERATURE });
  return (
    <span className="settings-model-field">
      <input
        type="text" inputMode="decimal" className={`${className}${invalid ? ' settings-model-input--required' : ''}`}
        aria-label={t('settings.temperature')} aria-invalid={invalid || undefined} aria-describedby={invalid ? errorId : undefined} placeholder={String(DEFAULT_TEMPERATURE)} value={draft}
        onChange={(e) => setDraft(e.target.value)} onBlur={commit}
        autoComplete="off" spellCheck={false}
      />
      {invalid && (
        <span id={errorId} className="settings-model-hint settings-error" role="alert">
          {t('settings.temperatureInvalid', { min: TEMPERATURE_MIN, max: TEMPERATURE_MAX, saved })}
        </span>
      )}
    </span>
  );
}
