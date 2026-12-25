window.AiMateProjectRecords = (() => {
  const standalone = ":standalone";
  const unavailable = ":unavailable";
  let enabled = false;
  const label = id => id ? groupPath(id) || "Project unavailable" : (enabled ? "Standalone" : "Workspace");

  function configure(available) {
    enabled = available && window.AiMateFeatures?.projectRecords !== false;
    for (const id of ["todoProject", "todoProjectFilter", "diaryProjectFilter"]) {
      document.getElementById(id).hidden = !enabled;
    }
  }

  function filter(select, project) {
    groupOptions(select, "All projects");
    select.add(new Option("Standalone", standalone), 1);
    select.add(new Option("Project unavailable", unavailable));
    select.value = enabled ? project || "" : "";
  }

  function includes(select, id) {
    const value = select.value;
    if (!enabled || !value) return true;
    if (value === standalone) return !id;
    if (value === unavailable) return Boolean(id && !groupPath(id));
    return id === value;
  }

  function editor(select, id) {
    groupOptions(select, label(null));
    if (id && !groupPath(id)) select.add(new Option("Project unavailable", id));
    select.value = id || "";
  }

  return {configure, enabled: () => enabled, label, filter, includes, editor};
})();
