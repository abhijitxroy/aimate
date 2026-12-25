/* A browser-only fixture for the AiMate console. Workspace records reset on reload. */
(() => {
  "use strict";
  const destination = window.AiMateDeployment?.appUrl;
  if (destination) {
    try {
      const url = new URL(destination);
      if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash ||
          url.origin === location.origin) throw new Error("Use a separate HTTPS app URL.");
      location.replace(url.href);
      return;
    } catch (error) {
      console.error("AiMate app URL is invalid:", error.message);
    }
  }

  const now = () => Date.now() / 1000;
  const create = fields => ({...fields, id: crypto.randomUUID(), created: now()});
  const map = entries => new Map(entries.map(item => [item.id, item]));
  const initialConversation = "sample-follow-up";
  window.AiMateBrowserDemo = Object.freeze({initialConversation});
  const groups = map([
    {id: "sample-engineering", name: "Engineering", parent: null, kind: "project"},
    {id: "sample-release", name: "Release Planning", parent: null, kind: "project"},
    {id: "sample-knowledge", name: "Knowledge Lab", parent: null, kind: "project"},
  ]);
  let turnId = 0;
  const turn = (question, answer) => ({id: ++turnId, created: now(), messages: [
    {role: "user", content: question}, {role: "assistant", content: answer},
  ]});
  const chat = fields => create({title: "New conversation", group_id: null, pinned: false,
    archived: false, private: false, turns: [], actions: [], ...fields});
  const conversations = map([
    {...chat({title: "Create a follow-up task", icon: "📋", turns: [
      turn("Add release review to my To-do list", "Added the To-do item to your workspace."),
    ]}), id: initialConversation},
    chat({title: "Review the build summary", turns: [
      turn("Why did the sample build fail?", "Sample Jenkins build #42 failed during checkout testing. The test client rejected an `app` argument after a dependency upgrade. Related evidence is tracked under DEMO-123 and sample PR #7."),
    ]}),
    chat({title: "Explore the sample repository", group_id: "sample-engineering", turns: [
      turn("Explain the sample repository architecture", "The fictional Sample Service exposes `POST /orders` and `GET /health`. Jenkins runs install, test, and package stages."),
    ]}),
  ]);
  const tasks = map([create({title: "Release review", completed: false, priority: "P1"})]);
  const records = map([create({key: "Release review", value: "Review the sample build summary and record follow-up tasks.", group_id: "sample-release"})]);
  const recycle = new Map();
  const config = {
    allow_writes: false,
    ai: {provider: "bedrock", model: "", analysis_model: "", region: "us-east-2"},
    github: {repos: ["demo/sample-service"]}, jira: {projects: ["DEMO"], access: "scoped", token_configured: true},
    jenkins: {jobs: ["demo/build"], access: "scoped", token_configured: true},
  };
  const checks = Object.fromEntries(["ai", "github", "jira", "jenkins"].map(service =>
    [service, {status: "passed", checked_at: now(), message: "Sample connection"}]));
  const json = (body, status = 200) => Response.json(body, {status});
  const unavailable = () => json({detail: "This control requires the local AiMate app."}, 503);
  const missing = () => json({detail: "Sample workspace item not found."}, 404);
  const totals = {requests: 0, input_tokens: 0, output_tokens: 0, cache_read_input_tokens: 0,
    cache_creation_input_tokens: 0, estimated_usd: 0, unpriced_requests: 0};

  function collection(store, id, method, data, createItem, listing) {
    if (!id) {
      if (method === "GET") return json({[listing]: [...store.values()]});
      if (method === "POST") {
        const item = createItem(data);
        store.set(item.id, item);
        return json(item);
      }
      return unavailable();
    }
    const item = store.get(id);
    if (!item) return missing();
    if (method === "GET") return json(item);
    if (method === "PATCH") {
      const {id: _, ...fields} = data;
      Object.assign(item, fields);
      return json(item);
    }
    if (method === "DELETE") {
      store.delete(id);
      if (store === conversations) recycle.set(id, item);
      return json({deleted: true});
    }
    return unavailable();
  }

  function answerQuestion(data) {
    const item = conversations.get(data.conversation);
    if (!item) return missing();
    const question = typeof data.question === "string" ? data.question.trim() : "";
    if (!question || question.length > 30000) return json({detail: "Enter a sample question of up to 30,000 characters."}, 400);
    const task = question.match(/^(?:add|create)\s+(?:(?:a\s+)?(?:to-do|todo|task)\s+|)(.+?)(?:\s+to (?:my |the )?to-do(?: list)?)?$/i);
    let answer;
    if (task && /\b(?:to-do|todo|task)\b/i.test(question)) {
      const item = create({title: task[1].trim(), completed: false, priority: "P2"});
      tasks.set(item.id, item);
      answer = "Added the To-do item to your workspace.";
    } else if (/\b(build|jenkins|checkout|failure)\b/i.test(question)) {
      answer = "Sample Jenkins build #42 failed during checkout testing. The test client rejected an `app` argument after a dependency upgrade. DEMO-123 and sample PR #7 record the related evidence.";
    } else if (/\b(repo(?:sitory)?|architecture|service|pull request)\b/i.test(question)) {
      answer = "The fictional Sample Service exposes `POST /orders` and `GET /health`. Jenkins runs install, test, and package stages. Sample PR #7 upgrades the HTTP client.";
    } else if (/\b(jira|ticket|issue|demo-123)\b/i.test(question)) {
      answer = "Sample issue DEMO-123 tracks a checkout test failure after the HTTP client upgrade. Its status is In Progress.";
    } else {
      answer = "Try asking why the sample build failed, how the sample repository works, or to add a To-do. This demo uses scripted replies.";
    }
    const saved = turn(question, answer);
    item.turns.push(saved);
    if (item.title === "New conversation") item.title = question.slice(0, 76);
    const events = [{event: "text", delta: answer}, {event: "done"}];
    return new Response(events.map(event => `data: ${JSON.stringify(event)}\n\n`).join(""),
      {headers: {"Content-Type": "text/event-stream"}});
  }

  window.fetch = async (input, options = {}) => {
    const url = new URL(typeof input === "string" ? input : input.url, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith("/api/")) return unavailable();
    const method = String(options.method || "GET").toUpperCase();
    let data = {};
    try { data = options.body ? JSON.parse(options.body) : {}; }
    catch { return json({detail: "Invalid sample request."}, 400); }
    if (!data || typeof data !== "object" || Array.isArray(data)) return json({detail: "Invalid sample request."}, 400);
    const path = url.pathname;
    if (path === "/api/mode") return json({demo: true, hosted: true, environment: "preview", otp_enabled: false});
    if (path === "/api/state") return json({csrf: "pages-demo", config, demo: true,
      access: {role: "reviewer", configure: false, configure_connections: false, write: false, manage_records: true,
        audit: false, system_monitor: true},
      connection_checks: checks, connection_defaults: {},
      conversations: [...conversations.values()].filter(item => !item.private), groups: [...groups.values()],
      chat_recycle: true, project_records: true, performance: false, office_previews: false,
      workspace: {id: "public-demo", preference_key: "public-demo", welcome_pending: false},
    });
    if (path === "/api/logout" || path === "/api/demo/login") return json({csrf: "pages-demo"});
    if (path === "/api/chat" && method === "POST") return answerQuestion(data);
    if (path === "/api/system-monitor") return json({cpu: 12, threads: 8,
      ram: {used: 4.2e9, total: 16e9, available: 11.8e9, percent: 26},
      drives: [{name: "Sample drive", type: "NVMe", used: 160e9, total: 500e9, free: 340e9, percent: 32}],
      gpus: [{name: "Sample GPU", percent: 2}], wifi: {connected: true}, app: {cpu: 0.4, ram: 160e6, gpu: 0},
    });
    if (path === "/api/favorites") return json({entries: [], more: false});
    if (path === "/api/conversations/recycle") return json({entries: [...recycle.values()].map(item =>
      ({id: item.id, title: item.title, kind: "conversation", expires: now() + 86400}))});
    const restore = path.match(/^\/api\/conversations\/([^/]+)\/restore$/);
    if (restore && method === "POST") {
      const item = recycle.get(restore[1]);
      if (!item) return missing();
      conversations.set(item.id, item);
      recycle.delete(item.id);
      return json({restored: true});
    }
    const match = path.match(/^\/api\/(conversations|groups|knowledge|todos)(?:\/([^/]+))?$/);
    if (match) {
      const [, type, id] = match;
      const stores = {conversations, groups, knowledge: records, todos: tasks};
      const listings = {knowledge: "records", todos: "tasks"};
      const createItem = type === "conversations" ? chat : type === "todos"
        ? fields => create({completed: false, priority: "P2", ...fields}) : create;
      return collection(stores[type], id, method, data, createItem, listings[type] || type);
    }
    if (path === "/api/history/search") {
      const query = (url.searchParams.get("q") || "").toLowerCase();
      return json({results: [...conversations.values()].filter(item => !item.private && item.title.toLowerCase().includes(query))
        .map(item => ({...item, snippet: "Sample conversation", area: "Demo"})), more: false});
    }
    if (path === "/api/usage") return json({days: Number(url.searchParams.get("days")) || 30, totals,
      models: [], daily: [], rates: [], calls: [], bill_comparisons: [],
      monthly: {month: new Date().toISOString().slice(0, 7), estimated_usd: 0, unpriced_requests: 0,
        budget: {monthly_usd: 0, mode: "warn"}, exceeded: false}, coverage: "Sample workspace. No model charges.",
    });
    if (path === "/api/bedrock/models") return json({presets: [], models: []});
    if (path === "/api/chatgpt/models") return json({models: []});
    return unavailable();
  };
})();
