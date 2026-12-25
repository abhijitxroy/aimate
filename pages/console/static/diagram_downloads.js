(() => {
  if (window.AiMateFeatures?.diagramDownloads === false) return;
  const serializer = new XMLSerializer();
  const shapes = {decision:"rhombus", circle:"ellipse", database:"cylinder3", terminal:"roundRect", rounded:"rectangle", task:"rectangle"};
  const cleanLabel = text => text.replace(/<br\s*\/?\s*>/gi, "\n").replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "");

  function drawio({items, positions, routes, width, height}) {
    const xml = document.implementation.createDocument(null, "mxfile");
    function add(parent, name, attributes) {
      const node = xml.createElement(name);
      for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
      parent.append(node);
      return node;
    }
    const page = add(xml.documentElement, "diagram", {id:"aimate-flowchart", name:"AiMate flowchart"});
    const model = add(page, "mxGraphModel", {grid:1, gridSize:10, page:0, pageWidth:width, pageHeight:height});
    const cells = add(model, "root", {});
    add(cells, "mxCell", {id:0});
    add(cells, "mxCell", {id:1, parent:0});
    const idFor = id => `node-${id}`;
    for (const [id, box] of positions) {
      const item = items.get(id);
      const parent = item.parent.id;
      const origin = positions.get(parent);
      const style = item.children
        ? "container=1;collapsible=0;rounded=1;dashed=1;verticalAlign=top;align=left;spacing=10;fillColor=#edf3fa;"
        : `shape=${shapes[box.kind] || "rectangle"};rounded=${box.kind === "rounded" || box.kind === "task" ? 1 : 0};fillColor=#dceafa;`;
      const cell = add(cells, "mxCell", {id:idFor(id), parent:parent ? idFor(parent) : 1,
        vertex:1, value:cleanLabel(item.label), style:`${style}whiteSpace=wrap;html=0;strokeColor=#6687ad;fontColor=#172d46;`});
      add(cell, "mxGeometry", {as:"geometry", x:box.x - (origin?.x || 0), y:box.y - (origin?.y || 0), width:box.width, height:box.height});
    }
    for (const [index, route] of routes.entries()) {
      const anchor = (point, box) => [(point.x - box.x) / box.width, (point.y - box.y) / box.height];
      const [exitX, exitY] = anchor(route.points[0], positions.get(route.from));
      const [entryX, entryY] = anchor(route.points.at(-1), positions.get(route.to));
      // Keep waypoint coordinates in the same group as the edge.
      const ancestors = new Set();
      for (let parent = items.get(route.from).parent; parent.id; parent = parent.parent) ancestors.add(parent);
      let group = items.get(route.to).parent;
      while (group.id && !ancestors.has(group)) group = group.parent;
      const origin = positions.get(group.id);
      const style = `rounded=1;html=0;strokeColor=#6687ad;labelBackgroundColor=#ffffff;dashed=${Number(route.dashed)};` +
        `strokeWidth=${route.thick ? 2.5 : 1.5};endArrow=${route.directed ? "block" : "none"};` +
        `exitX=${exitX};exitY=${exitY};entryX=${entryX};entryY=${entryY};jumpStyle=gap;jumpSize=10;`;
      const cell = add(cells, "mxCell", {id:`edge-${index}`, value:cleanLabel(route.label || ""), parent:group.id ? idFor(group.id) : 1,
        source:idFor(route.from), target:idFor(route.to), edge:1, style});
      const geometry = add(cell, "mxGeometry", {as:"geometry", relative:1});
      const points = add(geometry, "Array", {as:"points"});
      for (const point of route.points.slice(1, -1)) {
        add(points, "mxPoint", {x:point.x - (origin?.x || 0), y:point.y - (origin?.y || 0)});
      }
    }
    return serializer.serializeToString(xml);
  }

  async function png({figure, svg, width, height, notes}) {
    const clone = svg.cloneNode(true);
    clone.removeAttribute("style");
    const properties = ["fill", "stroke", "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin",
      "font-family", "font-size", "font-weight", "text-anchor", "dominant-baseline"];
    const geometry = "path, rect, circle, ellipse, polygon, g, text, tspan";
    const sources = [...svg.querySelectorAll(geometry)];
    [...clone.querySelectorAll(geometry)].forEach((target, index) => {
      const styles = getComputedStyle(sources[index]);
      for (const prop of properties) target.style.setProperty(prop, styles.getPropertyValue(prop));
    });
    const image = new Image();
    image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(serializer.serializeToString(clone));
    await image.decode();
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    const surface = getComputedStyle(figure);
    const font = `13px ${getComputedStyle(svg).fontFamily}`;
    ctx.font = font;
    const outputWidth = notes.length ? Math.max(width, 240) : width;
    const lines = notes.flatMap(note => {
      const rows = [];
      let line = "";
      for (const word of note.match(/\S{1,22}|\s+/g) || []) {
        if (line && ctx.measureText(line + word).width > outputWidth - 28) {
          rows.push(line.trimEnd());
          line = "";
        }
        line += line ? word : word.trimStart();
      }
      if (line) rows.push(line.trimEnd());
      return rows;
    });
    const fullHeight = height + (lines.length ? 14 + lines.length * 18 : 0);
    const scale = Math.min(2, 4096 / outputWidth, 4096 / fullHeight, Math.sqrt(8000000 / (outputWidth * fullHeight)));
    canvas.width = Math.ceil(outputWidth * scale);
    canvas.height = Math.ceil(fullHeight * scale);
    ctx.scale(scale, scale);
    ctx.fillStyle = surface.backgroundColor;
    ctx.fillRect(0, 0, outputWidth, fullHeight);
    ctx.drawImage(image, (outputWidth - width) / 2, 0, width, height);
    ctx.fillStyle = surface.color;
    ctx.font = font;
    ctx.textBaseline = "top";
    lines.forEach((line, index) => ctx.fillText(line, 14, height + 8 + index * 18));
    return new Promise((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("PNG encoding failed.")), "image/png"));
  }

  function button(label, icon, action) {
    const control = document.createElement("button");
    control.type = "button";
    control.className = "diagram-download";
    control.title = label;
    control.setAttribute("aria-label", label);
    control.innerHTML = `<svg width="17" height="17" viewBox="0 0 22 22" fill="none" stroke="currentColor"
      stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="${icon}" stroke-width="1.65"/><path d="M16 4v11m-3.5-3.5L16 15l3.5-3.5M3 16v3h16v-3" stroke-width="2.1"/></svg>`;
    control.onclick = async () => {
      control.disabled = true;
      try { await action(); }
      catch { document.querySelector("#activity").textContent = `${label} failed. Try again.`; }
      finally { control.disabled = false; }
    };
    return control;
  }

  window.AiMateDiagramDownloads = Object.freeze({buttons(data) {
    return [button("Download as Draw.io", "M3 3h5l3 3v6H3zM8 3v3h3", () =>
      downloadFile(drawio(data), "AiMate-flowchart.drawio", "application/xml;charset=utf-8")),
    button("Download as PNG", "M3 4h8v8H3zm0 7 2.5-3 2.2 2.2 1.3-1.3 2 2.1", async () =>
      downloadFile(await png(data), "AiMate-flowchart.png", "image/png"))];
  }});
})();
