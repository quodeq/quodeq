/**
 * The frame the local-API provider tabs (Ollama, llama.cpp, MLX) share:
 * server-status pill, the models error, the provider's own model row, the
 * effort and temperature rows, the shared time-limit setting and the advanced panel. Only the
 * model row and the provider-specific labels differ, so those are passed in.
 */
import { useEffect, useId } from 'react';
import ServerStatusRow, { SERVER_ROW_STATUS } from '../../../components/ServerStatusRow.jsx';
import { SettingsRowLabel } from './settingsRowParts.jsx';
import { t } from '../../../strings/index.js';
import { TimeLimitSetting } from './ProviderSettings.jsx';
import { EffortRow } from './CliProviderRows.jsx';
import { LocalApiSubagentsRow } from './LocalApiSubagentsRow.jsx';
import { TemperatureRow } from './TemperatureRow.jsx';
import { useModelEffortLevels } from '../hooks/useProviderEffortLevels.js';

import { PROVIDER_CLASSIFICATION } from './providerUtils.js';
import { PROVIDER_SETTING_KEY } from '../../../constants.js';
import Select from '../../../components/select/Select.jsx';

const NO_LEVELS = Object.freeze([]);

/**
 * The effort row of a local model server, where Default starts with thinking
 * off. Its levels are the selected model's own when the server lists them
 * (Ollama), else the provider's; nothing when there are none. A stored level
 * the model does not offer goes back to Default, since the run would refuse it.
 */
function LocalEffortRow({ providerId, providerLevels, state, update }) {
  const model = state[PROVIDER_SETTING_KEY.MODEL];
  const { levels, fromModel } = useModelEffortLevels(providerId, model, providerLevels || NO_LEVELS);
  const stored = state[PROVIDER_SETTING_KEY.EFFORT];
  const unoffered = fromModel && Boolean(stored) && !levels.includes(stored);
  useEffect(() => {
    if (unoffered) update(PROVIDER_SETTING_KEY.EFFORT, '');
  }, [unoffered, update]);
  if (!levels.length) return null;
  return (
    <EffortRow
      levels={levels} state={state} update={update}
      hint={t('settings.effortHintLocal')} description={t('settings.effortDescLocal')}
    />
  );
}

/**
 * The row state for a polled server status: null until the first poll answers,
 * which reads as checking, not as a server that is down.
 * @param {{status?: string}|null|undefined} serverStatus
 * @returns {'online'|'offline'|'checking'}
 */
export function rowStatus(serverStatus) {
  return serverStatus?.status ?? SERVER_ROW_STATUS.CHECKING;
}

/**
 * @param {object} props
 * @param {{status?: string, address?: string}} props.serverStatus  what the status pill shows
 * @param {string} props.offlineMessage  the pill's copy when the server is down
 * @param {() => void} props.onToggleConsole
 * @param {boolean} props.consoleOpen
 * @param {string} props.modelsError  message shown when the model list failed to load
 * @param {React.ReactNode} props.modelRow  the provider's own model picker
 * @param {string} props.providerId  the server's provider id, to ask for the selected model's effort levels
 * @param {{effort_levels?: string[]}} [props.providerConfig]  ai_providers.json entry; its `effort_levels` stand when the server does not list the model's own
 * @param {React.ReactNode} [props.apiKeyRow]  the provider's key row, when it takes one
 * @param {object} props.state  settings state
 * @param {(patch: object) => void} props.update  settings updater
 * @param {string} props.subagentsDescription
 * @param {string} props.subagentsAriaLabel
 * @param {boolean} props.testDisabled  disables the advanced panel's test action
 * @param {number} props.concurrency
 * @returns {JSX.Element}
 */
export function LocalApiTabLayout({
  serverStatus, offlineMessage, onToggleConsole, consoleOpen, modelsError, modelRow, providerId, providerConfig, apiKeyRow,
  state, update, subagentsDescription, subagentsAriaLabel, testDisabled, concurrency,
}) {
  return (
    <>
      <ServerStatusRow
        title={t('settings.providerServerLabel')}
        status={rowStatus(serverStatus)}
        address={serverStatus?.address}
        offlineMessage={offlineMessage}
        onToggleConsole={onToggleConsole}
        consoleOpen={consoleOpen}
      />
      {modelsError && <div className="settings-row"><span className="settings-error">{modelsError}</span></div>}
      {modelRow}
      <LocalEffortRow providerId={providerId} providerLevels={providerConfig?.effort_levels} state={state} update={update} />
      <TemperatureRow state={state} update={update} />
      {apiKeyRow}
      <TimeLimitSetting state={state} update={update} providerType={PROVIDER_CLASSIFICATION.LOCAL_API} />
      <LocalApiSubagentsRow
        subagentsDescription={subagentsDescription}
        subagentsAriaLabel={subagentsAriaLabel}
        state={state}
        update={update}
        testDisabled={testDisabled}
        {...concurrency}
      />
    </>
  );
}

/**
 * The model row on a local-API tab: the model label, the provider's help hint
 * and the shared description, beside the provider's own control.
 * `renderControl(labelId)` is handed the id that names the control.
 */
export function LocalApiModelRow({ hint, renderControl }) {
  const labelId = useId();
  return (
    <div className="settings-row">
      <SettingsRowLabel
        labelId={labelId}
        label={t('settings.modelLabel')}
        hint={hint}
        hintAria={t('settings.modelHelpAria')}
        description={t('settings.thisModelEveryStep')}
      />
      {renderControl(labelId)}
    </div>
  );
}

/**
 * A model row whose control is a picker over the server's models, bound to
 * `state.model`. `Control` is the tab's own picker component; it gets
 * `{ value, models, onChange, labelId }`.
 */
export function LocalApiModelSelectRow({ hint, Control, state, update, models }) {
  return (
    <LocalApiModelRow
      hint={hint}
      renderControl={(labelId) => (
        <Control value={state.model} models={models} onChange={(v) => update(PROVIDER_SETTING_KEY.MODEL, v)} labelId={labelId} />
      )}
    />
  );
}

/**
 * The picker over the models a local-API server reports, with the empty
 * "pick a model" entry the tabs rely on to express "nothing chosen yet".
 */
export function ModelPickerSelect({ value, models, onChange, labelId, ariaLabel, className }) {
  return (
    <Select
      className={className}
      value={value}
      onChange={onChange}
      aria-labelledby={labelId}
      aria-label={ariaLabel}
      options={[
        { value: '', label: t('settings.pickAModel') },
        ...models.map((m) => ({ value: m.name, label: m.name })),
      ]}
    />
  );
}
