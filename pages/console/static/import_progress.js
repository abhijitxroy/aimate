(() => {
  let current=null;
  const composer=document.querySelector(".composer-wrap"), cards=document.querySelector("#attachmentCards");
  const host=document.createElement("div");
  host.className="import-progress";host.hidden=true;
  host.innerHTML='<strong class="paste-import-name" hidden></strong><div class="import-progress-track" role="progressbar" aria-label="Attachment import"><span></span></div><div class="import-progress-caption"><small aria-live="polite"></small><button type="button">Cancel</button></div>';
  composer.prepend(host);
  const bar=host.querySelector('[role="progressbar"]'),label=host.querySelector("small"),cancel=host.querySelector("button");
  const filename=host.querySelector("strong");
  function changed() {window.dispatchEvent(new Event("aimate-import-state"));}
  cancel.onclick=()=>current?.abort();
  function stage(operation,name,loaded,total) {
    if(current!==operation || operation.signal.aborted) return;
    host.hidden=false;
    const fileName=filename.hidden ? "" : filename.textContent;
    const phase=fileName && name.endsWith(" "+fileName) ? name.slice(0,-fileName.length-1) : name;
    label.textContent=phase;
    const known=Number.isFinite(total) && total>0;
    host.classList.toggle("indeterminate",!known);
    if(known) {
      const percent=Math.max(0,Math.min(100,Math.round(loaded/total*100)));
      bar.setAttribute("aria-valuemin","0");bar.setAttribute("aria-valuemax","100");bar.setAttribute("aria-valuenow",String(percent));
      host.querySelector("span").style.width=percent+"%";
      if(fileName) label.textContent=`${phase} · ${percent}%`;
    } else {bar.removeAttribute("aria-valuenow");host.querySelector("span").style.width="35%";}
    bar.setAttribute("aria-valuetext",name);
  }
  window.AiMateImportProgress=Object.freeze({
    busy:()=>Boolean(current),
    begin(pasteName) {
      const operation=new AbortController();
      if(window.AiMateFeatures?.importProgress===false) return operation;
      if(pasteName && cards) {
        filename.textContent=pasteName;filename.hidden=false;
        host.classList.add("attachment-card","paste-import-card");
        cards.append(host);cards.hidden=false;
        bar.setAttribute("aria-label",`Import ${pasteName}`);
      }
      current=operation;cancel.hidden=false;host.hidden=false;changed();
      stage(operation,pasteName ? "Preparing pasted text…" : "Reading attachment…");
      return operation;
    },
    cancelPaste() {if(!filename.hidden) current?.abort();},
    onCard: operation => current===operation && !filename.hidden,
    stage,
    finish(operation) {
      if(current!==operation) return;
      current=null;host.hidden=true;
      if(!filename.hidden) {
        filename.hidden=true;filename.textContent="";
        host.classList.remove("attachment-card","paste-import-card");
        bar.setAttribute("aria-label","Attachment import");
        composer.prepend(host);cards.hidden=cards.childElementCount===0;
      }
      changed();
    }
  });
})();
