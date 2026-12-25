/* Optional, local-only message navigation. Uses the existing Favorites permission gate. */
(() => {
function installMessageNavigation() {
  "use strict";
  const box=document.querySelector("#messages"), main=box?.closest("main");
  const composer=main?.querySelector(".composer-wrap");
  const enabled=()=>window.AiMateFeatures?.messageNavigation!==false;
  if (!composer || !enabled() || main.querySelector(".message-rail")) return;
  const rail=document.createElement("nav");rail.className="message-rail";rail.hidden=true;
  rail.setAttribute("aria-label","Message navigation");
  const preview=document.createElement("section");preview.className="message-rail-preview";preview.hidden=true;
  preview.setAttribute("aria-label","Message preview");
  const heading=document.createElement("div"), title=document.createElement("strong");
  const pin=document.createElement("button");pin.type="button";pin.className="message-rail-bookmark";
  pin.innerHTML='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3h12v18l-6-4-6 4Z"/></svg>';
  heading.append(title,pin);
  const text=document.createElement("p");preview.append(heading,text);main.append(rail,preview);
  let roots=[], markers=[], active=null, frame=0, timer=0;
  const valid=root=>root?.isConnected && root.parentElement===box;
  const isPinned=root=>root.querySelector("[data-message-favorite]")?.dataset.pinned==="true";
  const scrollBehavior=()=>matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
  function jump(root) {
    box.scrollTo({top:box.scrollTop+root.getBoundingClientRect().top-box.getBoundingClientRect().top-12,
      behavior:scrollBehavior()});
  }
  const quick=document.createElement("nav");
  quick.id="messageQuickNavigation";
  quick.className="message-quick-navigation";
  quick.setAttribute("aria-label","Quick message navigation");
  quick.hidden=true;
  function iconButton(label,path) {
    const button=document.createElement("button");
    button.type="button";button.title=label;button.setAttribute("aria-label",label);
    button.innerHTML=`<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
    return button;
  }
  const topButton=iconButton("Jump to top","M5 4h14M6 14l6-6 6 6m-6-6v12");
  const bottomButton=iconButton("Jump to bottom","M5 20h14M6 10l6 6 6-6m-6 6V4");
  const bookmarks=iconButton("Pinned messages in this chat","M6 3h12v18l-6-4-6 4Z");
  bookmarks.className="quick-bookmarks";
  topButton.disabled=bottomButton.disabled=bookmarks.disabled=true;
  const pinnedList=document.createElement("section");
  pinnedList.id="currentChatPinnedMessages";
  pinnedList.className="message-quick-pins";
  pinnedList.setAttribute("aria-label","Pinned messages in this chat");
  pinnedList.hidden=true;
  bookmarks.setAttribute("aria-controls",pinnedList.id);
  bookmarks.setAttribute("aria-expanded","false");
  quick.append(bookmarks,topButton,bottomButton,pinnedList);
  composer.append(quick);
  let currentPins=[], shownPins=[];
  function closePins(returnFocus=false) {
    if (pinnedList.hidden) return;
    pinnedList.hidden=true;bookmarks.setAttribute("aria-expanded","false");
    if (returnFocus) [bookmarks,topButton,bottomButton].find(button=>!button.disabled)?.focus({preventScroll:true});
    pinnedList.replaceChildren();shownPins=[];
  }
  function updatePins() {
    const next=currentPins;
    if (pinnedList.childElementCount && next.length===shownPins.length &&
        next.every((root,index)=>root===shownPins[index])) return;
    if (pinnedList.contains(document.activeElement)) bookmarks.focus({preventScroll:true});
    pinnedList.replaceChildren();
    shownPins=next;
    for (const root of next) {
      const button=document.createElement("button");
      button.type="button";
      const author=document.createElement("strong");
      author.textContent=root.classList.contains("user") ? "You" : "AiMate";
      const excerpt=document.createElement("span");
      const content=root.querySelector(".body")?.textContent.trim().replace(/\s+/g," ") || "Message";
      excerpt.textContent=content.length>140 ? content.slice(0,139)+"…" : content;
      button.append(author,excerpt);
      button.onclick=()=>{
        if (!valid(root) || !isPinned(root)) return;
        closePins(true);
        root.tabIndex=-1;
        root.focus({preventScroll:true});
        jump(root);
      };
      pinnedList.append(button);
    }
  }
  bookmarks.onclick=()=>{
    if (!pinnedList.hidden) {closePins();return;}
    pinnedList.hidden=false;bookmarks.setAttribute("aria-expanded","true");updatePins();
  };
  topButton.onclick=()=>{closePins();box.scrollTo({top:0,behavior:scrollBehavior()});};
  bottomButton.onclick=()=>{closePins();box.scrollTo({top:box.scrollHeight,behavior:scrollBehavior()});};
  function close() {
    clearTimeout(timer);active=null;preview.hidden=true;
    for (const marker of markers) {
      marker.style.removeProperty("--rail-marker-width");
      marker.style.removeProperty("--rail-marker-opacity");
    }
  }
  function highlight(marker) {
    const center=markers.indexOf(marker), widths=[28,20,14,9,6];
    markers.forEach((node,index)=>{
      const distance=Math.abs(index-center);
      node.style.setProperty("--rail-marker-width",(widths[distance] || 4)+"px");
      node.style.setProperty("--rail-marker-opacity",String(distance<5 ? .9-distance*.1 : .45));
    });
  }
  function updatePreview() {
    if (!valid(active)) {close();return;}
    title.textContent=active.classList.contains("user") ? "You" : "AiMate";
    const content=active.querySelector(".body")?.innerText?.trim() || "No content yet";
    text.textContent=content.length>440 ? content.slice(0,437)+"…" : content;
    const favorite=active.querySelector("[data-message-favorite]");
    const pinned=favorite?.dataset.pinned==="true";
    pin.disabled=!favorite || favorite.disabled;
    pin.setAttribute("aria-pressed",String(pinned));
    pin.setAttribute("aria-label",pinned ? "Manage pinned message in Favorites" : "Pin message");
    pin.title=favorite?.title || "Pin message";
    if(pinned) pin.setAttribute("aria-haspopup","dialog");
    else pin.removeAttribute("aria-haspopup");
  }
  function show(root,marker) {
    if (!valid(root) || !enabled()) return;
    clearTimeout(timer);active=root;preview.hidden=false;updatePreview();highlight(marker);
    const mark=marker.getBoundingClientRect(), region=main.getBoundingClientRect();
    const width=Math.min(300,Math.max(180,region.width-45));
    preview.style.width=width+"px";
    preview.style.left=Math.max(6,Math.min(mark.right+10,innerWidth-width-10))+"px";
    preview.style.top=Math.max(8,Math.min(mark.top-14,innerHeight-preview.offsetHeight-12))+"px";
  }
  function leave() {clearTimeout(timer);timer=setTimeout(close,140);}
  pin.onclick=()=>{
    if (!valid(active)) {close();return;}
    active.querySelector("[data-message-favorite]")?.click();
  };
  preview.onpointerenter=()=>clearTimeout(timer);preview.onpointerleave=leave;
  function schedule() {if (!frame) frame=requestAnimationFrame(refresh);}
  function refresh() {
    frame=0;
    if (!enabled()) {rail.hidden=true;quick.hidden=true;close();closePins();return;}
    const next=[...box.children].filter(node=>node.matches("article.message"));
    if (next.length!==roots.length || next.some((node,index)=>node!==roots[index])) {
      if (roots.length && !roots.some(valid)) closePins();
      close();roots=next;rail.replaceChildren();markers=[];
      roots.forEach((root,index)=>{
        const marker=document.createElement("button");marker.type="button";
        marker.setAttribute("aria-label",`${root.classList.contains("user") ? "Your message" : "AiMate reply"} ${index+1}`);
        marker.dataset.messageMarker=String(index);
        marker.onpointerenter=()=>show(root,marker);marker.onpointerleave=leave;
        marker.onfocus=()=>show(root,marker);
        marker.onclick=()=>{
          if (!valid(root)) return;
          jump(root);
          close();
        };
        marker.onkeydown=event=>{
          if (!["ArrowUp","ArrowDown","Home","End"].includes(event.key)) return;
          event.preventDefault();
          const target=event.key==="Home" ? 0 : event.key==="End" ? markers.length-1 :
            Math.max(0,Math.min(markers.length-1,index+(event.key==="ArrowUp" ? -1 : 1)));
          markers[target]?.focus();
        };
        rail.append(marker);markers.push(marker);
      });
    }
    quick.hidden=roots.length===0;
    const limit=Math.max(0,box.scrollHeight-box.clientHeight);
    topButton.disabled=box.scrollTop<=2;
    bottomButton.disabled=limit-box.scrollTop<=2;
    bookmarks.hidden=window.AiMateFeatures?.messageFavorites===false;
    currentPins=[];
    const bounds=box.getBoundingClientRect(), parent=main.getBoundingClientRect();
    // Keep short chats compact; dense histories compress into the available gutter.
    const height=Math.min(roots.length*10,Math.max(0,bounds.height-24));
    rail.style.top=(bounds.top-parent.top+(bounds.height-height)/2)+"px";
    rail.style.height=height+"px";
    rail.hidden=roots.length<2 || bounds.height<80;
    let nearest=0, distance=Infinity;
    roots.forEach((root,index)=>{
      const delta=Math.abs(root.getBoundingClientRect().top-bounds.top-12);
      if (delta<distance) {distance=delta;nearest=index;}
      const pinned=isPinned(root);
      markers[index].classList.toggle("pinned",pinned);
      if (pinned) currentPins.push(root);
    });
    bookmarks.disabled=bookmarks.hidden || currentPins.length===0;
    if (bookmarks.disabled) closePins(pinnedList.contains(document.activeElement));
    else if (!pinnedList.hidden) updatePins();
    markers.forEach((marker,index)=>marker.setAttribute("aria-current",String(index===nearest)));
    if (active) updatePreview();
  }
  new MutationObserver(schedule).observe(box,{childList:true,subtree:true,characterData:true,
    attributes:true,attributeFilter:["data-pinned","disabled"]});
  new ResizeObserver(schedule).observe(box);
  box.addEventListener("scroll",schedule,{passive:true});
  box.addEventListener("load",schedule,true);
  document.addEventListener("pointerdown",event=>{
    if (!rail.contains(event.target) && !preview.contains(event.target)) close();
    if (!quick.contains(event.target)) closePins();
  });
  document.addEventListener("keydown",event=>{
    if (event.key!=="Escape") return;
    close();
    closePins(pinnedList.contains(document.activeElement));
  });
  schedule();
}
if (document.readyState==="loading") document.addEventListener("DOMContentLoaded",installMessageNavigation);
else installMessageNavigation();
})();
