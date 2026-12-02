import { useApi } from '../../../api/ApiContext.jsx';
import { LocalApiTabLayout, LocalApiModelSelectRow, ModelPickerSelect } from './LocalApiTabLayout.jsx';
import { useOmlxModels } from '../hooks/useOmlxModels.js';
import { useLocalApiTabTest } from '../hooks/useLocalApiTabTest.js';
import { warnAndRethrow } from '../settingsHelpers.js';
import { t } from '../../../strings/index.js';
import { tRich } from '../../../strings/rich.jsx';
import { PROVIDER_SETTING_KEY } from '../../../constants.js';
import ApiKeyRow from './ApiKeyRow.jsx';
import { PROVIDER } from '../../../vocab/provider.js';

function ModelSelector({ value, models, onChange, labelId }) {
  const needsModel = !value;
  const hasModels = models.length > 0;
  const inputClass = `settings-model-input${needsModel ? ' settings-model-input--required' : ''}`;
  return (
    <div className="settings-model-field">
      {hasModels ? (
        <ModelPickerSelect
          className={inputClass}
          value={value}
          models={models}
          onChange={onChange}
          labelId={labelId}
        />
      ) : (
        <input
          type="text"
          className={inputClass}
          placeholder="mlx-community/gemma-3-4b-it-4bit"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-labelledby={labelId}
        />
      )}
      {needsModel && (
        <span className="settings-model-hint">
          {hasModels
            ? t('settings.needModelBeforeEval')
            : t('settings.omlxNoModels')}
        </span>
      )}
    </div>
  );
}

export default function OmlxTab({ state, update, providerConfig }) {
  const { testOmlxConcurrency } = useApi();
  const apiKey = state[PROVIDER_SETTING_KEY.API_KEY] || '';
  const { omlxStatus, models, modelsError, reloadModels } = useOmlxModels({ apiKey });

  const concurrency = useLocalApiTabTest({
    probe: warnAndRethrow(() => testOmlxConcurrency(state.model, undefined, apiKey || undefined), 'omlx'),
    errorKey: 'settings.concurrencyTestFailedOmlx',
    update,
    enabled: !!state.model,
  });

  return (
    <LocalApiTabLayout
      serverStatus={omlxStatus}
      offlineMessage={<span>{tRich('settings.omlxOffline')}</span>}
      modelsError={modelsError}
      apiKeyRow={<ApiKeyRow providerId={PROVIDER.OMLX} update={update} description={t('settings.apiKeyDesc')} onSaved={reloadModels} />}
      modelRow={<LocalApiModelSelectRow hint={tRich('settings.omlxModelHint')} Control={ModelSelector} state={state} update={update} models={models} />}
      providerId={PROVIDER.OMLX}
      providerConfig={providerConfig}
      state={state}
      update={update}
      subagentsDescription={t('settings.omlxSubagentsDesc')}
      testDisabled={concurrency.testing || !state.model}
      concurrency={concurrency}
    />
  );
}
