/**
 * What the UI says about a run waiting for the local model server.
 *
 * A queued run is still `running`: it waits its turn before it starts, or
 * it stepped aside mid-run so a manual run could use the server. While it
 * waits, its job carries `queueWait` ({server, ahead, aside, since, holder});
 * once it holds the server the field is gone. A run that never waited, and
 * every run from an older build, carries none, so everything here returns
 * null for it and adds no chrome.
 */
import { t } from '../strings/index.js';
import { JOB_STATUS } from '../vocab/jobStatus.js';

/** The wait of a running job; null when it holds the server or is not running. */
export function queueWaitOf(job) {
  const wait = job?.queueWait;
  if (job?.status !== JOB_STATUS.RUNNING || !wait || typeof wait !== 'object') return null;
  return wait;
}

/** "localhost:11434" for "http://localhost:11434/v1": the scheme and path go; any other key stays. */
export function serverLabel(server) {
  return String(server || '').replace(/^[a-z][a-z0-9+.-]*:\/\//i, '').replace(/\/.*$/, '');
}

/** The header's word for a waiting run; null when it is not waiting. */
export function queueTermName(job) {
  const wait = queueWaitOf(job);
  if (!wait) return null;
  return t(wait.aside ? 'evaluate.termQueuedAside' : 'evaluate.termQueued');
}

/**
 * One word for a waiting run where a tile, a feed row or the topbar chip
 * would otherwise say it is analyzing or scanning: "waiting", or "paused"
 * for a run that stepped aside. Null when it is not waiting.
 */
export function queueShortName(job) {
  const wait = queueWaitOf(job);
  if (!wait) return null;
  return t(wait.aside ? 'evaluate.queuedShortAside' : 'evaluate.queuedShort');
}

/**
 * The live ticker's word for a waiting run. Its own hover pause already
 * reads "paused", so a run that stepped aside says what it is paused for
 * there ("paused for a manual run"); a waiting run says "waiting".
 */
export function queueTickerName(job) {
  return queueWaitOf(job)?.aside ? queueTermName(job) : queueShortName(job);
}

/** Who holds the server, in a few words; null when the line shows no holder. */
function holderText(holder) {
  if (!holder) return null;
  const who = holder.label || t('evaluate.queueHolderUnnamed');
  return t(holder.exclusive ? 'evaluate.queueHolderExclusive' : 'evaluate.queueHolder', { who });
}

/** How many runs go first; null when this run is next. */
function aheadText(ahead) {
  if (!Number.isInteger(ahead) || ahead <= 0) return null;
  return t(ahead === 1 ? 'evaluate.queueAheadOne' : 'evaluate.queueAheadMany', { count: ahead });
}

/**
 * The line under the header: why the run is not moving and behind what.
 * "Waiting for the model server at localhost:11434. In use by run X, an
 * exclusive run. 2 runs go first." Null when the run is not waiting.
 */
export function queueWaitSentence(job) {
  const wait = queueWaitOf(job);
  if (!wait) return null;
  const lead = t(wait.aside ? 'evaluate.queueAsideLead' : 'evaluate.queueWaitLead', { server: serverLabel(wait.server) });
  return [lead, holderText(wait.holder), aheadText(wait.ahead)].filter(Boolean).join(' ');
}
