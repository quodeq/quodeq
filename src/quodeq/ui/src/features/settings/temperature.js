// The sampling temperature a local model server's calls go out with.
// Mirrors src/quodeq/core/run/temperature.py: the default, the range the
// evaluate route accepts, and the providers that take one.
import { LOCAL_API_PROVIDERS } from '../../vocab/provider.js';

export const DEFAULT_TEMPERATURE = 0.1;
export const TEMPERATURE_MIN = 0;
export const TEMPERATURE_MAX = 2;

// Plain decimals with at most two places, as the backend: no sign, exponent
// or separators, so a saved value never turns into exponent form ("1e-7").
const DECIMAL = /^(\d+(\.\d{0,2})?|\.\d{1,2})$/;

/** Whether runs on *providerId* take a temperature: the local model servers only. */
export function takesTemperature(providerId) {
  return LOCAL_API_PROVIDERS.has(providerId);
}

/**
 * Typed text read as a temperature, never changed into another value.
 * Returns `{ value }`: '' when blank (the default), else the number as text,
 * with a decimal comma read as a point. Returns `{ error: true }` when the
 * text is not a number in range with at most two decimals, so the caller
 * keeps what was saved.
 */
export function readTemperature(raw) {
  const text = String(raw ?? '').trim().replace(',', '.');
  if (text === '') return { value: '' };
  if (!DECIMAL.test(text)) return { error: true };
  const value = Number(text);
  if (value < TEMPERATURE_MIN || value > TEMPERATURE_MAX) return { error: true };
  return { value: String(value) };
}

/** A stored temperature as a number, or null when blank or not a temperature. */
export function parseTemperature(raw) {
  const { value, error } = readTemperature(raw);
  return error || value === '' ? null : Number(value);
}

/**
 * A temperature as Settings shows it: the plain decimal `readTemperature`
 * keeps ("0.1", "0"), so a run's recorded temperature reads the same as the
 * value saved. Null for anything that is not a temperature.
 */
export function formatTemperature(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const { value: text, error } = readTemperature(String(value));
  return error || text === '' ? null : text;
}
