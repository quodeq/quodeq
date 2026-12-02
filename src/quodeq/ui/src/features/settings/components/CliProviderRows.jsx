import { t } from '../../../strings/index.js';
import { SettingsRowLabel } from './settingsRowParts.jsx';
import CopilotModelSelect from './CopilotModelSelect.jsx';
import CliModelPicker from './CliModelPicker.jsx';
import { CATALOG_PROVIDERS, modelEffort, useClientModels } from '../hooks/useClientModels.js';
import { PROVIDER_SETTING_KEY } from '../../../constants.js';
import { defaultEffortLabel, effortLabel } from '../effortLabels.js';

// Copilot lists account models through its own RPC (ids only).
const COPILOT_PROVIDER_ID = 'copilot';

/**
 * The model field for a CLI provider: a live dropdown where the CLI can list
 * its models (Copilot, Claude Code, Codex), a text field otherwise.
 */
export function CliModelInput({ providerId, ...props }) {
  if (providerId === COPILOT_PROVIDER_ID) return <CopilotModelSelect {...props} />;
  if (CATALOG_PROVIDERS.includes(providerId)) return <CliModelPicker providerId={providerId} {...props} />;
  return <ModelTextInput {...props} />;
}

export function ModelTextInput({ label, value, placeholder, onChange, required, ariaLabel }) {
  const inputId = `model-input-${label || 'default'}`;
  return (
    <div className="settings-model-field">
      {label && <label className="settings-model-label" htmlFor={inputId}>{label}</label>}
      <input
        type="text"
        id={inputId}
        className={`settings-model-input${required && !value ? ' settings-model-input--required' : ''}`}
        value={value || ''}
        placeholder={placeholder || t('settings.typeModelId')}
        onChange={(e) => onChange(e.target.value)}
        aria-label={ariaLabel || (label ? t('settings.modelNameAria', { label }) : t('settings.modelAria'))}
        autoCapitalize="off"
        autoCorrect="off"
        autoComplete="off"
        spellCheck={false}
      />
    </div>
  );
}

function EffortPill({ active, onClick, children }) {
  return (
    <button type="button" className={`settings-pill${active ? ' settings-pill--active' : ''}`} onClick={onClick} aria-pressed={active}>
      {children}
    </button>
  );
}

/**
 * The effort pills: Default, then *levels*. Callers other than a CLI pass
 * their own hint and description.
 */
export function EffortRow({
  levels, defaultEffort, state, update, hint = t('settings.effortHint'), description = t('settings.effortDesc'),
}) {
  const effort = levels.includes(state[PROVIDER_SETTING_KEY.EFFORT]) ? state[PROVIDER_SETTING_KEY.EFFORT] : '';
  const defaultLabel = defaultEffortLabel(defaultEffort);
  return (
    <div className="settings-row">
      <SettingsRowLabel
        label={t('settings.effort')}
        hint={hint}
        hintAria={t('settings.effortHelpAria')}
        description={description}
      />
      <div className="settings-pill-group" role="group" aria-label={t('settings.effort')}>
        <EffortPill active={!effort} onClick={() => update(PROVIDER_SETTING_KEY.EFFORT, '')}>{defaultLabel}</EffortPill>
        {levels.map((level) => (
          <EffortPill key={level} active={effort === level} onClick={() => update(PROVIDER_SETTING_KEY.EFFORT, level)}>
            {effortLabel(level)}
          </EffortPill>
        ))}
      </div>
    </div>
  );
}

export function CmdOverrideRow({ providerId, state, update, cmdPathError, validateCmdPath }) {
  return (
    <div className="settings-row">
      <SettingsRowLabel
        label={t('settings.cmdOverride')}
        hint={t('settings.cmdOverrideHint', { provider: providerId })}
        hintAria={t('settings.cmdOverrideHelpAria')}
        description={t('settings.cmdOverrideDesc', { provider: providerId })}
      />
      <div className="settings-model-field">
        <input
          type="text"
          className="settings-model-input"
          value={state[PROVIDER_SETTING_KEY.CMD_PATH] || ''}
          placeholder={providerId}
          onChange={(e) => update(PROVIDER_SETTING_KEY.CMD_PATH, e.target.value.trim())}
          onBlur={validateCmdPath}
          aria-label={t('settings.cmdOverride')}
          autoCapitalize="off"
          autoCorrect="off"
          autoComplete="off"
          spellCheck={false}
        />
        {cmdPathError && (
          <span className="settings-model-hint settings-error" role="alert">
            {cmdPathError}
          </span>
        )}
      </div>
    </div>
  );
}

/**
 * The reasoning-effort row, right under the model. It offers what the
 * selected model takes (live catalog), else the provider's `effort_levels`,
 * and renders nothing when there are none.
 */
export function CliEffortRow({ providerId, providerConfig, state, update }) {
  const { data: catalog } = useClientModels(providerId);
  const { levels, defaultEffort } = modelEffort(catalog, state[PROVIDER_SETTING_KEY.MODEL], providerConfig?.effort_levels);
  if (!levels.length) return null;
  return <EffortRow levels={levels} defaultEffort={defaultEffort} state={state} update={update} />;
}
