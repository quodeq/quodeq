import { memo, useState, useMemo, useCallback, useRef } from 'react';
import { FindingDetailBody } from '../../../components/findingDetail.jsx';
import { SectionLabel, SevBadge } from '../../../components/terminal/index.js';
import { useEvaluationProgress } from '../hooks/useEvaluationProgress.js';
import { useDimensionActivity } from '../hooks/useDimensionActivity.js';
import { orderDimensions, sortBySeverity, sameDim } from './liveViolationsOrdering.js';
import LatestGroup, { FindingCells } from './LatestGroup.jsx';
import VirtualList, { useDashboardScrollElement, useScrollMargin } from '../../explorer/components/VirtualList.jsx';
import { t } from '../../../strings/index.js';
import { severityLabel } from '../../../strings/labels.js';
import { JOB_STATUS } from '../../../vocab/jobStatus.js';
import { DIM_STATE } from '../../../vocab/dimState.js';
import { SEVERITY_ORDER } from '../../../vocab/severity.js';
import { KEY } from '../../../vocab/keyboard.js';
import { isDiffReview, checksPassed } from '../externalRun.js';
import { queueShortName, queueTickerName } from '../../../models/queueWait.js';
import { DimensionResult, ResultsLink, DoneDimensionRow, useFinishedDimensions } from './liveDimensionRows.jsx';

// A collapsed row: 38px min-height plus its 1px border. The virtualizer
// measures the real height, this only sizes rows it has not mounted yet.
const ROW_HEIGHT_ESTIMATE = 39;

// Open state lives in the group, not here: the virtual list unmounts rows
// scrolled out of view, and a row would come back closed.
const ViolationLiveRow = memo(function ViolationLiveRow({ dim, violation, rowKey, open, onToggle }) {
  const v = violation;
  return (
    <div className={`vdetail-row vdetail-row--${v.severity}`}>
      <div
        className="vdetail-row-main vlive-collapsible vticker-row-main vlive-row--expandable"
        role="button"
        tabIndex={0}
        aria-expanded={open}
        aria-label={t('evaluate.findingAria', { severity: severityLabel(v.severity), title: v.title || v.file || t('evaluate.detailsFallback') })}
        onClick={() => onToggle(rowKey)}
        onKeyDown={(e) => { if (e.key === KEY.ENTER || e.key === ' ') { e.preventDefault(); onToggle(rowKey); } }}
      >
        {/* Same shape as the latest rows: principle, then the title. */}
        <FindingCells dim={dim} v={v} />
        <svg
          className={`vlive-chevron${open ? ' open' : ''}`}
          width="14" height="14" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" strokeWidth="2.5"
          strokeLinecap="round" strokeLinejoin="round"
          aria-hidden="true" focusable="false"
        >
          <polyline points="9 18 15 12 9 6" />
        </svg>
      </div>
      {open && <FindingDetailBody v={v} />}
    </div>
  );
});

function rowKeyOf(dim, v) {
  return `${dim}-${v.arrivalSeq ?? ''}-${v.file}-${v.principle}-${String(v.line ?? '')}`;
}

function severityMix(violations) {
  const mix = { critical: 0, major: 0, minor: 0 };
  for (const v of violations) if (v.severity in mix) mix[v.severity] += 1;
  return mix;
}

// The current dimension of a run waiting for the model server is not being
// scanned: it says "waiting" or "paused", muted and still.
function ScanningMark({ waitName }) {
  if (waitName) return <span className="vlive-dimension-status">{waitName}</span>;
  return <span className="vlive-dimension-scanning">{t('evaluate.dimScanning')}</span>;
}

function DimensionHeader({ dim, violations, open, scanning, waitName, result, onToggle }) {
  const count = violations.length;
  const mix = severityMix(violations);
  return (
    <button type="button" className="vlive-dimension-label" onClick={onToggle} aria-expanded={open}>
      <span className={`vlive-dimension-caret${open ? ' vlive-dimension-caret--open' : ''}`} aria-hidden="true">▸</span>
      <span className="vlive-dimension-name">{dim}</span>
      {scanning && <ScanningMark waitName={waitName} />}
      <DimensionResult result={scanning ? null : result} />
      <span className="vlive-dimension-mix">
        {SEVERITY_ORDER.map((level) => (mix[level] > 0
          ? <SevBadge key={level} level={level} format="count-abbr" count={mix[level]} />
          : null))}
      </span>
      {/* Keyed on the count so the bump animation replays on every arrival. */}
      <span key={count} className="vlive-dimension-count">{count}</span>
    </button>
  );
}

// Only the rows near the viewport are mounted, however many the dimension
// holds, the same virtual list the Explorer's detail pages use.
function DimensionRows({ dim, violations }) {
  // Sorted only while open: a closed group costs one header however big it is.
  const rows = useMemo(() => sortBySeverity(violations), [violations]);
  const scrollElement = useDashboardScrollElement();
  const listRef = useRef(null);
  const scrollMargin = useScrollMargin(listRef, scrollElement);
  // One finding open at a time; closing the group drops it with the rows.
  const [expanded, setExpanded] = useState(null);
  const toggleRow = useCallback((key) => setExpanded((cur) => (cur === key ? null : key)), []);
  const getItemKey = useCallback((i) => (rows[i] ? rowKeyOf(dim, rows[i]) : i), [dim, rows]);
  const estimateSize = useCallback(() => ROW_HEIGHT_ESTIMATE, []);
  const renderRow = (v) => {
    const key = rowKeyOf(dim, v);
    return <ViolationLiveRow dim={dim} violation={v} rowKey={key} open={expanded === key} onToggle={toggleRow} />;
  };
  return (
    <div ref={listRef}>
      <VirtualList
        items={rows}
        scrollElement={scrollElement}
        scrollMargin={scrollMargin}
        estimateSize={estimateSize}
        getItemKey={getItemKey}
        renderItem={renderRow}
        label={t('evaluate.dimFindingsList', { dim })}
      />
    </div>
  );
}

// Memoised so a finding landing in one dimension does not re-render the others.
const DimensionGroup = memo(function DimensionGroup({ dim, violations, open, scanning, waitName, result, onOpenResults, onToggle }) {
  return (
    <div className={`vlive-dimension-group${open ? '' : ' vlive-dimension-group--collapsed'}`}>
      <div className="vlive-dimension-row">
        <DimensionHeader dim={dim} violations={violations} open={open} scanning={scanning} waitName={waitName} result={result} onToggle={() => onToggle(dim)} />
        {!scanning && result && <ResultsLink dim={dim} onOpen={onOpenResults} />}
      </div>
      {open && <DimensionRows dim={dim} violations={violations} />}
    </div>
  );
});

const LATEST = Symbol('latest');

// An accordion: one group open at a time, "latest" first. Opening a group
// closes the one that was open.
function useOpenDims() {
  const [openGroup, setOpenGroup] = useState(LATEST);
  const toggle = useCallback((id) => setOpenGroup((cur) => (cur === id ? null : id)), []);
  const toggleLatest = useCallback(() => toggle(LATEST), [toggle]);
  return { openGroup, toggleDim: toggle, latestOpen: openGroup === LATEST, toggleLatest };
}

function computeQueuedFiles(runningDim) {
  return runningDim?.files
    ? Math.max(0, (runningDim.files.total ?? 0) - (runningDim.files.taken ?? 0))
    : null;
}

// The head says how many new findings this run has, and that it is still
// streaming. Passed checks are in the progress details; carried-forward
// findings follow the "new findings only" setting.
// `passed` is the checks-passed total of a diff review, null otherwise.
function LiveViolationsHead({ totalCount, isRunning, waitName, passed }) {
  const parts = [totalCount > 0 ? t('evaluate.newCount', { count: totalCount }) : t('evaluate.noNewFindings')];
  if (passed != null) parts.push(t('evaluate.checksPassed', { count: passed }));
  if (isRunning) parts.push(waitName ?? t('evaluate.streaming'));
  return (
    <div className="vlive-head">
      <span className="vlive-head-left">
        <SectionLabel>{t('evaluate.liveViolationsLabel')}</SectionLabel>
        <span className="vlive-counter">{parts.join(' · ')}</span>
      </span>
    </div>
  );
}

function cleanDimStatus(d) {
  if (d.state === DIM_STATE.DONE) return t('evaluate.dimPassed', { count: d.compliance ?? 0 });
  if (d.state === DIM_STATE.RUNNING) return t('evaluate.dimScanning');
  return t('evaluate.dimQueued');
}

// A diff-review dimension with no findings: nothing to open, so a plain
// header row saying how it went.
function CleanDimensionRow({ dim, waitName }) {
  return (
    <div className="vlive-dimension-group vlive-dimension-group--collapsed">
      <div className="vlive-dimension-label vlive-dimension-label--static">
        <span className="vlive-dimension-name">{dim.id}</span>
        {dim.state === DIM_STATE.RUNNING
          ? <ScanningMark waitName={waitName} />
          : <span className="vlive-dimension-status">{cleanDimStatus(dim)}</span>}
      </div>
    </div>
  );
}

// The card's last line: "scanning for more" with a pulsing dot while the run
// reads files; "waiting" or "paused", with no dot, while it waits for the
// model server (the header and the progress card say what for).
function LiveFooter({ queued, waitName }) {
  return (
    <div className="vlive-footer">
      {!waitName && <span className="vlive-footer__dot" aria-hidden="true" />}
      {waitName ?? t('evaluate.scanningForMore')}{queued != null ? <> · {t('evaluate.filesQueued', { count: queued })}</> : null}
    </div>
  );
}

function LiveViolationsCard({ liveViolations, orderedDims, open, currentDimension, isRunning, waitName, tickerWaitName, queued, review, resultOf, openResults, doneWithout }) {
  const { openGroup, toggleDim, latestOpen, toggleLatest } = open;
  return (
    <div className="vlive-card">
      <LatestGroup liveViolations={liveViolations} isRunning={isRunning} waitName={tickerWaitName} open={latestOpen} onToggle={toggleLatest} passed={review.passed} />
      {orderedDims.map(({ dim, violations }) => (
        <DimensionGroup
          key={dim}
          dim={dim}
          violations={violations}
          open={openGroup === dim}
          scanning={isRunning && sameDim(dim, currentDimension)}
          waitName={waitName}
          result={resultOf(dim)}
          onOpenResults={openResults}
          onToggle={toggleDim}
        />
      ))}
      {review.cleanDims.map((d) => <CleanDimensionRow key={d.id} dim={d} waitName={waitName} />)}
      {doneWithout.map((d) => <DoneDimensionRow key={d.id} dim={d} result={resultOf(d.id)} onOpenResults={openResults} />)}
      {isRunning && <LiveFooter queued={queued} waitName={waitName} />}
    </div>
  );
}

const NOT_A_REVIEW = Object.freeze({ passed: null, cleanDims: [] });

// What a diff review adds to the feed: the checks passed in total, and its
// dimensions that have no findings to group.
function diffReviewOf(progress, orderedDims) {
  if (!isDiffReview(progress)) return NOT_A_REVIEW;
  const cleanDims = (progress.dimensions || []).filter((d) => !orderedDims.some((o) => sameDim(o.dim, d.id)));
  return { passed: checksPassed(progress), cleanDims };
}

export default function LiveViolationsFeed({ liveViolations, job = null, hiddenCarriedCount = 0, newCount = null, onOpenDimension, projectName }) {
  // Per-dim activity timestamps power "latest active dimension on top".
  const lastActivity = useDimensionActivity(liveViolations);

  const isRunning = job?.status === JOB_STATUS.RUNNING;
  // "waiting" / "paused" while the run waits for the model server, else null.
  const waitName = queueShortName(job);
  // Not "paused" in the ticker, whose hover pause already reads that.
  const tickerWaitName = queueTickerName(job);
  // Shares the progress query cache entry with the strip/progress — the hook
  // adds no polling of its own. Only used for the streaming footer/header.
  const { data: progress } = useEvaluationProgress(job?.jobId, !isRunning);
  const runningDim = (progress?.dimensions || []).find((d) => d?.state === DIM_STATE.RUNNING);
  const queued = computeQueuedFiles(runningDim);

  const currentDimension = progress?.currentDimension;
  const orderedDims = useMemo(() => orderDimensions(liveViolations, lastActivity, currentDimension),
    // lastActivity is a ref's current value — it's intentionally not in deps.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [liveViolations, currentDimension]);

  const open = useOpenDims();

  const totalCount = orderedDims.reduce((sum, d) => sum + d.violations.length, 0);
  const review = diffReviewOf(progress, orderedDims);
  const { resultOf, openResults, doneWithout } = useFinishedDimensions({ job, progress, orderedDims, review, onOpenDimension, projectName });
  // The list shows while there is something in it, while the run is live (the
  // latest header says so before the first finding), and for a clean diff
  // review (the checks that passed are its result).
  const showCard = totalCount > 0 || isRunning || review.passed != null;
  // A fully-cached dimension yields zero NEW findings. Bailing out here
  // would make the feed disappear and read as "nothing found", so keep the
  // header whenever the filter is what emptied the list.
  if (!showCard && !hiddenCarriedCount) return null;

  return (
    <div className="vlive-feed">
      {/* The head counts new findings even when the rows include carried ones. */}
      <LiveViolationsHead totalCount={newCount ?? totalCount} isRunning={isRunning} waitName={waitName} passed={review.passed} />
      {showCard && (
        <LiveViolationsCard
          liveViolations={liveViolations}
          orderedDims={orderedDims}
          open={open}
          currentDimension={currentDimension}
          isRunning={isRunning}
          waitName={waitName}
          tickerWaitName={tickerWaitName}
          queued={queued}
          review={review}
          resultOf={resultOf}
          openResults={openResults}
          doneWithout={doneWithout}
        />
      )}
    </div>
  );
}
