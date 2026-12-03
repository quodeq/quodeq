import { t } from '../../../strings/index.js';
import { LauncherButton, LauncherMenu, LauncherRoot, useLauncherPopover } from '../../../components/launcher/launcherParts.jsx';
import { countBy } from './runLogModel.js';
import { FILTER_ALL, RUN_FILTER_VALUES } from './useRunFilters.js';

const MIN_OPTIONS = 2;

function FilterSelect({ label, options, value, onChange }) {
  const { open, pos, btnRef, menuRef, close, toggle } = useLauncherPopover();
  // A filter that is on stays reachable, even when the runs left give it
  // fewer than two options: otherwise it could never be turned off.
  if (options.length < MIN_OPTIONS && value === FILTER_ALL) return null;
  const total = options.reduce((n, [, c]) => n + c, 0);
  const pick = (v) => { close(); onChange(v); };
  const item = (v, text, n) => (
    <button key={v} type="button" role="menuitemradio" aria-checked={value === v}
      className={`compare-dueltrigger__item${value === v ? ' rl-menu__current' : ''}`} onClick={() => pick(v)}>
      <span>{value === v ? '✓ ' : ''}{text}</span>
      <span className="rl-menu__count">{n}</span>
    </button>
  );
  return (
    <LauncherRoot>
      <LauncherButton btnRef={btnRef} open={open} ariaLabel={t('history.filterHint', { label })}
        label={t('history.filterButton', { label, value })} onToggle={toggle} />
      {open && pos && (
        <LauncherMenu menuRef={menuRef} pos={pos}>
          <span className="compare-dueltrigger__hint">{t('history.filterHint', { label })}</span>
          {item(FILTER_ALL, t('history.filterAll'), total)}
          {options.map(([v, n]) => item(v, v, n))}
        </LauncherMenu>
      )}
    </LauncherRoot>
  );
}

// The filters in the bar, in order, with their labels. Each offers only the
// values the runs show, and hides itself with fewer than two (so the
// temperature filter appears only when the runs' temperatures differ).
const FILTERS = [
  ['origin', 'history.filterOrigin'],
  ['model', 'history.filterModel'],
  ['effort', 'history.filterEffort'],
  ['temperature', 'history.filterTemperature'],
];

/** Origin, model, effort and temperature filters over the full run list; `shown` is how many survive. */
export default function RunFilters({ rows, filters, onChange, shown }) {
  const labelled = rows.map((r) => Object.fromEntries(FILTERS.map(([key]) => [key, RUN_FILTER_VALUES[key](r)])));
  const anyOn = FILTERS.some(([key]) => filters[key] !== FILTER_ALL);
  return (
    <div className="rl-filters">
      {FILTERS.map(([key, label]) => (
        <FilterSelect key={key} label={t(label)} options={countBy(labelled, key)} value={filters[key]} onChange={(v) => onChange(key, v)} />
      ))}
      {anyOn && (
        <span className="rl-filter__count">{t('history.filterCount', { shown, total: rows.length })}</span>
      )}
    </div>
  );
}
