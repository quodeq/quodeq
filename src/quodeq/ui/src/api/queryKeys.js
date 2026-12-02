/**
 * Typed query-key factories.
 *
 * Convention: [scope, id, ...subkey]. Pass the scope-prefix to
 * queryClient.invalidateQueries() to refetch the whole subtree.
 *
 *   evaluationKeys.evaluation('job-1')   // ['evaluation', 'job-1']         (subtree)
 *   evaluationKeys.status('job-1')       // ['evaluation', 'job-1', 'status']
 *   projectKeys.project('p1')            // ['project', 'p1', 'local']      (subtree)
 *   projectKeys.scores('p1', 'r1')       // ['project', 'p1', 'local', 'scores', 'r1']
 *   systemKeys.health()                  // ['system', 'health']
 *
 * projectKeys.* take a trailing `source` ('local' | 'shared', defaults to
 * 'local') so a project the user has pulled locally never collides in cache
 * with its shared-repo mirror of the same projectId — switching sources
 * always misses the other source's cache instead of serving stale data.
 * The source segment sits right after projectId, so `project(projectId)`
 * (no source) still prefix-matches every subkey for the *local* source only;
 * pass the caller's source explicitly if it should also match shared entries.
 */
import { DEFAULT_PROJECT_SOURCE } from '../vocab/projectSource.js';
import { FINDING_TYPE } from '../vocab/findingType.js';
import { LATEST_RUN_ID } from '../constants.js';

// Stand-in job/run id for queries kept mounted with `enabled: false`:
// react-query still wants a stable key, and routing the placeholder through
// the factories below keeps it in the same cache subtree as the real entries.
export const NO_JOB_ID = "_none_";

const EVALUATION_SCOPE = "evaluation"; // query-key prefix for the evaluationKeys.* subtree below

export const evaluationKeys = {
  all: () => [EVALUATION_SCOPE],
  evaluation: (jobId) => [EVALUATION_SCOPE, jobId],
  status: (jobId) => [EVALUATION_SCOPE, jobId, "status"],
  findings: (jobId) => [EVALUATION_SCOPE, jobId, "findings"],
  dimensions: (jobId) => [EVALUATION_SCOPE, jobId, "dimensions"],
};

// The project-key layout: ["project", projectId, source, ...subkey]. Every
// factory below and samePlaceholderScope's index reads go through these two,
// so the layout is written once.
const PROJECT_SCOPE = "project";
const PROJECT_ID_INDEX = 1;
const PROJECT_SOURCE_INDEX = 2;
// The subkey segment that marks a dashboard-payload key, and its position.
const DASHBOARD_KIND = "dashboard";

/**
 * Build a project-scoped query key.
 * @param {string} projectId
 * @param {string} source 'local' | 'shared'
 * @param {...*} subkey Trailing segments identifying the query within the project subtree.
 * @returns {Array} ["project", projectId, source, ...subkey]
 */
function projectScope(projectId, source, ...subkey) {
  return [PROJECT_SCOPE, projectId, source, ...subkey];
}

export const projectKeys = {
  all: () => [PROJECT_SCOPE],
  project: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source),
  scores: (projectId, asOf, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "scores", asOf || LATEST_RUN_ID),
  /**
   * Detail /scores deferred, per finding kind (violation | compliance). Keyed
   * on content (as-of run, dimension, scope), not on the /scores response it
   * was fetched for: the next response's items read the same rows, and an
   * invalidation of the project subtree refetches them in place.
   */
  findingDetail: (projectId, asOf, kind, dimension, scope = {}) => projectScope(
    projectId, DEFAULT_PROJECT_SOURCE, "findingDetail", kind, asOf || LATEST_RUN_ID, dimension,
    scope.principle ?? null, scope.pathPrefix ?? null,
  ),
  /** findingDetail for the compliance kind. */
  complianceDetail: (projectId, asOf, dimension, scope = {}) =>
    projectKeys.findingDetail(projectId, asOf, FINDING_TYPE.COMPLIANCE, dimension, scope),
  /**
   * Detail /scores/<run> deferred: one run's lists, on either source. Takes
   * the ref a run finding carries (api/complianceDetail.js) plus the kind
   * and the request scope.
   */
  runFindingDetail: ({ project, run, dimension, source = DEFAULT_PROJECT_SOURCE }, kind, scope = {}) =>
    projectScope(
      project, source, "runFindingDetail", kind, run, dimension,
      scope.principle ?? null, scope.pathPrefix ?? null,
    ),
  /** One run's dashboard payload; the latest run when `run` is empty. */
  dashboard: (projectId, run, source = DEFAULT_PROJECT_SOURCE) =>
    projectScope(projectId, source, DASHBOARD_KIND, run || LATEST_RUN_ID),
  runs: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "runs"),
  runLog: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "runLog"),
  /**
   * One entry per frames mode and finding selection (selectionKey, see
   * features/map/model/riskSelection.js); every finding keeps the bare key.
   */
  mapHistory: (projectId, frames, source = DEFAULT_PROJECT_SOURCE, selectionKey = null) => (selectionKey
    ? projectScope(projectId, source, "mapHistory", frames, selectionKey)
    : projectScope(projectId, source, "mapHistory", frames)),
  // The run diff (baseline counts per requirement, since-baseline lists).
  // In the project subtree so dismissals invalidate it with the rest.
  runDiff: (projectId, run, against = null, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "runDiff", run || LATEST_RUN_ID, against),
  info: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "info"),
  // One dimension's per-principle score series (the dimension and principle
  // pages). In the project subtree so dismiss and formula invalidations refetch it.
  principleSeries: (projectId, dimension, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "principleSeries", dimension),
  // Explorer (dimension detail) queries. Distinct from `scores`: that one is
  // GET /projects/<p>/scores?as_of= (full payload incl. trend/availableRuns),
  // runScores is the slim GET /projects/<p>/scores/<run> used for the rescore
  // merge. Both sit inside the project subtree on purpose, so every existing
  // mutation invalidation (dismiss/delete/formula reconcile) reaches them.
  runScores: (projectId, run, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "runScores", run || LATEST_RUN_ID),
  // The Dismissed tab's list. In the project subtree so the reconcile after
  // a suppression mutation refreshes it; the dismiss flow prepends the entry
  // the server answers with (see api/dismissedListCache.js).
  dismissed: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "dismissed"),
  // Compare tab's slim per-project payload. Lives inside the project subtree
  // on purpose: dismiss/delete/formula invalidations must reach it, or the
  // fleet table would keep showing pre-dismissal scores.
  compareSummary: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "compareSummary"),
  // Per-project enabled-standards set, fetched by Compare so every row is
  // filtered to that project's own visible dimensions (as Overview does).
  standardsVisibility: (projectId, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "standardsVisibility"),
  dimensionEval: (projectId, run, dimension, source = DEFAULT_PROJECT_SOURCE) => projectScope(projectId, source, "dimensionEval", run || LATEST_RUN_ID, dimension),
};

/**
 * placeholderData guard for project-scoped queries.
 *
 * React Query's `placeholderData: (prev) => prev` is OBSERVER-scoped, not
 * key-scoped: it hands back the last data this observer rendered no matter
 * which key produced it. That's what makes run-to-run Overview navigation feel
 * instant — but it also means switching PROJECTS leaves the previous project's
 * payload on screen, with `isLoading` false (status is 'success' on
 * placeholder data), until the new fetch lands. On a large project that is
 * several seconds of the wrong project's grades, visually indistinguishable
 * from the new project's real data.
 *
 * Gate the reuse on the key's project+source segments so a placeholder only
 * survives a change WITHIN one project's subtree (i.e. the run swap it exists
 * for), and a project or source switch falls through to a real loading state.
 *
 *   placeholderData: (prev, prevQuery) =>
 *     samePlaceholderScope(prevQuery, projectId, source) ? prev : undefined
 *
 * Reads the project/source segments through the same index constants the
 * factories above build with, so the layout is defined in one place.
 */
export function samePlaceholderScope(previousQuery, projectId, source = DEFAULT_PROJECT_SOURCE) {
  const key = previousQuery?.queryKey;
  if (!Array.isArray(key)) return false;
  return key[PROJECT_ID_INDEX] === projectId && key[PROJECT_SOURCE_INDEX] === source;
}

/**
 * True for every project-scoped query that reads one specific run (its
 * dashboard, scores, dimension evals, ...), whichever project or source it
 * belongs to. Run ids are unique across projects.
 */
export function isRunQueryKey(queryKey, runId) {
  return Array.isArray(queryKey) && queryKey[0] === PROJECT_SCOPE && queryKey.includes(runId);
}

const SYSTEM_SCOPE = "system"; // query-key prefix for the systemKeys.* subtree below

export const systemKeys = {
  all: () => [SYSTEM_SCOPE],
  health: () => [SYSTEM_SCOPE, "health"],
  ollama: () => [SYSTEM_SCOPE, "ollama"],
  llamacpp: () => [SYSTEM_SCOPE, "llamacpp"],
  omlx: () => [SYSTEM_SCOPE, "omlx"],
};

const LIST_KEY = "list"; // the list subkey shared by the projects, standards and shared scopes
const CLONE_KEY = "clone"; // the projects subkey of the clone job slot
const PROJECTS_SCOPE = "projects"; // query-key prefix for the projectsKeys.* subtree

export const projectsKeys = {
  all: () => [PROJECTS_SCOPE],
  list: () => [PROJECTS_SCOPE, LIST_KEY],
  clone: () => [PROJECTS_SCOPE, CLONE_KEY],
  // The server's warm-up snapshot that rode on the last list response
  // (features/rebuild/warmupSnapshot.js); never fetched on its own.
  warmup: () => [PROJECTS_SCOPE, "warmup"],
};

const STANDARDS_SCOPE = "standards"; // query-key prefix for the standardsKeys.* subtree below

export const standardsKeys = {
  all: () => [STANDARDS_SCOPE],
  list: () => [STANDARDS_SCOPE, LIST_KEY],
  cwes: () => [STANDARDS_SCOPE, "cwes"],
  overrides: (projectId) => [STANDARDS_SCOPE, "overrides", projectId],
  detail: (standardId) => [STANDARDS_SCOPE, "detail", standardId],
};

const SETTINGS_SCOPE = "settings"; // query-key prefix for the settingsKeys.* subtree below

export const settingsKeys = {
  all: () => [SETTINGS_SCOPE],
  aiClients: () => [SETTINGS_SCOPE, "aiClients"],
  clientModels: (clientId) => [SETTINGS_SCOPE, "clientModels", clientId],
  providerConfigs: () => [SETTINGS_SCOPE, "providerConfigs"],
  effortLevels: (providerId, model) => [SETTINGS_SCOPE, "effortLevels", providerId, model],
  knownModels: (providerId) => [SETTINGS_SCOPE, "knownModels", providerId],
  ollamaModels: () => [SETTINGS_SCOPE, "ollamaModels"],
  llamacppModels: () => [SETTINGS_SCOPE, "llamacppModels"],
  omlxModels: () => [SETTINGS_SCOPE, "omlxModels"],
};

const SHARED_SCOPE = "shared"; // query-key prefix for the sharedKeys.* subtree below

export const sharedKeys = {
  all: () => [SHARED_SCOPE],
  status: () => [SHARED_SCOPE, "status"],
  list: () => [SHARED_SCOPE, LIST_KEY],
};

// The grade-formula editor's rescore-progress poll. Outside the `project`
// scope on purpose: when a pass lands the editor drops projectKeys.all(),
// and that must not also refetch the poll that noticed it.
const GRADE_FORMULA = "gradeFormula";
export const gradeFormulaKeys = {
  rescore: () => [GRADE_FORMULA, "rescore"],
  current: () => [GRADE_FORMULA, "current"],
  inputs: () => [GRADE_FORMULA, "inputs"],
};

// Settings › Storage. The clean progress and the preview sit OUTSIDE the
// summary's prefix on purpose: invalidating ['storage'] after a change must
// not refetch the poll or re-run the preview's disk walk.
export const storageKeys = {
  summary: () => ["storage"],
  clean: () => ["storageClean"],
  preview: () => ["storagePreview"],
};
