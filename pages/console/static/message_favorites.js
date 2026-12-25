window.AiMateMessageFavorites=(()=>{
  const enabled=()=>window.AiMateFeatures?.messageFavorites!==false;
  const star='<path d="m12 3 2.8 5.8 6.4.9-4.6 4.5 1.1 6.3-5.7-3-5.7 3 1.1-6.3-4.6-4.5 6.4-.9Z"/>';
  const manage='<path fill="none" d="M13 5h6v6m0-6-9 9m7-1v6H5V7h6"/>';
  let opening=false;
  function update(message,role,pinned) {
    const button=message.root.querySelector("[data-message-favorite]") || message.favoriteButton;
    if(!button) return;
    button.dataset.pinned=String(Boolean(pinned));button.setAttribute("aria-pressed",String(Boolean(pinned)));
    button.disabled=false;
    button.querySelector("svg").innerHTML=pinned ? manage : star;
    button.title=pinned ? "Open in Favorites to unlock and unpin" : "Pin message";
    const messageName=role==="user" ? "your message" : "AiMate reply";
    const favoriteName=role==="user" ? "pinned message" : "pinned AiMate reply";
    button.setAttribute("aria-label",pinned ? `Open ${favoriteName} in Favorites` : `Pin ${messageName}`);
    if(pinned) button.setAttribute("aria-haspopup","dialog");
    else button.removeAttribute("aria-haspopup");
  }
  function install(message,role,heading) {
    if(!enabled()) return;
    const button=element("button","message-action message-favorite");
    button.type="button";button.dataset.messageFavorite=role;
    button.innerHTML='<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"></svg>';
    message.favoriteButton=button;heading.append(button);update(message,role,false);
    button.onclick=async()=>{
      if(button.dataset.pinned==="true") {
        await openFavorites({conversation:message.conversationId,turn:message.turnId,role});
        return;
      }
      if(privateChat || !message.turnId || chatRuns.get(message.conversationId)) {$("#activity").textContent="Pin a saved, completed message. Private chats do not save favorites.";return;}
      button.disabled=true;
      try {
        await api(`/api/conversations/${message.conversationId}/favorites/${message.turnId}/${role}`,{method:"POST",body:'{"pinned":true}'});
        update(message,role,true);$("#activity").textContent="Message pinned to Favorites.";
      } catch(error) {$("#activity").textContent=error.message;}
      finally {button.disabled=false;}
    };
  }
  function resizeFavorites(expanded) {
    const toggle = $("#favoritesViewToggle");
    const label = expanded ? "Restore favorites" : "Maximize favorites";
    $("#favoritesDialog").classList.toggle("favorites-maximized", expanded);
    toggle.setAttribute("aria-pressed", String(expanded));
    toggle.setAttribute("aria-label", label);
    toggle.title = label;
  }
  async function openFavorites(target) {
    const dialog=$("#favoritesDialog"), list=$("#favoriteMessages"), errorOutput=$("#favoritesError");
    if(!enabled() || opening || dialog.open) return;
    opening=true;
    try {
      window.AiMateRecordLocks?.lock("favorites");
      resizeFavorites(false);
      dialog.querySelector(".favorites-body").scrollTop = 0;
      list.replaceChildren();
      errorOutput.textContent="";
      const key=entry=>JSON.stringify([entry.conversation,String(entry.turn),entry.role]);
      const cards=new Map();
      function render(entry) {
        const card = element("article", "knowledge-card");
        const body = element("div", "body favorite-detail");
        const actions = element("div", "knowledge-actions");
        const show = element("button", "", "Show details");
        show.type = "button";
        body.id = `favorite-content-${entry.turn}-${entry.role}`;
        body.dataset.answerRole = entry.role;
        body.hidden = true;
        show.setAttribute("aria-controls", body.id);
        show.setAttribute("aria-expanded", "false");
        show.onclick = () => {
          const expanded = body.hidden;
          if (expanded && !body.hasChildNodes()) renderAnswer(body, entry.text);
          body.hidden = !expanded;
          show.setAttribute("aria-expanded", String(expanded));
          show.textContent = expanded ? "Hide details" : "Show details";
        };
        const open=element("button","",entry.source_available===false ? "Source unavailable" : "Open chat"),copy=element("button","","Copy"),remove=element("button","","Unpin");
        for(const button of [open,copy,remove]) button.type="button";
        open.disabled=entry.source_available===false;
        remove.dataset.favoriteRemove="";remove.disabled=window.AiMateRecordLocks?.isLocked("favorites")!==false;
        open.onclick=async()=>{
          dialog.close();await openConversation(entry.conversation);
          const message=[...$("#messages").children].find(node=>node.dataset.turnId===String(entry.turn) && node.classList.contains(entry.role));
          message?.scrollIntoView({block:"center"});message?.classList.add("history-match");
        };
        copy.onclick=async()=>{try {await copyFormatted(entry.text); showCopyFeedback(copy, true);} catch(error) {showCopyFeedback(copy, false); errorOutput.textContent=error.message;}};
        remove.onclick=async()=>{
          try {
            if(window.AiMateRecordLocks?.isLocked("favorites")!==false)throw new Error("Unlock Favorites to remove a pin.");
            await api(`/api/conversations/${entry.conversation}/favorites/${entry.turn}/${entry.role}`,{method:"POST",body:'{"pinned":false,"confirm_unpin":true}'});
            card.remove();
            const visible=[...$("#messages").children].find(node=>cid===entry.conversation &&
              node.dataset.turnId===String(entry.turn) && node.classList.contains(entry.role));
            if(visible) update({root:visible},entry.role,false);
          } catch(error) {errorOutput.textContent=error.message;}
        };
        actions.append(show, open, copy, remove);
        card.append(element("h3", "", entry.title), element("small", "hint", entry.role === "user" ? "You" : "AiMate"), actions, body);
        cards.set(key(entry),card);
        return card;
      }
      async function load(before=0) {
        const result=await api("/api/favorites?before_turn="+before);
        for(const entry of result.entries) {
          if(!cards.has(key(entry))) list.append(render(entry));
        }
        if(result.next_before_turn) {
          const more=element("button","","Show more");more.type="button";more.onclick=async()=>{
            more.disabled=true;
            try {await load(result.next_before_turn);more.remove();}
            catch(error) {errorOutput.textContent=error.message;more.disabled=false;}
          };list.append(more);
        }
      }
      await load();
      if(target) {
        const targetKey=key(target);
        let card=cards.get(targetKey);
        if(!card) {
          const nearby=await api("/api/favorites?before_turn="+(Number(target.turn)+1));
          const entry=nearby.entries.find(item=>key(item)===targetKey);
          if(entry) card=render(entry);
        }
        if(card) list.prepend(card);
        else errorOutput.textContent="This message is no longer in Favorites.";
      }
      if(!list.children.length) list.append(element("p","hint","Pin a saved message with its star icon."));
      dialog.showModal();
    } catch(error) {$("#activity").textContent=error.message;}
    finally {opening=false;}
  }
  document.addEventListener("DOMContentLoaded",()=>{
    $("#openFavorites").onclick=()=>openFavorites();
    $("#favoritesViewToggle").onclick = event => {
      resizeFavorites(event.currentTarget.getAttribute("aria-pressed") !== "true");
    };
  });
  return Object.freeze({enabled,install,update});
})();
document.addEventListener("aimate:record-lock",event=>{
  if(event.detail!=="favorites")return;
  const locked=window.AiMateRecordLocks?.isLocked("favorites")!==false;
  for(const button of document.querySelectorAll("[data-favorite-remove]"))button.disabled=locked;
});
