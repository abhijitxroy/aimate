(() => {
  if (window.AiMateFeatures?.answerLayout === false) return;

  const svgNamespace = "http://www.w3.org/2000/svg";
  let diagramId = 0;

  function svgElement(name, attributes, text) {
    const element = document.createElementNS(svgNamespace, name);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    if (text !== undefined) element.textContent = text;
    return element;
  }

  const nodeShapes = [
    ["([", "])", "terminal"], ["((", "))", "circle"], ["[(", ")]", "database"],
    ["[", "]", "task"], ["(", ")", "rounded"], ["{", "}", "decision"],
  ];

  function readNode(source) {
    const match = source.trim().match(/^([a-zA-Z0-9_]{1,48})(.*)$/);
    if (!match) return null;
    const [, id, suffix] = match;
    if (!suffix) return {id};
    const shape = nodeShapes.find(([open, close]) => suffix.startsWith(open) && suffix.endsWith(close));
    if (!shape) return null;
    const [open, close, kind] = shape;
    const body = suffix.slice(open.length, -close.length);
    const quoted = /^"[^"\r\n]+"$/.test(body);
    if (!quoted && /["[\](){}]/.test(body)) return null;
    const label = quoted ? body.slice(1, -1) : body;
    return label.length > 0 && label.length <= 240 ? {id, label, kind} : null;
  }

  function readEdgeChain(line) {
    const arrows = [];
    let depth = 0, quoted = false, label = false;
    for (let index = 0; index < line.length; index++) {
      const character = line[index];
      if (character === '"' && !label) quoted = !quoted;
      if (quoted) continue;
      if (!depth && character === "|") label = !label;
      if (label) continue;
      if ("[({".includes(character)) depth++;
      if ("])}".includes(character)) depth--;
      if (depth) continue;
      const arrow = ["-->", "-.->", "==>", "---", "-.-", "==="].find(operator => line.startsWith(operator, index));
      if (arrow) {
        arrows.push({index, arrow});
        index += arrow.length - 1;
      }
    }
    if (!arrows.length) return [];
    const segments = [];
    let from = readNode(line.slice(0, arrows[0].index));
    for (const [index, {index: start, arrow}] of arrows.entries()) {
      const target = line.slice(start + arrow.length, arrows[index + 1]?.index).trim();
      const caption = target.match(/^\|([^|]+)\|\s*/);
      const to = readNode(caption ? target.slice(caption[0].length) : target);
      if (!from || !to) return null;
      const label = caption?.[1].trim().replace(/^"([^"]*)"$/, "$1");
      segments.push({from, to, label, dashed: arrow.startsWith("-."), thick: arrow.startsWith("=="),
        directed: arrow.endsWith(">")});
      from = to;
    }
    return segments;
  }

  function parseFlowchart(source) {
    if (source.length > 14000) return null;
    const lines = source.split(/\r?\n/).map(line => line.trim().replace(/;$/, ""))
      .filter(line => line && !line.startsWith("%%"));
    const direction = lines.shift()?.match(/^(?:flowchart|graph)\s+(TD|TB|BT|LR|RL)$/i)?.[1]?.toUpperCase();
    if (!direction || !lines.length || lines.length > 130) return null;
    const root = {direction, children: []};
    const stack = [root], items = new Map(), edges = [];
    const endpoints = [];
    function register(node, parent, isGroup = false) {
      const existing = items.get(node.id);
      if (existing) {
        if (isGroup) return false;
        if (node.label && !existing.children) Object.assign(existing, {label: node.label, kind: node.kind});
        return true;
      }
      const item = {id: node.id, label: node.label || node.id, kind: node.kind, parent};
      if (isGroup) Object.assign(item, {children: [], direction: "TB"});
      items.set(node.id, item);
      parent.children.push(node.id);
      return true;
    }
    for (const line of lines) {
      const group = stack[stack.length - 1];
      if (/^subgraph\s/i.test(line)) {
        const spec = line.slice(9).trim().replace(/^([a-zA-Z0-9_]+)\s+\[/, "$1[");
        const node = readNode(spec);
        if (!node || stack.length > 5 || !register(node, group, true)) return null;
        stack.push(items.get(node.id));
      } else if (line === "end") {
        if (stack.length === 1) return null;
        stack.pop();
      } else if (/^direction\s/i.test(line)) {
        const direction = line.match(/^direction\s+(TD|TB|BT|LR|RL)$/i)?.[1]?.toUpperCase();
        if (!direction) return null;
        group.direction = direction;
      } else {
        const dashed = line.match(/^(.+?)\s+-\.\s+(.+?)\s+\.->\s*(.+)$/);
        const chain = dashed
          ? [{from: readNode(dashed[1]), to: readNode(dashed[3]), label: dashed[2].trim(), dashed: true}]
          : readEdgeChain(line);
        if (!chain) return null;
        if (chain.length) {
          for (const {from, to, label, dashed, thick, directed = true} of chain) {
            if (!from || !to) return null;
            endpoints.push([from, group], [to, group]);
            edges.push({from: from.id, to: to.id, label, dashed, thick, directed});
          }
        } else {
          const node = readNode(line);
          if (!node || !register(node, group)) return null;
        }
      }
    }
    for (const [node, group] of endpoints) register(node, group);
    if (stack.length !== 1 || !items.size || items.size > 48 || edges.length > 80) return null;
    return {root, items, edges};
  }

  function rankNodes(children, edges) {
    const ranks = new Map(children.map(id => [id, 0]));
    const incoming = new Map(ranks);
    const outgoing = new Map(children.map(id => [id, []]));
    for (const {from, to} of edges) {
      incoming.set(to, incoming.get(to) + 1);
      outgoing.get(from).push(to);
    }
    while (incoming.size) {
      // When all remaining nodes are in a cycle, keep the first as a starting point.
      const id = [...incoming].find(([, count]) => count === 0)?.[0] || incoming.keys().next().value;
      incoming.delete(id);
      for (const next of outgoing.get(id)) {
        if (!incoming.has(next)) continue;
        ranks.set(next, Math.max(ranks.get(next), ranks.get(id) + 1));
        incoming.set(next, incoming.get(next) - 1);
      }
    }
    const levels = Array.from({length: Math.max(...ranks.values()) + 1}, () => []);
    for (const [id, rank] of ranks) levels[rank].push(id);
    return levels;
  }

  function wrapLabel(label, maxLength) {
    return label.split(/<br\s*\/?\s*>/i).flatMap(part => {
      const lines = [];
      let current = "";
      for (const word of part.trim().split(/\s+/)) {
        const chunks = word.match(new RegExp(`.{1,${maxLength}}`, "gu")) || [""];
        if (current && current.length + word.length + 1 > maxLength) {
          lines.push(current);
          current = "";
        }
        if (chunks.length > 1) lines.push(...chunks.slice(0, -1));
        current += `${current ? " " : ""}${chunks[chunks.length - 1]}`;
      }
      return [...lines, current];
    });
  }

  function wrapCardLabel(label, maxWidth, metrics) {
    const fits = text => metrics.measureText(text).width <= maxWidth;
    return label.split(/<br\s*\/?\s*>/i).flatMap(part => {
      const lines = [];
      let current = "";
      for (const word of part.trim().split(/\s+/)) {
        const pieces = fits(word) ? [word] : word.split(/(?<=[/.-])/);
        let space = current ? " " : "";
        for (const piece of pieces) {
          if (current && !fits(current + space + piece)) {
            lines.push(current);
            current = "";
            space = "";
          }
          if (fits(piece)) current += space + piece;
          else {
            for (const character of piece) {
              if (current && !fits(current + character)) {
                lines.push(current);
                current = "";
              }
              current += character;
            }
          }
          space = "";
        }
      }
      return [...lines, current];
    });
  }

  function childrenEdges(group, items, edges) {
    function directChild(id) {
      let item = items.get(id);
      while (item?.parent && item.parent !== group) item = item.parent;
      return item?.parent === group ? item.id : null;
    }
    return edges.map(({from, to}) => ({from: directChild(from), to: directChild(to)}))
      .filter(({from, to}) => from && to && from !== to);
  }

  function measure(group, items, edges, metrics) {
    const isRoot = !group.id;
    const horizontal = ["LR", "RL"].includes(group.direction);
    const reverse = ["RL", "BT"].includes(group.direction);
    const padding = isRoot ? 34 : 24;
    if (!group.children.length) {
      const labelLines = isRoot ? [] : wrapCardLabel(group.label, 188, metrics);
      return {width: 220, height: 52 + labelLines.length * 19, placements: [], labelLines};
    }
    const links = childrenEdges(group, items, edges);
    const cluster = !isRoot && !links.length;
    const perLevel = group.children.length > 3 ? 2 : 1;
    const levels = cluster
      ? Array.from({length: Math.ceil(group.children.length / perLevel)}, (_, index) =>
          group.children.slice(index * perLevel, (index + 1) * perLevel))
      : rankNodes(group.children, links);
    if (reverse) levels.reverse();
    const primary = horizontal ? "width" : "height", cross = horizontal ? "height" : "width";
    const acrossGap = horizontal ? 44 : 64;
    const rankGap = cluster ? 26 : horizontal ? 154 : 86;
    const dimensions = levels.map(level => level.map(id => {
      const item = items.get(id);
      if (item.children) return {id, ...measure(item, items, edges, metrics)};
      const kind = item.kind || "task";
      const lines = wrapCardLabel(item.label, kind === "decision" || kind === "circle" ? 105 : 178, metrics);
      const height = 22 + 18 * lines.length;
      if (kind === "circle") {
        const size = Math.max(138, height + 42);
        return {id, width: size, height: size, lines, kind};
      }
      const padding = {decision: 36, database: 18}[kind] || 0;
      return {id, width: 210, height: Math.max(45, height + padding), lines, kind};
    }));
    const widths = dimensions.map(level => Math.max(...level.map(size => size[primary])));
    const lengths = dimensions.map(level => level.reduce((sum, size) => sum + size[cross], 0) + (level.length - 1) * acrossGap);
    const crossSize = Math.max(...lengths);
    const primarySize = widths.reduce((sum, width) => sum + width, 0) + (levels.length - 1) * rankGap;
    const width = Math.max((horizontal ? primarySize : crossSize) + 2 * padding, isRoot ? 0 : 258);
    const labelLines = isRoot ? [] : wrapCardLabel(group.label, width - 40, metrics);
    const labelHeight = labelLines.length ? 12 + labelLines.length * 19 : 0;
    const height = (horizontal ? crossSize : primarySize) + 2 * padding + labelHeight;
    const placements = [];
    let along = 0;
    dimensions.forEach((level, index) => {
      let across = (crossSize - lengths[index]) / 2;
      for (const size of level) {
        const offset = along + (widths[index] - size[primary]) / 2;
        placements.push({...size, x: padding + (horizontal ? offset : across),
          y: padding + labelHeight + (horizontal ? across : offset)});
        across += size[cross] + acrossGap;
      }
      along += widths[index] + rankGap;
    });
    return {width, height, placements, labelLines};
  }

  function textLines(x, y, lines, className, spacing = 18) {
    const text = svgElement("text", {x, y, class: className});
    lines.forEach((line, index) => text.append(svgElement("tspan", {x, dy: index ? spacing : 0}, line)));
    return text;
  }

  function nodeOutline(x, y, width, height, kind) {
    const attrs = {class: "answer-diagram-node", "data-shape": kind};
    if (kind === "decision") {
      const cx = x + width / 2, cy = y + height / 2;
      return svgElement("polygon", {...attrs, points: `${cx},${y} ${x + width},${cy} ${cx},${y + height} ${x},${cy}`});
    }
    if (kind === "circle") {
      return svgElement("circle", {...attrs, cx: x + width / 2, cy: y + height / 2, r: width / 2});
    }
    if (kind === "database") {
      const bottom = y + height - 8, top = y + 8;
      const outline = svgElement("g", attrs);
      outline.append(svgElement("path", {d: `M ${x} ${top} V ${bottom} a ${width/2} 8 0 0 0 ${width} 0 V ${top} Z`}),
        svgElement("ellipse", {cx: x + width / 2, cy: top, rx: width / 2, ry: 8}));
      return outline;
    }
    const rx = kind === "terminal" ? height / 2 : kind === "rounded" ? 14 : 7;
    return svgElement("rect", {...attrs, x, y, width, height, rx});
  }

  function intersects(a, b) {
    return a.x < b.x + b.width && a.x + a.width > b.x &&
      a.y < b.y + b.height && a.y + a.height > b.y;
  }

  const distance = (a, b) => Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
  const segmentsOf = points => points.slice(1).map((end, index) => {
    const start = points[index];
    return {start, end, length: distance(start, end), bounds: {
      x: Math.min(start.x, end.x) - 1, y: Math.min(start.y, end.y) - 1,
      width: Math.abs(end.x - start.x) + 2, height: Math.abs(end.y - start.y) + 2,
    }};
  }).filter(segment => segment.length);

  function routeEdges(edges, positions, obstacles, width, height, direction) {
    const sides = {N: [0, -1], S: [0, 1], W: [-1, 0], E: [1, 0]};
    const horizontal = direction === "LR" || direction === "RL";
    const incident = new Map([...positions.keys()].map(id => [id, []]));
    for (const edge of edges) {
      incident.get(edge.from).push(edge);
      if (edge.from !== edge.to) incident.get(edge.to).push(edge);
    }
    const portOrder = new Map([...incident].map(([id, connections]) => {
      const opposite = edge => positions.get(edge.from === id ? edge.to : edge.from);
      const byAxis = axis => [...connections].sort((a, b) => opposite(a)[axis] - opposite(b)[axis]);
      return [id, {x: byAxis("x"), y: byAxis("y")}];
    }));
    const used = [];
    return edges.map(edge => {
      const start = positions.get(edge.from), end = positions.get(edge.to);
      const blocks = obstacles.filter(box => box.heading !== edge.from && box.heading !== edge.to);
      function ports(node, id) {
        return Object.values(sides).map(([dx, dy]) => {
          const connections = portOrder.get(id)[dx ? "y" : "x"];
          const offset = (connections.indexOf(edge) - (connections.length - 1) / 2) * 15;
          const limit = (dx ? node.height : node.width) * 0.26;
          const shift = ["circle", "decision", "terminal", "database"].includes(node.kind) ? 0 :
            Math.max(-limit, Math.min(offset, limit));
          const point = {x: node.x + (1 + dx) * node.width / 2 + (dy ? shift : 0),
            y: node.y + (1 + dy) * node.height / 2 + (dx ? shift : 0)};
          return {point, stub: {x: point.x + dx * 16, y: point.y + dy * 16}, dx, dy};
        });
      }
      const xLanes = new Set([14, width - 14, ...blocks.flatMap(box => [box.x - 15, box.x + box.width + 15,
        ...(box.heading ? [Math.max(14, box.x - 27), Math.min(width - 14, box.x + box.width + 27)] : [])])]);
      const yLanes = new Set([14, height - 14, ...blocks.flatMap(box => [box.y - 15, box.y + box.height + 15])]);
      let best;
      for (const a of ports(start, edge.from)) for (const b of ports(end, edge.to)) {
        if (start === end && a.dx === b.dx && a.dy === b.dy) continue;
        const p = a.stub, q = b.stub;
        const candidates = [];
        for (const x of new Set([(p.x + q.x) / 2, ...xLanes])) candidates.push([{x, y: p.y}, {x, y: q.y}]);
        for (const y of new Set([(p.y + q.y) / 2, ...yLanes])) candidates.push([{x: p.x, y}, {x: q.x, y}]);
        for (const middle of candidates) {
          const points = [a.point, p, ...middle, q, b.point].filter((point, index, all) =>
            !index || distance(point, all[index - 1]));
          const segments = segmentsOf(points);
          const core = segments.slice(1, -1);
          // The exposed ends always approach the card from outside its border.
          const first = core[0], last = core.at(-1);
          if (first && ((first.end.x - p.x) * a.dx + (first.end.y - p.y) * a.dy < 0 ||
              (last.start.x - q.x) * b.dx + (last.start.y - q.y) * b.dy < 0)) continue;
          const turns = segments.slice(1).filter((part, index) =>
            (part.start.x === part.end.x) !== (segments[index].start.x === segments[index].end.x)).length;
          let cost = segments.reduce((sum, part) => sum + part.length, turns * 20) +
            ((horizontal ? !a.dx : !a.dy) + (horizontal ? !b.dx : !b.dy)) * 40;
          if (best && cost >= best.cost) continue;
          for (const part of segments) {
            cost += blocks.filter(box => box.node !== edge.from && box.node !== edge.to && intersects(part.bounds, box)).length * 2000;
            for (const box of used) {
              const bounds = part.bounds;
              if (bounds.width === 2 && box.width === 2 && Math.abs(bounds.x - box.x) < 8) {
                cost += 5 * Math.max(0, Math.min(bounds.y + bounds.height, box.y + box.height) - Math.max(bounds.y, box.y));
              } else if (bounds.height === 2 && box.height === 2 && Math.abs(bounds.y - box.y) < 8) {
                cost += 5 * Math.max(0, Math.min(bounds.x + bounds.width, box.x + box.width) - Math.max(bounds.x, box.x));
              } else if (intersects(bounds, box)) cost += 16;
            }
          }
          for (const part of core) {
            cost += blocks.filter(box => box.node !== undefined &&
              (box.node === edge.from || box.node === edge.to) && intersects(part.bounds, box)).length * 2000;
          }
          if (!best || cost < best.cost) best = {points, segments, cost};
        }
      }
      used.push(...best.segments.map(part => part.bounds));
      const points = best.points.filter((point, index, all) => {
        const before = all[index - 1], after = all[index + 1];
        return !before || !after || distance(before, after) !== distance(before, point) + distance(point, after) ||
          (before.x !== after.x && before.y !== after.y);
      });
      return {...edge, points, segments: segmentsOf(points)};
    });
  }

  function roundedPath(points) {
    let path = `M ${points[0].x} ${points[0].y}`;
    for (let index = 1; index < points.length - 1; index++) {
      const previous = points[index - 1], corner = points[index], next = points[index + 1];
      const before = distance(previous, corner), after = distance(corner, next);
      const radius = Math.min(7, before / 2, after / 2);
      path += ` L ${corner.x + (previous.x - corner.x) * radius / before} ${corner.y + (previous.y - corner.y) * radius / before}` +
        ` Q ${corner.x} ${corner.y} ${corner.x + (next.x - corner.x) * radius / after} ${corner.y + (next.y - corner.y) * radius / after}`;
    }
    const end = points.at(-1);
    return `${path} L ${end.x} ${end.y}`;
  }

  function connectorGaps(route, overpasses) {
    const gaps = [];
    for (const under of route.segments) for (const other of overpasses) for (const over of other.segments) {
      const vertical = under.start.x === under.end.x;
      if (vertical === (over.start.x === over.end.x)) continue;
      const upright = vertical ? under : over, flat = vertical ? over : under;
      const x = upright.start.x, y = flat.start.y;
      // Leave room for the rounded bends and the arrowheads near either endpoint.
      if (x <= Math.min(flat.start.x, flat.end.x) + 7 || x >= Math.max(flat.start.x, flat.end.x) - 7 ||
          y <= Math.min(upright.start.y, upright.end.y) + 7 || y >= Math.max(upright.start.y, upright.end.y) - 7) continue;
      gaps.push({cx: x, cy: y, r: 6, fill: "black"});
    }
    return gaps;
  }

  function placeCaption(route, lines, obstacles, routes, width, height, metrics) {
    const captionWidth = 24 + Math.ceil(Math.max(...lines.map(line => metrics.measureText(line).width)));
    const captionHeight = 10 + lines.length * 15;
    const total = route.segments.reduce((sum, part) => sum + part.length, 0);
    let travelled = 0, best;
    for (const {start, end, length} of route.segments) {
      for (const fraction of [0.5, 0.27, 0.73, 0.12, 0.88]) {
        const x = start.x + (end.x - start.x) * fraction;
        const y = start.y + (end.y - start.y) * fraction;
        const offsets = start.y === end.y
          ? [0, 5, -5, captionHeight / 2 - 5, 5 - captionHeight / 2].map(dy => [0, dy])
          : [0, 10, -10, 20, -20, captionWidth / 2 - 5, 5 - captionWidth / 2].map(dx => [dx, 0]);
        for (const [dx, dy] of offsets) {
          const box = {x: x + dx - captionWidth / 2, y: y + dy - captionHeight / 2,
            width: captionWidth, height: captionHeight};
          if (box.x < 9 || box.y < 9 || box.x + box.width > width - 9 || box.y + box.height > height - 9 ||
              obstacles.some(other => intersects(box, other))) continue;
          if (routes.some(other => other !== route && other.segments.some(part => intersects(box, part.bounds)))) continue;
          const cost = Math.abs(travelled + length * fraction - total / 2) + Math.abs(dx + dy) * 0.8;
          if (!best || cost < best.cost) best = {...box, cost};
        }
      }
      travelled += length;
    }
    return best;
  }

  function diagramIcon(label, path, control = document.createElement("button")) {
    control.type = "button";
    control.classList.add("diagram-icon");
    control.title = label;
    control.setAttribute("aria-label", label);
    if (path) {
      const icon = svgElement("svg", {width:17, height:17, viewBox:"0 0 24 24", fill:"none", stroke:"currentColor",
        "stroke-width":1.65, "stroke-linecap":"round", "stroke-linejoin":"round", "aria-hidden":"true"});
      icon.append(svgElement("path", {d:path}));
      control.replaceChildren(icon);
    }
    return control;
  }

  function diagram(source) {
    const flow = parseFlowchart(source);
    if (!flow) return null;
    const {root, items, edges} = flow;
    const metrics = document.createElement("canvas").getContext("2d");
    const font = getComputedStyle(document.querySelector("#messages") || document.documentElement).fontFamily;
    metrics.font = `650 13px ${font}`;
    const sourceDirection = root.direction;
    let layout = measure(root, items, edges, metrics);
    // Long horizontal graphs become unreadable when scaled to the chat column.
    if ((root.direction === "LR" || root.direction === "RL") && layout.width > 1024) {
      const direction = root.direction;
      root.direction = "TD";
      const vertical = measure(root, items, edges, metrics);
      if (vertical.width < layout.width * 0.8) layout = vertical;
      else root.direction = sourceDirection;
    }
    const {width, height, placements} = layout;
    const positions = new Map(), groups = [], nodeShapes = [], obstacles = [];
    function place(entries, offsetX = 0, offsetY = 0) {
      for (const entry of entries) {
        const {id, width, height, kind} = entry;
        const x = offsetX + entry.x, y = offsetY + entry.y;
        positions.set(id, {x, y, width, height, kind});
        if (entry.placements) {
          obstacles.push({x: x + 7, y: y + 7, width: width - 14, height: 12 + entry.labelLines.length * 19, heading: id});
          groups.push(svgElement("rect", {x, y, width, height, rx: 15, class: "answer-diagram-group"}),
            textLines(x + 16, y + 22, entry.labelLines, "answer-diagram-group-label", 19));
          place(entry.placements, x, y);
        } else {
          obstacles.push({x: x - 8, y: y - 8, width: width + 16, height: height + 16, node: id});
          nodeShapes.push(nodeOutline(x, y, width, height, entry.kind),
            textLines(x + width / 2, y + height / 2 - (entry.lines.length - 1) * 9, entry.lines, "answer-diagram-node-label"));
        }
      }
    }
    place(placements);
    const arrowId = `aimate-diagram-arrow-${++diagramId}`;
    const svg = svgElement("svg", {width, height, viewBox: `0 0 ${width} ${height}`,
      role: "img", "aria-label": "Architecture flowchart"});
    svg.style.setProperty("--diagram-content-width", `${width}px`);
    const labelFor = id => items.get(id).label.replace(/<br\s*\/?\s*>/gi, " ");
    svg.append(svgElement("desc", {}, edges.length
      ? edges.map(({from, to, label, dashed, directed}) => `${labelFor(from)} ${directed ? "to" : "linked with"} ${labelFor(to)}${dashed ? " (dashed)" : ""}${label ? ` (${label})` : ""}`).join(". ")
      : [...items.keys()].map(labelFor).join(", ")));
    const defs = svgElement("defs", {});
    const marker = svgElement("marker", {id: arrowId, viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto"});
    marker.append(svgElement("path", {d: "M 0 0 L 10 5 L 0 10 Z", class: "answer-diagram-arrow"}));
    defs.append(marker);
    svg.append(defs, ...groups);
    const edgeLabels = [], captionBoxes = [...obstacles], unplaced = [];
    const routes = routeEdges(edges, positions, obstacles, width, height, root.direction);
    metrics.font = `500 11.5px ${font}`;
    const uncertaintySuffix = /\s+(?:\(unverified\)|[-–—]\s*unverified|unverified)$/i;
    const dashedRoutes = routes.filter(route => route.dashed);
    const sharedUncertainty = dashedRoutes.length > 1 && dashedRoutes.every(route => uncertaintySuffix.test(route.label || ""));
    for (const [index, route] of routes.entries()) {
      const {from, to, label, dashed, thick, directed, points} = route;
      // Keep confirmed links continuous when an unverified link crosses them.
      const overpasses = routes.filter((other, order) =>
        (!other.dashed && dashed) || (other.dashed === dashed && order < index));
      const gaps = connectorGaps(route, overpasses);
      const maskId = `${arrowId}-gap-${index}`;
      if (gaps.length) {
        const mask = svgElement("mask", {id: maskId, maskUnits: "userSpaceOnUse", x: 0, y: 0, width, height});
        mask.append(svgElement("rect", {width, height, fill: "white"}),
          ...gaps.map(gap => svgElement("circle", gap)));
        defs.append(mask);
      }
      svg.append(svgElement("path", {d: roundedPath(points),
        ...(gaps.length ? {mask: `url(#${maskId})`} : {}),
        class: `answer-diagram-edge${dashed ? " dashed" : ""}${thick ? " thick" : ""}`,
        ...(directed ? {"marker-end": `url(#${arrowId})`} : {})}));
      if (!label) continue;
      const caption = sharedUncertainty && dashed ? label.replace(uncertaintySuffix, "") : label;
      const widths = caption.length > 20 ? [27, 20, 15] : [27];
      const options = widths.flatMap(columns => {
        const lines = wrapLabel(caption, columns);
        const visible = lines.length > 3 ? [...lines.slice(0, 3), "…"] : lines;
        const box = placeCaption(route, visible, captionBoxes, routes, width, height, metrics);
        return box ? [{box, visible, cost: box.cost + (visible.length - 1) * 15 + (lines.length > 3 ? 90 : 0)}] : [];
      });
      const fit = options.sort((a, b) => a.cost - b.cost)[0];
      if (!fit) {
        unplaced.push(`${labelFor(from)} ${directed ? "→" : "↔"} ${labelFor(to)} · ${label}`);
        continue;
      }
      const {box: {x, y, width: w, height: h}, visible} = fit;
      captionBoxes.push({x: x - 4, y: y - 4, width: w + 8, height: h + 8});
      const chip = svgElement("g", {class: `answer-diagram-caption${dashed ? " dashed" : ""}`});
      chip.append(svgElement("title", {}, label), svgElement("rect", {x, y, width: w, height: h, rx: 8}),
        textLines(x + w / 2, y + 12, visible, "answer-diagram-edge-label", 15));
      edgeLabels.push(chip);
    }
    svg.append(...nodeShapes, ...edgeLabels);
    const figure = document.createElement("figure");
    figure.className = "answer-diagram";
    figure.classList.toggle("answer-diagram-stacked", root.direction !== sourceDirection);
    const content = document.createElement("div");
    content.id = `${arrowId}-content`;
    const canvas = document.createElement("div");
    canvas.className = "answer-diagram-canvas";
    canvas.append(svg);
    content.append(canvas);
    if (sharedUncertainty) {
      const legend = document.createElement("p");
      legend.className = "answer-diagram-legend";
      legend.textContent = "Dashed links are unverified";
      content.append(legend);
    }

    const toolbar = answerCodeToolbar("Mermaid", source, "Copy Mermaid");
    const actions = document.createElement("div");
    actions.className = "answer-diagram-actions";
    const eye = "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z";
    const eyeOff = "m3 3 18 18M9.8 6.2A11.5 11.5 0 0 1 12 6c6.5 0 10 6 10 6a14 14 0 0 1-2.5 2.9M6.2 7.5A16 16 0 0 0 2 12s3.5 6 10 6a10 10 0 0 0 3.7-.7";
    const toggle = diagramIcon("Hide diagram", eyeOff);
    toggle.setAttribute("aria-controls", content.id);
    function setHidden(hidden) {
      content.hidden = hidden;
      diagramIcon(hidden ? "Show diagram" : "Hide diagram", hidden ? eye : eyeOff, toggle);
      toggle.setAttribute("aria-expanded", String(!hidden));
    }
    setHidden(false);
    toggle.onclick = () => setHidden(!content.hidden);

    const copy = diagramIcon("Copy Mermaid", null, toolbar.lastElementChild);
    const logo = document.createElement("img");
    logo.src = "./pages/console/static/mermaid-logo.svg";
    logo.alt = "";
    logo.width = logo.height = 17;
    copy.replaceChildren(logo);
    let copyTimer;
    copy.onclick = async () => {
      clearTimeout(copyTimer);
      try { await navigator.clipboard.writeText(source); copy.title = "Mermaid copied"; }
      catch { copy.title = "Copy failed"; }
      copy.dataset.feedback = "true";
      copyTimer = setTimeout(() => { copy.title = "Copy Mermaid"; delete copy.dataset.feedback; }, 1600);
    };

    const expandIcon = "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5";
    const restoreIcon = "M4 9h5V4m11 5h-5V4M4 15h5v5m11-5h-5v5";
    const maximize = diagramIcon("Maximize diagram", expandIcon);
    maximize.setAttribute("aria-haspopup", "dialog");
    maximize.onclick = () => {
      const openViewer = figure.closest("dialog.diagram-viewer");
      if (openViewer) { openViewer.close(); return; }
      const placeholder = document.createElement("div");
      placeholder.setAttribute("aria-hidden", "true");
      placeholder.style.height = `${figure.offsetHeight}px`;
      placeholder.style.margin = getComputedStyle(figure).margin;
      figure.before(placeholder);
      const viewer = document.createElement("dialog");
      viewer.className = "diagram-viewer";
      viewer.setAttribute("aria-label", "Expanded Mermaid diagram");
      if (content.hidden) setHidden(false);
      diagramIcon("Restore diagram", restoreIcon, maximize);
      maximize.removeAttribute("aria-haspopup");
      viewer.append(figure);
      document.body.append(viewer);
      viewer.addEventListener("close", () => {
        diagramIcon("Maximize diagram", expandIcon, maximize);
        maximize.setAttribute("aria-haspopup", "dialog");
        if (placeholder.isConnected) placeholder.replaceWith(figure);
        viewer.remove();
        maximize.focus({preventScroll:true});
      }, {once:true});
      viewer.showModal();
      maximize.focus({preventScroll:true});
    };
    const exports = window.AiMateDiagramDownloads?.buttons({figure, svg, items, positions, routes, width, height,
      notes: [...(sharedUncertainty ? ["Dashed links are unverified"] : []), ...unplaced]}) || [];
    actions.append(toggle, copy, ...exports, maximize);
    toolbar.append(actions);
    figure.append(toolbar, content);
    if (unplaced.length) {
      const notes = document.createElement("details");
      notes.className = "answer-diagram-notes";
      const summary = document.createElement("summary");
      summary.textContent = "Connection labels";
      const list = document.createElement("ul");
      for (const caption of unplaced) {
        const item = document.createElement("li");
        item.textContent = caption;
        list.append(item);
      }
      notes.append(summary, list);
      content.append(notes);
    }
    return figure;
  }

  function captureDetails(body) {
    return [...body.querySelectorAll(":scope > details.answer-detail")].map(detail => ({
      title: detail.firstElementChild.textContent,
      open: detail.open,
      focused: detail.firstElementChild === document.activeElement,
    }));
  }

  function render(body, previous = []) {
    let detailIndex = 0;
    for (const quote of body.querySelectorAll(":scope > blockquote")) {
      const marker = quote.firstElementChild;
      const title = marker?.tagName === "P" && marker.childNodes.length === 1 && marker.firstChild.nodeType === 3
        && marker.textContent.trim().match(/^\[!DETAILS\] (Evidence|Known gaps|Why this conclusion|Technical details)$/)?.[1];
      if (!title || !marker.nextElementSibling) continue;
      const detail = document.createElement("details");
      detail.className = "answer-detail";
      const summary = document.createElement("summary");
      summary.textContent = title;
      const saved = previous[detailIndex++];
      const same = saved?.title === title;
      detail.open = Boolean(same && saved.open);
      detail.append(summary);
      marker.remove();
      detail.append(...quote.children);
      quote.replaceWith(detail);
      if (same && saved.focused) summary.focus({preventScroll: true});
    }
    const headings = body.querySelectorAll(":scope > :is(h1, h2, h3, h4, h5, h6)");
    if (headings.length && body.firstElementChild?.tagName === "P") body.firstElementChild.classList.add("answer-gist");
    for (const heading of headings) {
      if (/^level[\s-]+\d+\b/i.test(heading.textContent.trim())) heading.classList.add("answer-level");
    }
    const lastHeading = headings[headings.length - 1];
    if (!lastHeading?.nextElementSibling || !/^conclusion:?$/i.test(lastHeading.textContent.trim())) return;
    const section = document.createElement("section");
    section.className = "answer-conclusion";
    section.setAttribute("aria-label", "Conclusion");
    body.insertBefore(section, lastHeading);
    while (section.nextElementSibling) section.append(section.nextElementSibling);
  }

  window.AiMateAnswerLayout = Object.freeze({diagram, render, captureDetails});
})();
