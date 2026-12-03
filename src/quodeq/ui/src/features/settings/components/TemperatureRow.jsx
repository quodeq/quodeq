import { PROVIDER_SETTING_KEY } from '../../../constants.js';
import { SettingsRowLabel } from './settingsRowParts.jsx';
import { TemperatureInput } from './TemperatureInput.jsx';
import { DEFAULT_TEMPERATURE } from '../temperature.js';
import { t } from '../../../strings/index.js';

/** The temperature row of a local model server's tab: blank keeps the default. */
export function TemperatureRow({ state, update }) {
  return (
    <div className="settings-row">
      <SettingsRowLabel
        label={t('settings.temperature')}
        hint={t('settings.temperatureHint')}
        hintAria={t('settings.temperatureHelpAria')}
        description={t('settings.temperatureDesc', { value: DEFAULT_TEMPERATURE })}
      />
      <TemperatureInput
        value={state[PROVIDER_SETTING_KEY.TEMPERATURE]}
        onCommit={(next) => update(PROVIDER_SETTING_KEY.TEMPERATURE, next)}
      />
    </div>
  );
}
