import assert from "node:assert/strict";
import test from "node:test";
import { needsAttention } from "../src/collabStatus.ts";
import { openLiveSocket } from "../src/liveSocket.ts";
import { mergeBlockReason, verificationState } from "../src/mergeReview.ts";

function fakeBrowser(t) {
  const sockets = [];
  const timers = new Map();
  let id = 0;
  const browser = Object.assign(new EventTarget(), {
    setTimeout(fn, ms) {
      timers.set(++id, { fn, ms });
      return id;
    },
    clearTimeout(timer) { timers.delete(timer); },
  });
  class Socket {
    constructor(url) {
      assert.equal(url, "ws://testserver/ws/tasks/all");
      sockets.push(this);
    }
    emit(data) { this.onmessage({ data: JSON.stringify(data) }); }
    close() {
      this.closed = true;
      this.onclose?.();
    }
  }
  const oldWindow = globalThis.window;
  const oldSocket = globalThis.WebSocket;
  globalThis.window = browser;
  globalThis.WebSocket = Socket;
  t.after(() => {
    globalThis.WebSocket = oldSocket;
    globalThis.window = oldWindow;
    assert.equal(timers.size, 0, "connection cleanup must clear every timer");
  });
  return {
    sockets, browser, timers,
    fire(ms) {
      const entry = [...timers].find(([, timer]) => timer.ms === ms);
      assert.ok(entry, "missing timer of " + ms + "ms");
      timers.delete(entry[0]);
      entry[1].fn();
    },
    start(refresh, events, offline) {
      const live = openLiveSocket("ws://testserver/ws/tasks/all", (v) => events.push(v), {
        refresh, onOffline: (value) => offline.push(value),
      });
      return live;
    },
  };
}

test("snapshots precede buffered messages and old sockets cannot overwrite the new task", async (t) => {
  const { start, sockets, fire, timers } = fakeBrowser(t);
  const events = [], offline = [], reads = [];
  const live = start((signal) => new Promise((resolve) => reads.push({ signal, resolve })), events, offline);
  const initial = sockets[0].onopen();
  sockets[0].emit("old");
  sockets[0].onerror();
  assert.equal(reads[0].signal.aborted, true);
  assert.equal(timers.size, 1);
  fire(1000);
  const second = sockets[1].onopen();
  sockets[1].emit("started");
  sockets[1].onmessage({ data: "not JSON" });
  sockets[1].emit("finished");
  reads[0].resolve();
  await initial;
  assert.deepEqual(events, []);
  assert.deepEqual(offline, [true]);
  events.push("snapshot");
  reads[1].resolve();
  await second;
  sockets[0].emit("late");
  sockets[1].emit("live");
  assert.deepEqual(events, ["snapshot", "started", "finished", "live"]);
  assert.deepEqual(offline, [true, false]);
  live.close();
  assert.equal(reads[1].signal.aborted, true);
});

test("failed reads retry with bounded backoff and reset after successful sync", async (t) => {
  const { start, sockets, fire, timers } = fakeBrowser(t);
  let reject = true;
  const offline = [];
  const live = start(async () => { if (reject) throw new Error("GET failed"); }, [], offline);
  for (const wait of [1000, 2000, 4000, 8000, 16000, 30000, 30000]) {
    await sockets.at(-1).onopen();
    assert.equal(offline.at(-1), true);
    assert.equal(timers.size, 1);
    fire(wait);
  }
  reject = false;
  await sockets.at(-1).onopen();
  assert.equal(offline.at(-1), false);
  sockets.at(-1).close();
  fire(1000);
  live.close();
});

test("a stalled read times out, online resumes immediately, unmount prevents retries", async (t) => {
  const { start, sockets, fire, browser } = fakeBrowser(t);
  const events = [], offline = [];
  const live = start((signal) => new Promise((resolve) => {
    signal.addEventListener("abort", () => resolve(), { once: true });
  }), events, offline);
  const first = sockets[0].onopen();
  sockets[0].emit(1);
  fire(15000);
  await first;
  browser.dispatchEvent(new Event("online"));
  assert.equal(sockets.length, 2);
  const second = sockets[1].onopen();
  browser.dispatchEvent(new Event("offline"));
  await second;
  assert.ok(sockets.every((s) => s.closed));
  live.close();
  browser.dispatchEvent(new Event("online"));
  assert.equal(sockets.length, 2);
  assert.deepEqual(events, []);
  assert.deepEqual(offline, [true, true]);
});

test("HTTP snapshot works even if a proxy blocks the initial socket", async (t) => {
  const { start, sockets, fire } = fakeBrowser(t);
  const reads = [];
  const live = start(async (signal) => { reads.push(signal); }, [], []);
  sockets[0].close();
  fire(1000);
  assert.equal(reads.length, 1);
  fire(1000);
  await sockets[1].onopen();
  assert.equal(reads[0].aborted, true);
  assert.equal(reads.length, 2);
  live.close();
});

test("the inbox includes execution failures and excludes archived verification failures", () => {
  for (const status of ["planned", "failed", "awaiting_merge"]) {
    assert.ok(needsAttention({ status, verify_exit_code: null }));
  }
  for (const status of ["discarded", "cancelled", "merged", "running"]) {
    assert.equal(needsAttention({ status, verify_exit_code: 7 }), false);
  }
});

test("a zero exit code only approves the commit that was actually verified", () => {
  const run = { id: "run", status: "awaiting_merge", verify_command: "test", verify_exit_code: 0 };
  const diff = { run_id: "run", head_sha: "current", base_sha: "base" };
  assert.equal(verificationState(run), "stale");
  assert.match(mergeBlockReason(run, diff), /重新验收/);
  run.verify_commit_sha = "old";
  assert.equal(verificationState(run, diff), "stale");
  assert.match(mergeBlockReason(run, diff), /重新验收/);
  run.verify_commit_sha = "current";
  assert.equal(verificationState(run, diff), "verified");
  assert.equal(mergeBlockReason(run, diff), "");
  assert.match(mergeBlockReason(run, { ...diff, dirty_status: "M file" }), /未提交/);
  assert.match(mergeBlockReason(run, { ...diff, run_id: "another" }), /Diff/);
});
