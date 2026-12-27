import {
  dispatchInteractive,
  startTaskDrain,
} from "./bridge.js";
import {
  bootstrapTestBridge,
  installTestBridgeReadiness,
} from "./bootstrap_test_bridge.js";
import { renderText } from "./render.js";

// This page starts tasks directly and has no unsubmitted pair list.
globalThis.namiCloseBatch = () => 0;
installTestBridgeReadiness();
await bootstrapTestBridge();


const status = document.querySelector("#status");
const tasks = new Map();
const samples = [];
const gaps = [];
const SAMPLE_REPORT_BATCH_SIZE = 100;
const MAX_PENDING_ORDINARY_SAMPLE_REPORTS = 4;
const MAX_PENDING_SAMPLE_REPORTS = 16;
let reporting = Promise.resolve();
let failureReported = false;
let terminalRecords = 0;
let progressMonotonic = true;
let benchmarkStartedAt = null;
let reportQueued = 0;
let reportCompleted = 0;
let activeReport = null;
let pendingSampleReports = 0;
let pendingOrdinarySampleReports = 0;


function isTaskStart(value) {
  return value !== null &&
    typeof value === "object" &&
    Object.keys(value).sort().join(",") ===
      "request_id,session_id,task_id" &&
    /^task-[0-9a-f]{32}$/.test(value.task_id) &&
    /^[0-9a-f]{32}$/.test(value.request_id) &&
    /^[0-9a-f]{32}$/.test(value.session_id);
}


function enqueueReport(kind, value, terminalAdjacent = false) {
  if (failureReported) return reporting;
  if (kind === "samples") {
    if (
      pendingSampleReports >= MAX_PENDING_SAMPLE_REPORTS ||
      (!terminalAdjacent &&
        pendingOrdinarySampleReports >= MAX_PENDING_ORDINARY_SAMPLE_REPORTS)
    ) {
      const error = new Error("benchmark sample reporting is saturated");
      error.benchmarkStage = "report:samples:capacity";
      fail(error);
      throw error;
    }
    pendingSampleReports += 1;
    if (!terminalAdjacent) {
      pendingOrdinarySampleReports += 1;
    }
  }
  reportQueued += 1;
  const reportIndex = reportQueued;
  const request = reporting.then(async () => {
    try {
      if (failureReported) return;
      activeReport = {
        index: reportIndex,
        kind,
        sample_count: Array.isArray(value) ? value.length : null,
      };
      const result = await dispatchInteractive(
        "benchmark_report",
        { kind, value },
        (candidate) => candidate !== null && typeof candidate === "object",
      );
      reportCompleted = reportIndex;
      return result;
    } catch (error) {
      if (typeof error === "object" && error !== null) {
        error.benchmarkStage = `report:${kind}`;
      }
      fail(error);
      throw error;
    } finally {
      activeReport = null;
      if (kind === "samples") {
        pendingSampleReports -= 1;
        if (!terminalAdjacent) {
          pendingOrdinarySampleReports -= 1;
        }
      }
    }
  });
  reporting = request.catch(() => undefined);
  return request;
}


function flushSamples(terminalAdjacent = false) {
  if (failureReported || samples.length === 0) {
    return;
  }
  enqueueReport(
    "samples",
    samples.splice(0, samples.length),
    terminalAdjacent,
  );
}


function fixtureBytes(value) {
  if (typeof value !== "string" || !/^(?:[1-9][0-9]{0,3})$/.test(value)) {
    throw new TypeError("benchmark byte coordinate is invalid");
  }
  const decoded = Number(value);
  if (decoded < 1 || decoded > 1500) {
    throw new RangeError("benchmark byte coordinate is outside the fixture");
  }
  return decoded;
}


function summarizeRecordTerminal(result) {
  return {
    headline: result.headline,
    filesystem: result.filesystem,
    integrity: result.integrity,
    recording: result.recording,
    audit: result.audit,
    disposition: result.disposition,
    canceled: result.canceled,
    phase_count: result.phases.length,
    bytes_done: fixtureBytes(result.bytes_done),
    bytes_total: fixtureBytes(result.bytes_total),
    error: result.error,
  };
}


async function finish() {
  if (failureReported) return;
  flushSamples();
  await reporting;
  if (failureReported) return;
  await enqueueReport("complete", {
    gap_events: gaps,
    progress_monotonic: progressMonotonic,
    session_ids: [...tasks.values()].map((task) => task.identity.session_id),
    task_count: tasks.size,
    terminal_record_count: terminalRecords,
  });
  renderText(status, "Benchmark complete. The parent harness will close this window.");
  // This final request is a one-way close handshake. Its native admission
  // proves the preceding DOM mutation; the parent intentionally closes before
  // Chromium is guaranteed to receive the response.
  void enqueueReport("presented", null).catch(() => undefined);
}


function acceptUpdate(task, snapshot) {
  if (failureReported || task.revision === snapshot.revision) return;
  if (snapshot.revision < task.revision || task.terminal) {
    throw new Error("benchmark snapshot regressed");
  }
  if (snapshot.loss_count || snapshot.gap_first_missed_seq !== null || snapshot.progress_inconsistent) {
    gaps.push({ session_id: snapshot.session_id, revision: snapshot.revision });
  }
  const terminal = snapshot.session_state !== "active";
  const result = terminal ? summarizeRecordTerminal(snapshot.terminal_result) : null;
  const position = terminal ? result.bytes_done
    : snapshot.presentation.determinate ? Math.round(snapshot.presentation.value * 15) : null;
  if (position !== null) {
    if (position < task.lastProgress) progressMonotonic = false;
    task.lastProgress = position;
  }
  const label = terminal ? result.headline : snapshot.lifecycle_state;
  renderText(task.row, `${label}: ${task.lastProgress} / 1500`);
  const sample = {
    session_id: snapshot.session_id,
    revision: snapshot.revision,
    observed_ms: Date.now(),
    observed_offset_ms: performance.now() - benchmarkStartedAt,
    position,
    settled: snapshot.last_settled_operation_id,
    lifecycle: snapshot.lifecycle_state,
    state: snapshot.session_state,
    result,
  };
  task.revision = snapshot.revision;
  task.terminal = terminal;
  if (terminal) flushSamples(true);
  samples.push(sample);
  if (terminal || samples.length >= SAMPLE_REPORT_BATCH_SIZE) flushSamples(terminal);
  if (terminal && ++terminalRecords === 4) {
    void finish().catch((error) => fail(error, "finish"));
  }
}


function fail(error, source = "task") {
  if (failureReported) {
    return;
  }
  failureReported = true;
  const name = typeof error?.name === "string" ? error.name : "Error";
  renderText(status, `Benchmark failed (${name}).`);
  const bufferedSampleCount = samples.length;
  samples.length = 0;
  const failureValue = {
    failure: name,
    failure_source: typeof error?.benchmarkStage === "string"
      ? error.benchmarkStage
      : source,
    failure_message: typeof error?.message === "string"
      ? error.message.slice(0, 256)
      : null,
    active_report: activeReport,
    report_queued: reportQueued,
    report_completed: reportCompleted,
    buffered_sample_count: bufferedSampleCount,
    gap_events: gaps,
    progress_monotonic: progressMonotonic,
    session_ids: [...tasks.values()]
      .map((task) => task.identity.session_id),
    task_count: tasks.size,
    terminal_record_count: terminalRecords,
  };
  void reporting.then(() => dispatchInteractive(
    "benchmark_report",
    { kind: "complete", value: failureValue },
    (result) => result?.accepted === true,
  )).catch(() => undefined);
}


async function start() {
  renderText(status, "Waiting for the benchmark start handshake…");
  await dispatchInteractive(
    "benchmark_report",
    { kind: "ready", value: null },
    (value) => value?.accepted === true,
  );
  renderText(status, "Running the 60-second event fixture…");
  benchmarkStartedAt = performance.now();
  const starts = await dispatchInteractive(
    "benchmark_start",
    {},
    (value) => Array.isArray(value) && value.length === 4 && value.every(isTaskStart),
  );
  for (const identity of starts) {
    const row = document.createElement("p");
    status.after(row);
    const task = { identity, row, revision: -1, lastProgress: 0, terminal: false };
    tasks.set(identity.task_id, task);
    startTaskDrain(
      identity.task_id,
      identity.session_id,
      (snapshot) => acceptUpdate(task, snapshot),
      (error) => fail(error, `task:${identity.task_id}`),
    );
  }
}


void start().catch((error) => fail(error, "start"));
