/* Conversation-bound streams; a page may navigate while another chat answers. */
window.AiMateRuns = (() => {
  const runs = new Map();
  let limit = 3;
  return {
    get: id => runs.get(id),
    size: () => runs.size,
    list: () => [...runs.values()],
    limit: () => limit,
    setLimit(value) { if (Number.isInteger(value) && value > 0) limit = value; },
    limitMessage: () => `This workspace allows ${limit} parallel replies. Wait for one to finish.`,
    start(id, run) {
      if (runs.has(id)) throw new Error("This conversation is already answering.");
      if (runs.size >= limit) throw new Error(this.limitMessage());
      runs.set(id, run);
    },
    finish(id, run) { if (runs.get(id) === run) runs.delete(id); },
    abortAll() { for (const run of runs.values()) run.controller.abort(); }
  };
})();
