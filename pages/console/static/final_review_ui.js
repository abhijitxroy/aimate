/* Optional workspace-owned panel. Keys never enter the DOM. */
(() => {
  const host = document.querySelector("#settings-ai");
  if (!host) return;
  const section = document.createElement("details");
  section.id = "finalReviewSettings"; section.hidden = true;
  const summary = document.createElement("summary");
  summary.textContent = "Final Review panel";
  const note = document.createElement("p"); note.className = "hint";
  const list = document.createElement("div"); list.className = "knowledge-cards";
  const leadLabel = document.createElement("label"); leadLabel.textContent = "Lead model";
  const lead = document.createElement("select"); lead.id = "finalReviewLead"; leadLabel.append(lead);
  function input(label, id, placeholder = "") {
    const wrapper = document.createElement("label"); wrapper.textContent = label;
    const field = document.createElement("input"); field.id = id; field.maxLength = 200; field.placeholder = placeholder;
    wrapper.append(field); return {wrapper, field};
  }
  const {wrapper:nameLabel,field:name} = input("Profile name","finalReviewName","e.g. Organization · Opus");
  name.maxLength = 80;
  const modelLabel=document.createElement("label");modelLabel.textContent="Model";
  const model=document.createElement("select");model.id="finalReviewModel";modelLabel.append(model);
  const scopeLabel = document.createElement("label"); scopeLabel.textContent = "Allowed data";
  const scope = document.createElement("select"); scope.id = "finalReviewScope";
  for (const [value,title] of [["organization","Organization · Organization"],["non-organization","Non-Organization only"]]) {
    const option=document.createElement("option");option.value=value;option.textContent=title;scope.append(option);
  }
  scopeLabel.append(scope);
  const status=document.createElement("p");status.id="finalReviewStatus";status.className="hint";status.setAttribute("role","status");
  function button(text, handler) {
    const node=document.createElement("button");node.type="button";node.textContent=text;
    node.onclick=async()=>{
      node.disabled=true;status.textContent="";
      try {await handler();} catch(error) {status.textContent=error.message;}
      finally {node.disabled=false;}
    };
    return node;
  }
  const buttons=document.createElement("div");buttons.className="knowledge-actions";
  buttons.append(button("Save current connection as profile",async()=>{
    if(dirtyConnections.has("ai")) throw new Error("Save the AI connection first; profiles use saved credentials.");
    await api("/api/settings/final-review/profiles",{method:"POST",body:JSON.stringify({
      name:name.value,scope:scope.value,model:model.value})});
    name.value="";await refresh();
  }),button("Save panel",async()=>{
    const reviewers=[...list.querySelectorAll("input:checked")].map(node=>node.value);
    const models=Object.fromEntries([...list.querySelectorAll("select[data-reviewer]")]
      .filter(input=>input.value!==input.dataset.recommended)
      .map(input=>[input.dataset.reviewer,input.value]));
    await api("/api/settings/final-review",{method:"PUT",body:JSON.stringify({reviewers,lead:lead.value,models})});
    status.textContent="Saved for your workspace. Final Review will reuse this panel until you change it.";
  }));
  section.append(summary,note,list,leadLabel,nameLabel,modelLabel,scopeLabel,buttons,status);host.append(section);
  // This nested panel owns its inputs; they are not unsaved AI connection edits.
  for(const type of ["input","change"])section.addEventListener(type,event=>event.stopPropagation());
  let generation=0,session="",modelProvider="";
  const style=document.querySelector("#analysisStyle");
  const edit=document.createElement("button");
  edit.type="button";edit.id="editFinalReview";edit.hidden=true;
  edit.title="Edit Final Review models";edit.setAttribute("aria-label",edit.title);
  edit.innerHTML='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 6 4 4M4 20l4.5-1 12-12a2.8 2.8 0 0 0-4-4l-12 12L4 20Z"/></svg>';
  style.after(edit);
  let panelSelected = false;
  function syncEdit() {
    const selected = style.value === "final-review";
    edit.hidden=demo || pagesPreview || !selected;
    edit.disabled=style.disabled;
    syncModelPicker();
    if (panelSelected !== selected) {
      panelSelected = selected;
      renderModelSelection();
    }
  }
  style.addEventListener("change",syncEdit);
  new MutationObserver(syncEdit).observe(style,{childList:true,attributes:true,attributeFilter:["disabled"]});
  edit.onclick=()=>{
    activeSettings="ai";
    openSettings();
    section.hidden=false;
    section.open=true;
    summary.focus({preventScroll:true});
    section.scrollIntoView({block:"nearest"});
    void refresh().catch(error=>{status.textContent=error.message;});
  };
  async function refresh() {
    const request=++generation,expected=csrf,data=await api("/api/settings/final-review");
    if(request!==generation || expected!==csrf)return;
    section.hidden=false;note.textContent=data.notice;list.replaceChildren();lead.replaceChildren();
    const selected=data.selection?.reviewers || [];
    for(const profile of data.profiles) {
      const row=document.createElement("div");row.className="knowledge-card";
      const label=document.createElement("label");label.className="check";
      const check=document.createElement("input");check.type="checkbox";check.value=profile.id;
      check.disabled=!profile.ready;check.checked=selected.includes(profile.id);
      label.append(check,document.createTextNode(profile.automatic ? profile.name :
        `${profile.name} · ${shortModelName(profile.model)}`));
      const info=document.createElement("small");info.className=profile.ready ? "hint success" : "hint";
      info.textContent=profile.automatic ? "Organization · Access checked on use" :
        `${profile.scope==="organization" ? "Organization" : "Non-Organization"} · ${profile.ready ? "Access checked" : "Not checked"}`;
      if(profile.checked)info.title="Last checked: "+new Date(profile.checked*1000).toLocaleString();
      if(profile.message)info.title=profile.message;
      const actions=document.createElement("div");actions.className="knowledge-actions";
      if(profile.automatic) {
        const picker=document.createElement("select");
        picker.setAttribute("aria-label",`${profile.name} reviewer model`);
        picker.dataset.reviewer=profile.id;picker.dataset.recommended=profile.recommended_model;
        for(const id of profile.models) {
          const option=document.createElement("option");option.value=id;
          option.textContent=`${shortModelName(id)} · ${id}${id===profile.recommended_model ? " (recommended)" : ""}`;
          picker.append(option);
        }
        picker.value=profile.model;
        if(!picker.value)picker.value=profile.recommended_model;
        actions.append(picker);
      } else actions.append(button("Check access",async()=>{
        await api(`/api/settings/final-review/profiles/${profile.id}/test`,{method:"POST"});
        await refresh();status.textContent="The model answered. Access checked.";
      }),button("Remove profile",async()=>{
        await api(`/api/settings/final-review/profiles/${profile.id}`,{method:"DELETE"});await refresh();
      }));
      if (!profile.automatic && autoFallback) {
        const toggle = button(profile.auto_fallback ? "Remove from Auto fallback" : "Allow Auto fallback", async () => {
          await api(`/api/settings/final-review/profiles/${profile.id}/auto`, {method:"PUT",
            body:JSON.stringify({enabled:!profile.auto_fallback})});
          await refreshState();
          await refresh();
        });
        toggle.disabled = !profile.ready && !profile.auto_fallback;
        actions.append(toggle);
      }
      row.append(label,info,actions);list.append(row);
      if(profile.ready) {
        const option=document.createElement("option");option.value=profile.id;option.textContent=profile.name;lead.append(option);
      }
    }
    const suggested=data.profiles.find(profile=>profile.ready && profile.suggested_lead)?.id;
    if(data.selection?.lead || suggested)lead.value=data.selection?.lead || suggested;
    const previous=modelProvider===config.ai?.provider ? model.value : config.ai?.model;
    modelProvider=config.ai?.provider;model.replaceChildren();
    const configured=[config.ai?.model,config.ai?.analysis_model].filter(Boolean);
    const available=[...(data.models || []),...(config.ai?.provider==="bedrock" ? bedrockCatalog : [])];
    const catalog=config.ai?.provider==="bedrock" ? window.AiMateLatestModels?.choose(available,{
      region:config.ai.region,endpoint:config.ai.bedrock_endpoint,preferred:configured}) || available : available;
    const identities=new Set();
    for(const id of new Set([...configured,...catalog.map(row=>row.id)])) {
      const identity=id.replace(/^(us|global)\./,"");
      if(identities.has(identity))continue;identities.add(identity);
      const option=document.createElement("option");option.value=id;option.textContent=shortModelName(id);option.title=id;
      model.append(option);
    }
    if([...model.options].some(option=>option.value===previous))model.value=previous;
  }
  section.addEventListener("toggle",()=>{if(section.open)void refresh().catch(error=>{status.textContent=error.message;});});
  document.addEventListener("aimate:state",()=>{
    if(session!==csrf) {
      session=csrf;generation++;list.replaceChildren();lead.replaceChildren();name.value="";model.value="";
      status.textContent="";section.open=false;section.hidden=true;
    }
    if(!demo && !pagesPreview)void refresh().catch(()=>{section.hidden=true;});
  });
  queueMicrotask(()=>{
    if(!demo && !pagesPreview && config.ai && !document.querySelector("#workspace").hidden)
      void refresh().catch(()=>{section.hidden=true;});
  });
  const reviewerDetails = new WeakMap();
  function placeDetails(body, details) {
    const conclusion = Array.from(body.children).find(node =>
      node.matches(".answer-conclusion") || (node.matches("h3") && node.textContent === "Conclusion"));
    if (conclusion) conclusion.before(details);
    else body.after(details);
  }
  window.AiMateFinalReview=Object.freeze({renderEvidence(body){
    const title = body.firstElementChild;
    const review = title?.matches("h2") && title.textContent === "Final PR review";
    body.classList.toggle("final-review-answer", Boolean(review));
    if (!review) return;
    const code = title.nextElementSibling;
    const workflow = code?.nextElementSibling;
    if (code?.querySelector("strong")?.textContent === "Code assessment" &&
        workflow?.querySelector("strong")?.textContent === "PR workflow") {
      const decision = document.createElement("section");
      decision.className = "final-review-decision";
      decision.setAttribute("aria-label", "Review decision");
      const prechecks = workflow.nextElementSibling;
      title.after(decision);
      decision.append(code, workflow);
      if (prechecks?.querySelector("strong")?.textContent === "Prechecks") decision.append(prechecks);
    }
    const heading = Array.from(body.children).find(node => node.matches("h3") && node.textContent === "Findings");
    for (let node = heading?.nextElementSibling; node && node.tagName !== "H3";) {
      const next = node.nextElementSibling;
      if (node.matches("h4")) node.classList.add("final-review-finding");
      if (node.tagName === "BLOCKQUOTE") {
        const disclosure = document.createElement("details");
        disclosure.className = "final-review-source";
        const label = document.createElement("summary");
        label.textContent = "Source excerpt";
        node.replaceWith(disclosure);
        disclosure.append(label, node);
      }
      node = next;
    }
    const details = reviewerDetails.get(body);
    if (details) placeDetails(body, details);
  }, render(message,data){
    if(!data || !Array.isArray(data.reviewers) || !data.reviewers.length || reviewerDetails.has(message.body))return;
    const details=document.createElement("details");details.className="final-review-reports";
    const complete = data.reviewers.filter(result => result.report && !result.error).length;
    const title=document.createElement("summary");title.textContent=`Independent reviewers · ${complete}/${data.reviewers.length} complete`;
    details.append(title);
    if(data.comparison && Array.isArray(data.comparison.entries)) {
      const audit=document.createElement("details");
      const heading=document.createElement("summary");heading.textContent="Lead comparison · finding provenance";
      const body=document.createElement("div");body.className="message-body";
      const note=document.createElement("p");note.className="hint";note.textContent=data.comparison.note;
      const table=document.createElement("table"),head=document.createElement("thead"),labels=document.createElement("tr");
      for(const text of ["Finding","Independent assessments","Lead comparison"]) {
        const cell=document.createElement("th");cell.textContent=text;labels.append(cell);
      }
      head.append(labels);table.append(head);
      const rows=document.createElement("tbody");
      const statuses={retained:"Same cited claim retained",location_only:"Same location; claims may differ",
        omitted:"Not retained; not disproven",unresolved:"Unresolved; lead incomplete",lead_only:"Added by lead"};
      for(const entry of data.comparison.entries) {
        const row=document.createElement("tr");row.dataset.comparisonStatus=entry.status;
        const values=[`${entry.path}:${entry.line} — ${entry.claim}`,
          (entry.reviewers || []).map(value=>`${value.name} · ${value.severity}`).join("; ") || "None",
          (statuses[entry.status] || "Unresolved")+
            (entry.lead_severity ? ` · ${entry.lead_severity}` : "")+
            (entry.severity_disagreement ? " · Severity differs" : "")];
        for(const value of values) {const cell=document.createElement("td");cell.textContent=value;row.append(cell);}
        if(entry.evaluator_note) {
          const explanation=document.createElement("p");
          explanation.textContent=entry.evaluator_note;
          row.lastElementChild.append(explanation);
        }
        rows.append(row);
      }
      table.append(rows);body.append(note,table);
      for(const reviewer of data.comparison.incomplete_reviewers || []) {
        const gap=document.createElement("p");gap.className="hint";
        gap.textContent=reviewer.batch_count
          ? `${reviewer.name}: ${reviewer.completed_batches}/${reviewer.batch_count} source batches completed.`
          : `${reviewer.name}: no completed independent report.`;
        body.append(gap);
      }
      audit.append(heading,body);details.append(audit);
    }
    for(const result of data.reviewers) {
      const child=document.createElement("details");
      const heading=document.createElement("summary");
      const count = result.report?.findings?.length || 0;
      const coverage = result.error ? (result.report ? "Partial" : "Incomplete") : result.report ? "Complete" : "Incomplete";
      heading.textContent=`${result.name} · ${shortModelName(result.model)} · ${coverage}`;
      if (result.report) heading.textContent += ` · ${count} ${count === 1 ? "finding" : "findings"}`;
      const body=document.createElement("div");
      const summaryText=document.createElement("p");summaryText.textContent=result.report?.summary || result.error || "Incomplete";
      body.append(summaryText);
      for(const finding of result.report?.findings || []) {
        const entry=document.createElement("p");
        const confidence = {low:"Low",medium:"Medium",high:"High"}[finding.confidence];
        entry.textContent=`${finding.severity}${confidence ? ` · ${confidence} confidence` : ""} · ${finding.path}:${finding.line} — ${finding.claim} ${finding.scenario}`;
        body.append(entry);
      }
      for(const gap of result.report?.gaps || []) {
        const entry=document.createElement("p");entry.className="hint";entry.textContent=typeof gap === "string" ? gap : gap.text;body.append(entry);
      }
      child.append(heading,body);details.append(child);
    }
    reviewerDetails.set(message.body, details);
    placeDetails(message.body, details);
  }});
})();
