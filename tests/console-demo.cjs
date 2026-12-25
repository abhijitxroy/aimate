const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");

function demo() {
  let requests = 0;
  const window = { fetch: () => { requests++; throw new Error("Network is disabled"); } };
  vm.runInNewContext(fs.readFileSync("pages/console/demo.js", "utf8"), {
    window, URL, Response, crypto: webcrypto, console,
    location: { href: "https://example.github.io/aimate/", origin: "https://example.github.io" },
  });
  return { window, requests: () => requests };
}

test("the starting conversation is available and task changes are session-only", async () => {
  const { window } = demo();
  const state = await (await window.fetch("/api/state")).json();
  assert.equal(state.groups.length, 3);
  assert.ok(state.conversations.some(item => item.id === window.AiMateBrowserDemo.initialConversation));
  const result = await window.fetch("/api/chat", { method: "POST", body: JSON.stringify({
    conversation: window.AiMateBrowserDemo.initialConversation,
    question: "Add verify the demo to my To-do list",
  }) });
  assert.equal(result.headers.get("Content-Type"), "text/event-stream");
  assert.match(await result.text(), /Added the To-do item/);
  const tasks = await (await window.fetch("/api/todos")).json();
  assert.ok(tasks.tasks.some(task => task.title === "verify the demo"));
  const fresh = await (await demo().window.fetch("/api/todos")).json();
  assert.equal(fresh.tasks.length, 1);
});

test("the demo rejects live network, credentials and external writes", async () => {
  const { window, requests } = demo();
  for (const path of ["https://example.com/", "/api/settings", "/api/connections/ai/test",
    "/api/chatgpt/start", "/api/actions/sample/confirm"]) {
    const result = await window.fetch(path, { method: "POST", body: "{}" });
    assert.equal(result.status, 503);
  }
  assert.equal(requests(), 0);
});
