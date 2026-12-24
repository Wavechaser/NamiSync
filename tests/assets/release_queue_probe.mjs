// Many sessions can end together. Their releases wait their turn on the page
// (BRIDGE, Small asynchronous native commands), and an ended task's Setup read
// follows its release. The host here answers a release only when a scenario says.
import assert from "node:assert/strict";
import { dirname } from "node:path";
import { assetModules } from "./asset_modules.mjs";
import { TestEventTarget } from "./_event_target.mjs";
import { terminalSnapshot } from "./task_fixture.mjs";

const OPEN = 8;
const ATTEMPTS = 64;
const REQUEUE_DELAYS = [50, 100, 250, 500, 1000, 2000];
const BUSY = ["bridge_busy", "NamiSync is busy. Try this action again."];
const GONE = ["task_unavailable", "That desktop task is no longer available."];
const assetRoot = dirname(process.argv[2]);
const hex = (value) => value.toString(16).padStart(32, "0");
const taskId = (index) => `task-${hex(index + 1)}`;
const sessionId = (index) => hex(index + 1001);

const timers = new Map();
const waits = [];
let nextToken = 1;
globalThis.setTimeout = (callback, milliseconds) => {
  const token = nextToken++;
  timers.set(token, { callback, milliseconds });
  waits.push(milliseconds);
  if ([100, 250].includes(milliseconds)) queueMicrotask(() => { if (timers.delete(token)) callback(); });
  return token;
};
globalThis.clearTimeout = (token) => timers.delete(token);
let minted = 0;
Object.defineProperty(globalThis, "crypto", { configurable: true, value: {
  getRandomValues(bytes) {
    bytes.fill(0);
    new DataView(bytes.buffer).setUint32(12, ++minted);
    return bytes;
  },
} });

async function flush() {
  for (let step = 0; step < 400; step += 1) await Promise.resolve();
}

// Lets the releases a busy host refused queue again. Waits of 100 and 250 ms pass by themselves.
async function passWaits() {
  const passed = [];
  for (const [token, { callback, milliseconds }] of [...timers]) {
    if (!REQUEUE_DELAYS.includes(milliseconds) || !timers.delete(token)) continue;
    passed.push(milliseconds);
    callback();
  }
  await flush();
  return passed;
}

// A page of its own for each scenario: its bridge, its host and what was sent.
async function page() {
  const target = new TestEventTarget();
  globalThis.window = target;
  const releases = [];
  const others = [];
  const reads = [];
  const sent = new Map();
  let peakOpen = 0;
  let peakAttempts = 0;
  const attempts = () => [...sent.values()].filter((entry) => !entry.settled).length;
  const open = () => releases.filter((entry) => !entry.settled && !entry.late).length;
  target.pywebview = { api: { dispatch(raw) {
    if (raw.startsWith("ack:")) return Promise.resolve(true);
    if (raw.startsWith("observe:")) {
      const entry = sent.get(raw.split(":")[1]);
      return Promise.resolve({ transport_version: 1, state: entry.kept !== null ? "ready" : entry.unrecorded ? "unavailable" : "pending", generation: 1,
        request_id: entry.request.request_id, response_token: entry.kept === null ? null : entry.request.request_id,
        completion_token: null, response: entry.kept });
    }
    const request = JSON.parse(raw);
    let resolve;
    let reject;
    const reply = new Promise((accept, refuse) => { resolve = accept; reject = refuse; });
    if (request.command === "read_task_snapshot") {
      reads.push({ request, end() {
        const { task_id, session_id } = request.payload;
        resolve({ transport_version: 1, response_token: null, response: { schema_version: 1,
          request_id: request.request_id, ok: true, result: terminalSnapshot(task_id, session_id, 7) } });
      } });
      return reply;
    }
    const entry = { request, settled: false, late: false, kept: null,
      // The feedback timer is set as the request goes out.
      timer: [...timers].findLast(([, timer]) => timer.milliseconds === 5000)[0],
      answer(response) {
        this.kept = { schema_version: 1, request_id: request.request_id, ...response };
        this.settled = true;
        resolve({ transport_version: 1, response_token: request.request_id, response: this.kept });
        return flush();
      },
      settle(result = { task_id: request.payload.task_id, session_id: request.payload.session_id, scan_unread: false,
        check_unanswered: false, mismatch_cleared: null }) {
        return this.answer({ ok: true, result });
      },
      refuse(code, message) { return this.answer({ ok: false, error: { code, message } }); },
      // The host never answers in time, or its answer is lost.
      stall() {
        this.late = true;
        const { callback } = timers.get(this.timer);
        timers.delete(this.timer);
        callback();
        return flush();
      },
      lose(unrecorded = false) {
        this.late = true;
        this.unrecorded = unrecorded;
        reject(new Error("lost"));
        return flush();
      } };
    sent.set(request.request_id, entry);
    peakAttempts = Math.max(peakAttempts, attempts());
    if (request.command === "release_terminal_session") {
      releases.push(entry);
      peakOpen = Math.max(peakOpen, open());
    } else others.push(entry);
    return reply;
  } } };
  const graph = await assetModules(assetRoot);
  const bridge = await graph.load("bridge.js");
  bridge.markBridgeOperational();
  const watched = [];
  return {
    graph, bridge, releases, others, reads, open, attempts, watched,
    get peakOpen() { return peakOpen; },
    get peakAttempts() { return peakAttempts; },
    sessions: () => releases.map((entry) => entry.request.payload.session_id),
    // Tasks first to last - 1, each with what its page was told.
    async watch(first, last) {
      for (let index = first; index < last; index += 1) {
        const seen = { index, ended: 0, released: 0, refusals: [], states: [] };
        watched[index] = seen;
        bridge.startTaskDrain(taskId(index), sessionId(index), () => { seen.ended += 1; },
          (error) => seen.refusals.push(error), null, () => { seen.released += 1; }, null,
          (_task, _session, status) => seen.states.push(status.state));
      }
      await flush();
    },
    async endAll() {
      for (const read of reads.splice(0)) read.end();
      await flush();
    },
  };
}

const oncePerSession = (host) => assert.equal(new Set(host.sessions()).size, host.releases.length,
  "no session is released twice");
async function settleAll(host) {
  for (let index = 0; index < host.releases.length; index += 1) {
    if (!host.releases[index].settled) await host.releases[index].settle();
  }
}

// A full rail ends at once: every end shows before any release is answered, and
// every session is released once, at most eight at a time.
{
  const host = await page();
  await host.watch(0, 128);
  await host.endAll();
  assert.ok(host.watched.every((seen) => seen.ended === 1), "an end shows without waiting for its release");
  assert.equal(host.releases.length, OPEN, "the rest wait their turn");
  await settleAll(host);
  assert.equal(host.releases.length, 128, "every ended session is released");
  assert.deepEqual(host.sessions(), host.watched.map((seen) => sessionId(seen.index)), "oldest end first");
  oncePerSession(host);
  assert.equal(host.peakOpen, OPEN, "never more than eight releases are open");
  assert.ok(host.watched.every((seen) => seen.released === 1 && seen.refusals.length === 0),
    "no healthy release is refused");
}

// Other commands hold attempts: a release waits for room, and any retired
// attempt makes it, not only a release's.
{
  const host = await page();
  const held = Array.from({ length: ATTEMPTS }, () => host.bridge.createTask());
  await flush();
  await host.watch(0, 3);
  await host.endAll();
  assert.equal(host.releases.length, 0, "no release starts while all 64 attempts are held");
  assert.ok(host.watched.every((seen) => seen.refusals.length === 0), "nor is one refused for want of room");
  await host.others[0].settle({ task_id: taskId(500) });
  await held[0];
  assert.equal(host.releases.length, 1, "a retired attempt lets the next release start");
  await host.others[1].settle({ task_id: taskId(501) });
  assert.equal(host.releases.length, 2);
  await settleAll(host);
  assert.equal(host.releases.length, 3);
  assert.equal(host.peakAttempts, ATTEMPTS);
  assert.ok(host.watched.every((seen) => seen.released === 1 && seen.refusals.length === 0));
}

// A stalled release gives up its place when its reply is late, keeps its
// attempt, and settles through that attempt alone.
{
  const host = await page();
  await host.watch(0, 20);
  await host.endAll();
  await host.releases[0].stall();
  assert.equal(host.watched[0].states.at(-1), "pending");
  assert.equal(host.releases.length, OPEN + 1, "a late release does not hold back the rest");
  assert.equal(host.attempts(), OPEN + 1, "a late release still holds its attempt");
  await host.releases[0].settle();
  assert.equal(host.watched[0].released, 1);
  assert.equal(host.releases.length, OPEN + 1, "a late release gives up its place once");
  // A lost reply is looked up on the original request, and recovers with it.
  await host.releases[1].lose();
  assert.equal(host.watched[1].states.at(-1), "pending");
  assert.equal(host.releases.length, OPEN + 2);
  await settleAll(host);
  assert.equal(host.releases.length, 20);
  oncePerSession(host);
  assert.equal(host.peakOpen, OPEN);
}

// Nor do lost replies of which the host has no record.
{
  const host = await page();
  await host.watch(0, 20);
  await host.endAll();
  for (let index = 0; index < OPEN; index += 1) await host.releases[index].lose(true);
  assert.equal(host.watched[0].states.at(-1), "unavailable");
  assert.equal(host.releases.length, 2 * OPEN, "a lost release does not hold back the rest");
  for (let index = OPEN; index < host.releases.length; index += 1) await host.releases[index].settle();
  assert.equal(host.releases.length, 20);
  oncePerSession(host);
}

// Stalled releases that hold every attempt stop the queue, which goes on when
// one of them settles.
{
  const host = await page();
  await host.watch(0, 70);
  await host.endAll();
  for (let index = 0; index < ATTEMPTS; index += 1) await host.releases[index].stall();
  assert.equal(host.releases.length, ATTEMPTS, "no release starts past 64 attempts");
  assert.ok(host.watched.every((seen) => seen.refusals.length === 0), "a waiting release is not a refused one");
  await settleAll(host);
  assert.equal(host.releases.length, 70);
  assert.equal(host.peakAttempts, ATTEMPTS);
  oncePerSession(host);
}

// A refused release makes room. Unless the host was busy, it is sent again only
// by its own Retry, once.
{
  const host = await page();
  await host.watch(0, 20);
  await host.endAll();
  await host.releases[0].refuse(...GONE);
  assert.equal(host.releases.length, OPEN + 1, "a refused release makes room");
  await host.releases[1].refuse("internal_error", "NamiSync could not complete the desktop action.");
  assert.equal(host.releases.length, OPEN + 2, "so does one whose outcome cannot be known");
  assert.equal(host.watched[1].refusals[0].retry, null);
  assert.deepEqual(await passWaits(), [], "neither is queued again by itself");
  const [refused] = host.watched[0].refusals;
  refused.retry();
  refused.retry();
  await flush();
  assert.equal(host.releases.length, OPEN + 2, "a retried release waits its turn too");
  await settleAll(host);
  assert.equal(host.releases.length, 21);
  assert.equal(host.sessions().filter((id) => id === sessionId(0)).length, 2, "one Retry sends one release");
  assert.equal(host.watched[0].released, 1);
}

// A busy host refuses a release unread: it queues again behind the others,
// without a word, and settles once.
{
  const host = await page();
  await host.watch(0, 20);
  await host.endAll();
  await host.releases[0].refuse(...BUSY);
  assert.equal(host.releases.length, OPEN + 1, "it makes room while it waits");
  await passWaits();
  assert.equal(host.releases.length, OPEN + 1, "and then waits its turn");
  await settleAll(host);
  assert.deepEqual(host.sessions(), [...host.watched.keys(), 0].map(sessionId));
  assert.equal(host.peakOpen, OPEN);
  assert.ok(host.watched.every((seen) => seen.released === 1 && seen.refusals.length === 0));
}

// A host that stays busy is asked seven times for each task, at the polls'
// waits; then Retry is offered, and asks as often again.
{
  const host = await page();
  await host.watch(0, 10);
  await host.endAll();
  waits.length = 0;
  const passed = [];
  const asked = (index) => host.sessions().filter((id) => id === sessionId(index)).length;
  const refuseAll = async () => {
    for (let index = 0; index < host.releases.length; index += 1) {
      if (!host.releases[index].settled) await host.releases[index].refuse(...BUSY);
      assert.ok(host.watched.every((seen) => seen.refusals.length === 0 || asked(seen.index) % 7 === 0),
        "nothing is offered while it still asks");
      if (index === host.releases.length - 1) passed.push(...await passWaits());
    }
  };
  await refuseAll();
  assert.equal(host.open(), 0);
  for (const { index, refusals } of host.watched) {
    assert.equal(asked(index), 7);
    assert.deepEqual(refusals.map((error) => typeof error.retry), ["function"]);
  }
  passed.push(...waits.filter((wait) => [100, 250].includes(wait)));
  assert.deepEqual(passed.toSorted((a, b) => a - b), REQUEUE_DELAYS.flatMap((wait) => Array(10).fill(wait)));
  assert.equal(host.peakOpen, OPEN);
  host.watched[0].refusals.pop().retry();
  await flush();
  await refuseAll();
  assert.equal(host.releases.length, 77);
  assert.equal(host.watched[0].refusals.length, 1);
  host.watched[0].refusals[0].retry();
  await flush();
  await settleAll(host);
  assert.equal(host.releases.length, 78);
  assert.equal(host.watched[0].released, 1);
}

// A task closed or replaced in that wait is not released again; one whose Close
// waits for the release is.
{
  const host = await page();
  await host.watch(0, 3);
  await host.endAll();
  const closing = host.bridge.closeTask(taskId(0), sessionId(0));
  const waiting = host.bridge.closeTask(taskId(2), sessionId(2));
  await flush();
  for (const release of [...host.releases]) await release.refuse(...BUSY);
  await host.others[0].settle({ task_id: taskId(0), session_id: sessionId(0), disposition: "closed" });
  await host.others[1].settle({ task_id: taskId(2), session_id: sessionId(2), disposition: "pending" });
  await Promise.all([closing, waiting]);
  host.bridge.startTaskDrain(taskId(1), sessionId(901), () => {}, assert.fail);
  await passWaits();
  assert.deepEqual(host.sessions(), [0, 1, 2, 2].map(sessionId));
  await settleAll(host);
  assert.deepEqual(host.watched.map((seen) => seen.released), [0, 0, 1]);
}

// A task that is closed or replaced while its release waits is never released.
{
  const host = await page();
  await host.watch(0, 12);
  await host.endAll();
  const closing = host.bridge.closeTask(taskId(9), sessionId(9));
  const waiting = host.bridge.closeTask(taskId(11), sessionId(11));
  await flush();
  await host.others[0].settle({ task_id: taskId(9), session_id: sessionId(9), disposition: "closed" });
  await host.others[1].settle({ task_id: taskId(11), session_id: sessionId(11), disposition: "pending" });
  await Promise.all([closing, waiting]);
  host.bridge.startTaskDrain(taskId(10), sessionId(900), () => {}, assert.fail);
  await settleAll(host);
  assert.deepEqual(host.sessions(), [0, 1, 2, 3, 4, 5, 6, 7, 8, 11].map(sessionId),
    "a closed or replaced task leaves the queue; one whose Close waits for the release keeps its place");
  assert.equal(host.watched[9].released + host.watched[10].released, 0);
}

// The page of a waiting task, and when its Setup is read.
{
  const host = await page();
  const { createTaskCommands } = await host.graph.load("task_commands.js");
  const { taskRecoveryActions } = await host.graph.load("task_status.js");
  const { wording } = await host.graph.load("causes.js");
  const tasks = new Map();
  const setups = [];
  const noop = () => {};
  const app = createTaskCommands({
    tasks, nav: { location: { taskId: null } }, currentTask: () => null, renderTasks: noop,
    renderHostCause: noop, clearCapacityNotice: noop,
    session: { observeSessionCommands: noop, settleUnlistedExecution: noop, retireSessionCommands: noop },
    setup: { loadTaskSetup: (task) => setups.push(task.id), settleReplacements: noop, retireReplacement: noop,
      removeBatchOrigin: noop, prepareBatchClose: noop, batchTaskBlockReason: () => null, replacedBy: () => null },
    resetReviewSession: noop, adoptReviewSession: noop, readAdoptedReview: noop, prepareReviewClose: noop,
    cancelAutomaticReview: noop, observeReviewUpdate: () => "rail", resumeReviewReads: noop, refreshAfterRelease: noop,
  });
  const count = (index) => setups.filter((id) => id === taskId(index)).length;
  const owners = Array.from({ length: 14 }, (_, index) => app.adoptTaskStart(
    { task_id: taskId(index), request_id: hex(index + 5001), session_id: sessionId(index) }, "inventory"));
  await flush();
  await host.endAll();
  assert.equal(host.releases.length, OPEN);
  assert.deepEqual(setups, [], "no Setup is read before its release is answered");
  for (const owner of owners) {
    const recovery = taskRecoveryActions(owner);
    assert.equal(owner.snapshot.snapshot.session_state, "completed", "the end itself does not wait");
    assert.deepEqual([recovery.message, recovery.retryVisible, wording(owner.causes.error)], [null, false, null],
      "a waiting task directs to no recovery");
    assert.equal(app.taskCloseBlockReason(owner), null, "its Close stays usable");
  }

  // Close waits for the queued release, then goes on without a Setup read that would race it.
  app.closeRetainedTask(taskId(13));
  await flush();
  await host.others[0].settle({ task_id: taskId(13), session_id: sessionId(13), disposition: "pending" });
  assert.equal(owners[13].attempts.close.state, "waiting");

  await host.releases[0].settle();
  assert.deepEqual(setups, [taskId(0)], "a settled release reads its task's Setup");
  await host.releases[1].stall();
  assert.equal(count(1), 1, "so does a late one, once");
  await host.releases[1].settle();
  assert.equal(count(1), 2, "whose Setup is read as it is after the release too");
  await host.releases[2].refuse(...GONE);
  assert.equal(count(2), 1, "a refused release reads Setup");
  assert.match(wording(owners[2].causes.error), /Select Retry updates/);
  assert.equal(taskRecoveryActions(owners[2]).retryVisible, true);
  await host.releases[3].refuse("internal_error", "NamiSync could not complete the desktop action.");
  assert.equal(count(3), 1, "a release whose outcome cannot be known reads Setup");
  await host.releases[4].lose(true);
  assert.equal(owners[4].attempts.drain.releaseRecovery.state, "unavailable");
  assert.equal(count(4), 1, "so does one whose reply is lost");
  await host.releases[5].refuse(...BUSY);
  assert.equal(count(5), 0, "one that will be asked again does not read Setup yet");
  assert.deepEqual([taskRecoveryActions(owners[5]).message, taskRecoveryActions(owners[5]).retryVisible,
    wording(owners[5].causes.error)], [null, false, null], "nor does its task direct to a recovery");
  await passWaits();

  // A Close pressed while the release is open is not its continuation. Refused
  // after the release settled, it leaves a Setup that no one has read.
  app.closeRetainedTask(taskId(6));
  await flush();
  await host.releases[6].settle();
  assert.equal(count(6), 0, "Close may still take the task");
  await host.others[1].refuse(...BUSY);
  assert.equal(count(6), 1, "a refused one does not, so its Setup is read");
  app.closeRetainedTask(taskId(6));
  await flush();
  await host.others[2].refuse(...BUSY);
  assert.equal(count(6), 1, "a Setup already read is not read again, whose failure would hide the refusal");

  await settleAll(host);
  assert.equal(count(5), 1);
  assert.equal(count(13), 0, "a Close sent on the release takes the task with it");
  assert.equal(host.others.length, 4);
  await host.others[3].refuse(...GONE);
  assert.equal(count(13), 1, "a refused Close leaves the task, so its Setup is read");
  assert.deepEqual(setups.toSorted(), owners.flatMap((owner, index) => Array(index === 1 ? 2 : 1).fill(owner.id)));
}
