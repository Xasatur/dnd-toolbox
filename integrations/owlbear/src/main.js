import OBR, { buildShape } from "@owlbear-rodeo/sdk";

const $ = (selector) => document.querySelector(selector);
const apiInput = $("#api-url");
const encounterSelect = $("#encounter");
const tokenList = $("#tokens");
const syncButton = $("#sync");
const mapSelect = $("#map-image");
const mapPicker = $("#map-picker");
const startAnalysisButton = $("#connect");
const message = $("#message");
const obstaclePanel = $("#obstacle-panel");
const suggestionList = $("#obstacle-suggestions");
const analyzeObstaclesButton = $("#analyze-obstacles");
const previewSuggestionsButton = $("#preview-suggestions");
const selectAllObstaclesButton = $("#select-all-obstacles");
const confirmObstaclesButton = $("#confirm-obstacles");
const tacticsPanel = $("#tactics-panel");
const tacticsSource = $("#tactics-source");
const tacticsTargets = $("#tactics-targets");
const tacticsRange = $("#tactics-range");
const tacticsResults = $("#tactics-results");
const showTacticsButton = $("#show-tactics");

window.__toolboxOwlbearScriptLoaded = true;
window.__toolboxOwlbearAvailable = OBR.isAvailable;
$("#scene-status").textContent = OBR.isAvailable
  ? "SDK loaded - waiting for Owlbear handshake..."
  : "SDK loaded - Owlbear room reference is missing.";

let sceneTokens = [];
let encounterList = [];
let gridState = null;
let sceneMaps = [];
let sceneWalls = [];
let sceneReady = false;
let activeMapId = localStorage.getItem("toolbox-active-map-id");
let movementTimer = null;
let obstacleSuggestions = [];
let confirmedObstacles = [];
let obstacleSnapshotId = null;
let selectedTacticTargetIds = new Set();
let selectedTacticSourceId = localStorage.getItem("toolbox-tactics-source-id") || "";
let tacticsOverlayEnabled = false;
const overlayMetadataKey = "com.dmtoolbox.owlbear-sync/overlay";

function setMessage(text, type = "") {
  message.textContent = text;
  message.className = `message ${type}`;
}

function apiUrl(path) {
  return `${apiInput.value.trim().replace(/\/$/, "")}${path}`;
}

async function apiRequest(path, options = {}) {
  const response = await fetch(apiUrl(path), {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : response.statusText;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return payload;
}

function normalize(value) {
  return value.trim().toLocaleLowerCase();
}

function readInitiative(metadata) {
  if (!metadata || typeof metadata !== "object") return undefined;
  for (const [key, value] of Object.entries(metadata)) {
    if (key.toLocaleLowerCase() === "initiative" && Number.isFinite(Number(value))) {
      return Number(value);
    }
    const nested = readInitiative(value);
    if (nested !== undefined) return nested;
  }
  return undefined;
}

function setSceneUnavailable(reason) {
  sceneReady = false;
  sceneTokens = [];
  gridState = null;
  sceneMaps = [];
  sceneWalls = [];
  mapSelect.replaceChildren(new Option("Open an Owlbear scene with a map image", ""));
  mapSelect.disabled = true;
  obstaclePanel.hidden = true;
  tacticsPanel.hidden = true;
  $("#scene-status").textContent = reason;
  $("#grid-status").textContent = "Open an Owlbear scene with a square grid.";
  renderTokens();
  renderTactics();
}

async function readScene() {
  if (!(await OBR.scene.isReady())) {
    setSceneUnavailable("Owlbear is connected; waiting for an open scene.");
    return;
  }

  const [gridType, dpi, scale, measurement, items, localItems] = await Promise.all([
    OBR.scene.grid.getType(),
    OBR.scene.grid.getDpi(),
    OBR.scene.grid.getScale(),
    OBR.scene.grid.getMeasurement(),
    OBR.scene.items.getItems(),
    OBR.scene.local.getItems(),
  ]);

  if (gridType !== "SQUARE") {
    setSceneUnavailable(
      `This first version supports square grids. Current grid: ${gridType.replaceAll("_", " ").toLowerCase()}.`,
    );
    return;
  }
  if (!Number.isFinite(dpi) || dpi <= 0) {
    setSceneUnavailable("Owlbear did not provide a usable grid size.");
    return;
  }

  sceneReady = true;
  const parsedScale = scale?.parsed;
  let feetPerCell = 5;
  if (parsedScale && ["ft", "foot", "feet"].includes(parsedScale.unit.toLowerCase())) {
    feetPerCell = parsedScale.multiplier;
  } else if (parsedScale && ["m", "meter", "meters"].includes(parsedScale.unit.toLowerCase())) {
    feetPerCell = parsedScale.multiplier * 3.28084;
  }
  feetPerCell = Math.min(100, Math.max(0.1, feetPerCell));

  const previousLinks = new Map(
    sceneTokens.map((token) => [token.id, token.participantId]),
  );
  const characters = items.filter(
    (item) => item.layer === "CHARACTER" && item.position && (item.text?.plainText?.trim() || item.name),
  );
  sceneTokens = await Promise.all(
    characters.map(async (item) => {
      const snapped = await OBR.scene.grid.snapPosition(
        item.position,
        1,
        false,
        true,
      );
      return {
        id: item.id,
        name: item.text?.plainText?.trim() || item.name || "Unnamed token",
        x: Math.round(snapped.x / dpi),
        y: Math.round(snapped.y / dpi),
        sceneX: item.position.x,
        sceneY: item.position.y,
        participantId: previousLinks.get(item.id) || null,
        initiative: readInitiative(item.metadata),
      };
    }),
  );

  sceneMaps = items.filter(
    (item) => item.layer === "MAP" && item.type === "IMAGE" && item.image?.url,
  );
  sceneWalls = [...items, ...localItems].filter(
    (item) => item.type === "WALL" && Array.isArray(item.points) && item.points.length >= 2,
  );
  if (activeMapId && !sceneMaps.some((map) => map.id === activeMapId)) {
    activeMapId = null;
    localStorage.removeItem("toolbox-active-map-id");
  }
  mapSelect.replaceChildren();
  if (sceneMaps.length) {
    mapSelect.add(new Option("Choose a map image...", ""));
    for (const map of sceneMaps) {
      mapSelect.add(new Option(map.name || "Map image", map.id));
    }
    mapSelect.disabled = false;
  } else {
    mapSelect.add(new Option("No map image found in the MAP layer", ""));
    mapSelect.disabled = true;
  }
  mapPicker.hidden = sceneMaps.length <= 1;
  if (activeMapId && sceneMaps.some((map) => map.id === activeMapId)) {
    mapSelect.value = activeMapId;
  } else if (sceneMaps.length === 1) {
    mapSelect.value = sceneMaps[0].id;
  }
  gridState = { dpi, feetPerCell, measurement, scale: scale?.raw || "unknown" };
  $("#scene-status").textContent = `Connected - ${characters.length} character token(s) - ${sceneMaps.length} map image(s)`;
  $("#grid-status").textContent = `Square grid - ${gridState.scale} per cell - Owlbear measurement: ${measurement.toLowerCase()}`;
  renderTokens();
  renderTactics();
}

function mapWorldDimensions(map, bounds) {
  const radians = (Number(map.rotation) || 0) * Math.PI / 180;
  const cosine = Math.abs(Math.cos(radians));
  const sine = Math.abs(Math.sin(radians));
  let worldWidth = bounds.width;
  let worldHeight = bounds.height;
  if (sine > 0.001) {
    const determinant = cosine * cosine - sine * sine;
    const aspect = map.image.width / map.image.height;
    if (Math.abs(determinant) > 0.001) {
      worldWidth = (bounds.width * cosine - bounds.height * sine) / determinant;
      worldHeight = (bounds.height * cosine - bounds.width * sine) / determinant;
    } else {
      worldHeight = bounds.width / (aspect * cosine + sine);
      worldWidth = worldHeight * aspect;
    }
  }
  return { worldWidth, worldHeight, radians };
}

function scenePointToMapPixel(map, point, bounds) {
  const { worldWidth, worldHeight, radians } = mapWorldDimensions(map, bounds);
  const cosine = Math.cos(radians);
  const sine = Math.sin(radians);
  const dx = point.x - bounds.center.x;
  const dy = point.y - bounds.center.y;
  const localX = dx * cosine + dy * sine;
  const localY = -dx * sine + dy * cosine;
  return {
    x: ((localX + worldWidth / 2) / worldWidth) * map.image.width,
    y: ((localY + worldHeight / 2) / worldHeight) * map.image.height,
  };
}

function mapPixelToScene(map, point, bounds) {
  const { worldWidth, worldHeight, radians } = mapWorldDimensions(map, bounds);
  const localX = (point.x / map.image.width - 0.5) * worldWidth;
  const localY = (point.y / map.image.height - 0.5) * worldHeight;
  const cosine = Math.cos(radians);
  const sine = Math.sin(radians);
  return {
    x: bounds.center.x + localX * cosine - localY * sine,
    y: bounds.center.y + localX * sine + localY * cosine,
  };
}

async function clearOverlay(kind = null) {
  const items = await OBR.scene.local.getItems((item) => {
    const metadata = item.metadata?.[overlayMetadataKey];
    return metadata && (!kind || metadata.kind === kind);
  });
  if (items.length) await OBR.scene.local.deleteItems(items.map((item) => item.id));
  if (!kind) tacticsOverlayEnabled = false;
}

async function drawCellOverlay(cells, kind, color, opacity) {
  const map = sceneMaps.find((item) => item.id === activeMapId);
  if (!map || !cells.length) {
    await clearOverlay(kind);
    return;
  }
  const bounds = await OBR.scene.items.getItemBounds([map.id]);
  if (!bounds?.width || !bounds?.height) throw new Error("Could not locate the selected map on the scene.");
  const { worldWidth, worldHeight } = mapWorldDimensions(map, bounds);
  const cellWidth = map.grid.dpi * worldWidth / map.image.width;
  const cellHeight = map.grid.dpi * worldHeight / map.image.height;
  const offsetX = map.grid.offset?.x || 0;
  const offsetY = map.grid.offset?.y || 0;
  const shapes = cells.map((cell) => {
    const center = mapPixelToScene(map, {
      x: offsetX + (cell.x + 0.5) * map.grid.dpi,
      y: offsetY + (cell.y + 0.5) * map.grid.dpi,
    }, bounds);
    return buildShape()
      .name(kind === "suggestion" ? "DM Toolbox - possible blocker" : "DM Toolbox - confirmed blocker")
      .shapeType("RECTANGLE")
      .width(cellWidth)
      .height(cellHeight)
      .position(center)
      .rotation(Number(map.rotation) || 0)
      .layer("DRAWING")
      .fillColor(color)
      .fillOpacity(opacity)
      .strokeColor(color)
      .strokeOpacity(0.95)
      .strokeWidth(3)
      .disableHit(true)
      .metadata({ [overlayMetadataKey]: { kind, snapshotId: obstacleSnapshotId } })
      .build();
  });
  await clearOverlay(kind);
  if (shapes.length) await OBR.scene.local.addItems(shapes);
}

function renderObstacleSuggestions() {
  obstaclePanel.hidden = !activeMapId || !sceneReady;
  previewSuggestionsButton.disabled = !obstacleSnapshotId || !obstacleSuggestions.length;
  selectAllObstaclesButton.disabled = !obstacleSnapshotId || !obstacleSuggestions.length;
  confirmObstaclesButton.disabled = !obstacleSnapshotId || !obstacleSuggestions.length;
  suggestionList.replaceChildren();
  if (!obstacleSnapshotId) {
    suggestionList.append(Object.assign(document.createElement("p"), {
      className: "muted", textContent: "Send a map to begin.",
    }));
    return;
  }
  if (!obstacleSuggestions.length) {
    suggestionList.append(Object.assign(document.createElement("p"), {
      className: "muted", textContent: "No candidate cells yet. Run the visual suggestion step.",
    }));
    return;
  }
  const confirmedKeys = new Set(confirmedObstacles.map((cell) => `${cell.x},${cell.y}`));
  for (const cell of obstacleSuggestions) {
    const row = document.createElement("label");
    row.className = "suggestion-row";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.dataset.cellX = cell.x;
    checkbox.dataset.cellY = cell.y;
    checkbox.checked = confirmedKeys.has(`${cell.x},${cell.y}`);
    row.classList.toggle("selected", checkbox.checked);
    const text = document.createElement("span");
    text.textContent = `Cell ${cell.x}, ${cell.y}`;
    const density = document.createElement("small");
    density.textContent = `edges ${Math.round(cell.edge_density * 100)}%`;
    row.append(checkbox, text, density);
    suggestionList.append(row);
  }
  confirmObstaclesButton.textContent = `Confirm checked blockers (${confirmedKeys.size})`;
  suggestionList.querySelectorAll("input").forEach((checkbox) => {
    checkbox.addEventListener("change", () => {
      row.classList.toggle("selected", checkbox.checked);
      const count = suggestionList.querySelectorAll("input:checked").length;
      confirmObstaclesButton.textContent = `Confirm checked blockers (${count})`;
    });
  });
}

function obstacleReviewStorageKey(snapshotId) {
  return `toolbox-obstacle-reviewed-${snapshotId}`;
}

function selectAllObstacleCandidates() {
  suggestionList.querySelectorAll("input[type=checkbox]").forEach((checkbox) => {
    checkbox.checked = true;
    checkbox.closest(".suggestion-row")?.classList.add("selected");
  });
  const count = suggestionList.querySelectorAll("input:checked").length;
  confirmObstaclesButton.textContent = `Confirm checked blockers (${count})`;
}

async function loadObstacleReviewState() {
  try {
    const payload = await apiRequest("/api/battlevision/owlbear-scene");
    const scene = payload.scene;
    if (!scene || scene.map_id !== activeMapId) return;
    const map = sceneMaps.find((item) => item.id === activeMapId);
    if (map) await sceneGeometryForMap(map);
    obstacleSnapshotId = scene.snapshot_id;
    obstacleSuggestions = scene.obstruction_suggestions || [];
    confirmedObstacles = scene.confirmed_obstacles || [];
    renderObstacleSuggestions();
    const reviewComplete = localStorage.getItem(obstacleReviewStorageKey(obstacleSnapshotId)) === "true";
    if (obstacleSuggestions.length && !reviewComplete) {
      await drawCellOverlay(obstacleSuggestions, "suggestion", "#f1a84a", 0.18);
    } else {
      await clearOverlay("suggestion");
    }
    await clearOverlay("confirmed");
    renderTactics();
  } catch (error) {
    setMessage(`Could not load obstacle review: ${error.message}`, "error");
  }
}

async function analyzeObstacleSuggestions() {
  if (!activeMapId) return false;
  analyzeObstaclesButton.disabled = true;
  setMessage("Analyzing map texture for possible blockers...");
  try {
    const result = await apiRequest("/api/battlevision/owlbear-scene/obstacles/suggest", { method: "POST" });
    obstacleSnapshotId = result.snapshot_id;
    obstacleSuggestions = result.suggestions || [];
    confirmedObstacles = result.confirmed_obstacles || [];
    localStorage.removeItem(obstacleReviewStorageKey(obstacleSnapshotId));
    renderObstacleSuggestions();
    await drawCellOverlay(obstacleSuggestions, "suggestion", "#f1a84a", 0.18);
    setMessage(`${obstacleSuggestions.length} possible blocker cell(s) highlighted in orange. Review them, check true blockers, then confirm.`, "success");
    renderTactics();
    return true;
  } catch (error) {
    setMessage(`Could not suggest map obstacles: ${error.message}`, "error");
    return false;
  } finally {
    analyzeObstaclesButton.disabled = false;
  }
}

async function previewObstacleSuggestions() {
  try {
    await drawCellOverlay(obstacleSuggestions, "suggestion", "#f1a84a", 0.18);
    setMessage("Orange boxes are unconfirmed candidates. Confirmed blockers are stored without boxes.");
  } catch (error) {
    setMessage(`Could not draw obstacle suggestions: ${error.message}`, "error");
  }
}

async function saveConfirmedObstacles() {
  if (!obstacleSnapshotId) return;
  const cells = [...suggestionList.querySelectorAll("input:checked")].map((checkbox) => ({
    x: Number(checkbox.dataset.cellX),
    y: Number(checkbox.dataset.cellY),
  }));
  confirmObstaclesButton.disabled = true;
  try {
    const result = await apiRequest("/api/battlevision/owlbear-scene/obstacles", {
      method: "PATCH",
      body: JSON.stringify({ snapshot_id: obstacleSnapshotId, cells }),
    });
    confirmedObstacles = result.confirmed_obstacles || [];
    localStorage.setItem(obstacleReviewStorageKey(obstacleSnapshotId), "true");
    renderObstacleSuggestions();
    await clearOverlay("suggestion");
    await clearOverlay("confirmed");
    renderTactics();
    setMessage(`${confirmedObstacles.length} blocker cell(s) saved. The cell boxes are hidden; range rings show on request.`, "success");
  } catch (error) {
    setMessage(`Could not save confirmed blockers: ${error.message}`, "error");
  } finally {
    confirmObstaclesButton.disabled = false;
  }
}

function cellsCrossed(start, end, blocked) {
  const [startX, startY] = start;
  const [endX, endY] = end;
  let x = Math.floor(startX);
  let y = Math.floor(startY);
  const endCellX = Math.floor(endX);
  const endCellY = Math.floor(endY);
  const dx = endX - startX;
  const dy = endY - startY;
  const stepX = Math.sign(dx);
  const stepY = Math.sign(dy);
  const deltaX = stepX === 0 ? Infinity : Math.abs(1 / dx);
  const deltaY = stepY === 0 ? Infinity : Math.abs(1 / dy);
  let maxX = stepX > 0 ? (Math.floor(startX) + 1 - startX) * deltaX : (startX - Math.floor(startX)) * deltaX;
  let maxY = stepY > 0 ? (Math.floor(startY) + 1 - startY) * deltaY : (startY - Math.floor(startY)) * deltaY;
  const origin = `${x},${y}`;
  const destination = `${endCellX},${endCellY}`;
  const found = new Map();
  const check = (cellX, cellY) => {
    const key = `${cellX},${cellY}`;
    if (key !== origin && key !== destination && blocked.has(key)) found.set(key, [cellX, cellY]);
  };

  // Walk every grid cell touched by the segment. On exact corner crossings,
  // count both side cells too, so a diagonal ray cannot slip past a blocker.
  const maxSteps = Math.abs(endCellX - x) + Math.abs(endCellY - y) + 2;
  for (let steps = 0; steps < maxSteps && (x !== endCellX || y !== endCellY); steps += 1) {
    if (Math.abs(maxX - maxY) < 1e-10) {
      check(x + stepX, y);
      check(x, y + stepY);
      x += stepX;
      y += stepY;
      maxX += deltaX;
      maxY += deltaY;
    } else if (maxX < maxY) {
      x += stepX;
      maxX += deltaX;
    } else {
      y += stepY;
      maxY += deltaY;
    }
    check(x, y);
  }
  return [...found.values()];
}

function segmentsIntersect(a, b, c, d) {
  const orient = (p, q, r) => (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x);
  const onSegment = (p, q, r) => r.x >= Math.min(p.x, q.x) && r.x <= Math.max(p.x, q.x)
    && r.y >= Math.min(p.y, q.y) && r.y <= Math.max(p.y, q.y);
  const o1 = orient(a, b, c); const o2 = orient(a, b, d);
  const o3 = orient(c, d, a); const o4 = orient(c, d, b);
  if (((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0))) return true;
  const epsilon = 1e-6;
  return (Math.abs(o1) <= epsilon && onSegment(a, b, c))
    || (Math.abs(o2) <= epsilon && onSegment(a, b, d))
    || (Math.abs(o3) <= epsilon && onSegment(c, d, a))
    || (Math.abs(o4) <= epsilon && onSegment(c, d, b));
}

function selectedTactics() {
  const source = sceneTokens.find((token) => token.id === tacticsSource.value);
  const targets = [...tacticsTargets.querySelectorAll("input:checked")]
    .map((checkbox) => sceneTokens.find((token) => token.id === checkbox.value))
    .filter((token) => token && token.id !== source?.id);
  return { source, targets };
}

function tacticStatus(source, target, rangeFeet) {
  const distance = Math.max(Math.abs(source.gridX - target.gridX), Math.abs(source.gridY - target.gridY)) * (gridState?.feetPerCell || 5);
  const wallBlocked = sceneWalls.some((wall) => {
    for (let index = 1; index < wall.points.length; index += 1) {
      const first = wallPointToScene(wall, wall.points[index - 1]);
      const second = wallPointToScene(wall, wall.points[index]);
      if (segmentsIntersect(
        { x: source.sceneX, y: source.sceneY },
        { x: target.sceneX, y: target.sceneY },
        first,
        second,
      )) return true;
    }
    return false;
  });
  const blockedKeys = new Set(confirmedObstacles.map((cell) => `${cell.x},${cell.y}`));
  const blockers = cellsCrossed(
    [source.gridCoordX ?? source.gridX + 0.5, source.gridCoordY ?? source.gridY + 0.5],
    [target.gridCoordX ?? target.gridX + 0.5, target.gridCoordY ?? target.gridY + 0.5],
    blockedKeys,
  );
  const withinRange = distance <= rangeFeet;
  const los = wallBlocked ? "blocked by Owlbear wall" : blockers.length ? "blocked by confirmed obstacle" : "clear";
  return { distance, withinRange, inRange: withinRange && los === "clear", los, blockers };
}

function renderTactics() {
  const visible = activeMapId && sceneReady && sceneTokens.length >= 2
    && sceneTokens.every((token) => Number.isFinite(token.gridX) && Number.isFinite(token.gridY));
  tacticsPanel.hidden = !activeMapId || !sceneReady;
  if (!visible) {
    tacticsSource.replaceChildren();
    tacticsTargets.replaceChildren(Object.assign(document.createElement("p"), {
      className: "muted", textContent: "Add at least two named character tokens to check targets.",
    }));
    tacticsResults.replaceChildren(Object.assign(document.createElement("p"), {
      className: "muted", textContent: sceneTokens.length < 2
        ? "Add at least two named character tokens to check targets."
        : "Send or refresh the map so Owlbear positions can be calibrated.",
    }));
    showTacticsButton.disabled = true;
    return;
  }
  tacticsSource.replaceChildren(...sceneTokens.map((token) => new Option(token.name, token.id)));
  if (!sceneTokens.some((token) => token.id === selectedTacticSourceId)) {
    selectedTacticSourceId = sceneTokens[0].id;
    localStorage.setItem("toolbox-tactics-source-id", selectedTacticSourceId);
  }
  tacticsSource.value = selectedTacticSourceId;
  const source = sceneTokens.find((token) => token.id === tacticsSource.value);
  const targets = sceneTokens.filter((token) => token.id !== source?.id);
  for (const target of targets) if (!selectedTacticTargetIds.has(target.id)) selectedTacticTargetIds.add(target.id);
  for (const id of [...selectedTacticTargetIds]) if (!targets.some((token) => token.id === id)) selectedTacticTargetIds.delete(id);
  tacticsTargets.replaceChildren();
  for (const target of targets) {
    const row = document.createElement("label");
    row.className = "target-row";
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.value = target.id;
    checkbox.checked = selectedTacticTargetIds.has(target.id);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) selectedTacticTargetIds.add(target.id);
      else selectedTacticTargetIds.delete(target.id);
      renderTactics();
    });
    row.append(checkbox, document.createTextNode(target.name));
    tacticsTargets.append(row);
  }
  const range = Math.max(0, Number(tacticsRange.value) || 0);
  const { targets: selectedTargets } = selectedTactics();
  tacticsResults.replaceChildren();
  if (!selectedTargets.length) {
    tacticsResults.append(Object.assign(document.createElement("p"), { className: "muted", textContent: "Select one or more targets above." }));
  }
  for (const target of selectedTargets) {
    const result = tacticStatus(source, target, range);
    const row = document.createElement("div");
    row.className = "tactic-row";
    const description = document.createElement("span");
    description.textContent = target.name;
    const status = document.createElement("strong");
    status.textContent = result.los !== "clear"
      ? `${result.distance} ft - ${result.los}`
      : result.withinRange ? `${result.distance} ft - in range, clear sight` : `${result.distance} ft - out of range`;
    status.className = result.los !== "clear" ? "tactic-blocked" : result.withinRange ? "tactic-clear" : "tactic-out";
    const indicator = document.createElement("span");
    indicator.className = `tactic-indicator ${result.inRange ? "is-clear" : "is-blocked"}`;
    indicator.setAttribute("aria-label", result.inRange ? "Clear target" : "Blocked or out of range");
    row.append(indicator, description, status);
    tacticsResults.append(row);
  }
  showTacticsButton.disabled = !selectedTargets.length;
  if (tacticsOverlayEnabled) drawTacticRings().catch((error) => setMessage(`Could not refresh target overlay: ${error.message}`, "error"));
}

async function drawTacticRings() {
  const { source, targets } = selectedTactics();
  if (!source) return clearOverlay("tactics");
  const range = Math.max(0, Number(tacticsRange.value) || 0);
  const rings = [];
  for (const target of targets) {
    const result = tacticStatus(source, target, range);
    const bounds = await OBR.scene.items.getItemBounds([target.id]);
    const fallbackSize = gridState?.dpi || 100;
    const diameter = Math.max(bounds?.width || 0, bounds?.height || 0, fallbackSize) * 1.22;
    const color = result.inRange ? "#34e3a2" : "#ff5874";
    const targetStatus = result.los !== "clear" ? result.los : result.withinRange ? "in range" : "out of range";
    const layers = [
      { scale: 1.25, fill: 0.025, stroke: 0.13, width: 17, label: "glow" },
      { scale: 1.15, fill: 0.04, stroke: 0.35, width: 8, label: "halo" },
      { scale: 1.08, fill: 0.09, stroke: 0.98, width: 3, label: targetStatus },
    ];
    for (const layer of layers) {
      rings.push(await buildShape()
        .name(`${target.name} - ${targetStatus} (${layer.label})`)
        .shapeType("CIRCLE")
        .width(diameter * layer.scale)
        .height(diameter * layer.scale)
        .position({ x: target.sceneX, y: target.sceneY })
        .layer("DRAWING")
        .fillColor(color)
        .fillOpacity(layer.fill)
        .strokeColor(color)
        .strokeOpacity(layer.stroke)
        .strokeWidth(layer.width)
        .disableHit(true)
        .metadata({ [overlayMetadataKey]: { kind: "tactics", snapshotId: obstacleSnapshotId } })
        .build());
    }
  }
  await clearOverlay("tactics");
  if (rings.length) await OBR.scene.local.addItems(rings);
}

function wallPointToScene(wall, point) {
  const radians = (Number(wall.rotation) || 0) * Math.PI / 180;
  const x = point.x * (Number(wall.scale?.x) || 1);
  const y = point.y * (Number(wall.scale?.y) || 1);
  return {
    x: wall.position.x + x * Math.cos(radians) - y * Math.sin(radians),
    y: wall.position.y + x * Math.sin(radians) + y * Math.cos(radians),
  };
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || "");
    reader.onerror = () => reject(new Error("Could not read the map image."));
    reader.readAsDataURL(blob);
  });
}

async function sendMapToBattleVision() {
  const map = sceneMaps.find((item) => item.id === mapSelect.value);
  if (!map || !gridState) {
    setMessage("Choose a map image from the active Owlbear scene first.", "error");
    return false;
  }
  if (!Number.isFinite(map.grid?.dpi) || map.grid.dpi <= 0) {
    setMessage("Owlbear has no grid alignment saved for this map image.", "error");
    return false;
  }
  setMessage("Reading the map image and Owlbear scene data...");
  try {
    const response = await fetch(map.image.url, { mode: "cors" });
    if (!response.ok) throw new Error(`Map image request failed (${response.status}).`);
    const sourceBlob = await response.blob();
    const bitmap = await createImageBitmap(sourceBlob);
    if (bitmap.width * bitmap.height > 50_000_000) {
      bitmap.close();
      throw new Error("The map is over the 50 megapixel analysis limit.");
    }
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    canvas.getContext("2d").drawImage(bitmap, 0, 0);
    bitmap.close();
    let quality = 0.9;
    let encodedBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    while (encodedBlob && encodedBlob.size > 9_500_000 && quality > 0.55) {
      quality -= 0.1;
      encodedBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    }
    if (!encodedBlob) throw new Error("The browser could not encode the map image.");
    if (encodedBlob.size > 10_000_000) {
      throw new Error("This map remains too large after compression (10 MB limit).");
    }
    const imageBase64 = await blobToBase64(encodedBlob);

    const geometry = await sceneGeometryForMap(map);
    const snapshot = {
      scene_name: map.name || "Owlbear scene",
      map_id: map.id,
      image_name: `${map.name || "owlbear-map"}.jpg`,
      image_base64: imageBase64,
      image_grid_dpi: map.grid.dpi,
      image_grid_offset_x: map.grid.offset?.x || 0,
      image_grid_offset_y: map.grid.offset?.y || 0,
      image_width: canvas.width,
      image_height: canvas.height,
      feet_per_cell: gridState.feetPerCell,
      ...geometry,
    };
    const result = await apiRequest("/api/battlevision/owlbear-scene", {
      method: "POST",
      body: JSON.stringify(snapshot),
    });
    await clearOverlay();
    activeMapId = map.id;
    localStorage.setItem("toolbox-active-map-id", map.id);
    obstacleSnapshotId = result.snapshot_id;
    obstacleSuggestions = [];
    confirmedObstacles = [];
    obstaclePanel.hidden = false;
    tacticsPanel.hidden = false;
    renderObstacleSuggestions();
    renderTactics();
    setMessage(
      `Sent ${result.scene_name} to BattleVision - ${result.tokens} tokens - ${result.walls} wall segments. Token positions now follow Owlbear.`,
      "success",
    );
    return true;
  } catch (error) {
    const corsHint = error instanceof TypeError
      ? " The map host may block browser access (CORS); in that case, Owlbear cannot provide its pixels to the CV analyzer."
      : "";
    setMessage(`${error.message}${corsHint}`, "error");
    return false;
  }
}

async function sceneGeometryForMap(map) {
  const bounds = await OBR.scene.items.getItemBounds([map.id]);
  if (!bounds?.width || !bounds?.height) {
    throw new Error("Owlbear did not provide usable map bounds.");
  }
  const tokens = sceneTokens.map((token) => {
    const pixel = scenePointToMapPixel(map, { x: token.sceneX, y: token.sceneY }, bounds);
    const gridX = Math.floor((pixel.x - (map.grid.offset?.x || 0)) / map.grid.dpi);
    const gridY = Math.floor((pixel.y - (map.grid.offset?.y || 0)) / map.grid.dpi);
    token.pixelX = pixel.x;
    token.pixelY = pixel.y;
    token.gridX = gridX;
    token.gridY = gridY;
    token.gridCoordX = (pixel.x - (map.grid.offset?.x || 0)) / map.grid.dpi;
    token.gridCoordY = (pixel.y - (map.grid.offset?.y || 0)) / map.grid.dpi;
    const matchSelect = [...tokenList.querySelectorAll("select")].find(
      (select) => select.dataset.tokenId === token.id,
    );
    return {
      id: token.id,
      name: token.name,
      participant_id: matchSelect?.value || token.participantId || null,
      pixel_x: pixel.x,
      pixel_y: pixel.y,
      grid_x: gridX,
      grid_y: gridY,
    };
  });
  const walls = [];
  for (const wall of sceneWalls) {
    for (let index = 1; index < wall.points.length; index += 1) {
      const first = scenePointToMapPixel(map, wallPointToScene(wall, wall.points[index - 1]), bounds);
      const second = scenePointToMapPixel(map, wallPointToScene(wall, wall.points[index]), bounds);
      walls.push({ x1: first.x, y1: first.y, x2: second.x, y2: second.y });
    }
  }
  return { tokens, walls };
}

async function refreshSceneAndPublishPositions() {
  try {
    await readScene();
    const map = sceneMaps.find((item) => item.id === activeMapId);
    if (!map) return;
    const geometry = await sceneGeometryForMap(map);
    await apiRequest("/api/battlevision/owlbear-scene", {
      method: "PATCH",
      body: JSON.stringify(geometry),
    });
    renderTactics();
  } catch (error) {
    setMessage(`Could not refresh live Owlbear positions: ${error.message}`, "error");
  }
}

function renderEncounterSelect() {
  const previous = encounterSelect.value;
  encounterSelect.replaceChildren();
  if (!encounterList.length) {
    encounterSelect.add(new Option("Create an encounter in DM Toolbox first", ""));
    encounterSelect.disabled = true;
    renderTokens();
    return false;
  }
  encounterSelect.add(new Option("Choose an encounter...", ""));
  for (const encounter of encounterList) {
    encounterSelect.add(
      new Option(`${encounter.name} - Round ${encounter.round}`, encounter.id),
    );
  }
  encounterSelect.disabled = false;
  if (encounterList.some((encounter) => encounter.id === previous)) {
    encounterSelect.value = previous;
  }
  renderTokens();
}

function renderTokens() {
  tokenList.replaceChildren();
  syncButton.disabled = true;
  const encounter = encounterList.find((entry) => entry.id === encounterSelect.value);
  const participants = encounter?.participants || [];

  if (!sceneReady) {
    tokenList.append(Object.assign(document.createElement("p"), {
      className: "muted",
      textContent: "Waiting for an open square-grid scene.",
    }));
    return;
  }
  if (!sceneTokens.length) {
    tokenList.append(Object.assign(document.createElement("p"), {
      className: "muted",
      textContent: "No character-layer tokens found in this scene.",
    }));
    return;
  }
  if (!encounter) {
    tokenList.append(Object.assign(document.createElement("p"), {
      className: "muted",
      textContent: "Choose an encounter to match its combatants.",
    }));
    return;
  }

  const used = new Set();
  for (const token of sceneTokens) {
    const row = document.createElement("label");
    row.className = "token-row";
    const info = document.createElement("span");
    info.className = "token-info";
    info.innerHTML = `<strong></strong><small></small>`;
    info.querySelector("strong").textContent = token.name;
    info.querySelector("small").textContent = `Grid ${token.x}, ${token.y}${Number.isInteger(token.initiative) ? ` - Init ${token.initiative}` : ""}`;

    const select = document.createElement("select");
    select.dataset.tokenId = token.id;
    select.add(new Option("Skip this token", ""));
    const exact = participants.find(
      (participant) => normalize(participant.name) === normalize(token.name),
    );
    for (const participant of participants) {
      const option = new Option(participant.name, participant.id);
      if ((token.participantId || exact?.id) === participant.id && !used.has(participant.id)) {
        option.selected = true;
        token.participantId = participant.id;
        used.add(participant.id);
      }
      select.add(option);
    }
    select.addEventListener("change", () => {
      token.participantId = select.value || null;
      updateSyncState();
    });
    row.append(info, select);
    tokenList.append(row);
  }
  syncButton.disabled = false;
}

function updateSyncState() {
  const assigned = [...tokenList.querySelectorAll("select")]
    .map((select) => select.value)
    .filter(Boolean);
  syncButton.disabled = !sceneReady || !encounterSelect.value || !assigned.length;
}

async function connectToolbox() {
  const url = apiInput.value.trim().replace(/\/$/, "");
  if (!url.startsWith("http://127.0.0.1") && !url.startsWith("http://localhost")) {
    setMessage("For this local prototype, connect to the Toolbox API on this computer.", "error");
    return false;
  }
  try {
    const result = await apiRequest("/api/encounters");
    encounterList = result.encounters;
    renderEncounterSelect();
    setMessage(`Connected to DM Toolbox - ${encounterList.length} encounter(s)`, "success");
    return true;
  } catch (error) {
    setMessage(
      `${error.message}. Start DM Toolbox with python run.py and allow the browser to connect to localhost if prompted.`,
      "error",
    );
    return false;
  }
}

async function startBattleVision() {
  const requestedMapId = mapSelect.value;
  startAnalysisButton.disabled = true;
  startAnalysisButton.textContent = "Connecting and preparing map...";
  try {
    await readScene();
    if (!sceneReady) return;
    if (!sceneMaps.length) {
      setMessage("Add a map image to the Owlbear MAP layer before starting analysis.", "error");
      return;
    }
    if (sceneMaps.length === 1) {
      mapSelect.value = sceneMaps[0].id;
    } else if (sceneMaps.some((map) => map.id === requestedMapId)) {
      mapSelect.value = requestedMapId;
    } else if (!sceneMaps.some((map) => map.id === mapSelect.value)) {
      setMessage("Choose which map to analyze. The selected map will be uploaded with obstacle suggestions.", "error");
      mapPicker.hidden = false;
      return;
    }
    const connected = await connectToolbox();
    if (!connected) return;
    const uploaded = await sendMapToBattleVision();
    if (!uploaded) return;
    const analyzed = await analyzeObstacleSuggestions();
    if (analyzed) {
      setMessage("Map ready. Review the highlighted candidates and confirm only real blockers.", "success");
    }
  } catch (error) {
    setMessage(`Could not prepare BattleVision: ${error.message}`, "error");
  } finally {
    startAnalysisButton.disabled = false;
    startAnalysisButton.textContent = "Connect, upload map and suggest blockers";
  }
}

async function refreshAll() {
  setMessage("");
  try {
    await readScene();
    const result = await apiRequest("/api/encounters");
    encounterList = result.encounters;
    renderEncounterSelect();
    if (activeMapId) await loadObstacleReviewState();
  } catch (error) {
    setMessage(error.message, "error");
  }
}

async function syncPositions() {
  const encounterId = encounterSelect.value;
  const encounter = encounterList.find((entry) => entry.id === encounterId);
  if (!encounter || !gridState) return;

  const selections = [...tokenList.querySelectorAll("select")]
    .map((select) => ({ token: sceneTokens.find((entry) => entry.id === select.dataset.tokenId), participantId: select.value }))
    .filter((entry) => entry.token && entry.participantId);
  const participantIds = selections.map((entry) => entry.participantId);
  if (new Set(participantIds).size !== participantIds.length) {
    setMessage("Each encounter combatant can be matched to only one token.", "error");
    return;
  }
  if (!selections.length) {
    setMessage("Match at least one token to an encounter combatant.", "error");
    return;
  }
  for (const { token, participantId } of selections) {
    token.participantId = participantId;
  }

  syncButton.disabled = true;
  let updated = 0;
  try {
    for (const { token, participantId } of selections) {
      await apiRequest(
        `/api/encounters/${encounterId}/participants/${participantId}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            map_position: {
              x: token.x,
              y: token.y,
              feet_per_cell: gridState.feetPerCell,
              grid_type: "square",
            },
            ...(Number.isInteger(token.initiative) ? { initiative: token.initiative } : {}),
          }),
        },
      );
      updated += 1;
    }
    const activeMap = sceneMaps.find((item) => item.id === activeMapId);
    if (activeMap) {
      await apiRequest("/api/battlevision/owlbear-scene", {
        method: "PATCH",
        body: JSON.stringify(await sceneGeometryForMap(activeMap)),
      });
    }
    setMessage(`Synced ${updated} position(s) to "${encounter.name}".`, "success");
    await refreshAll();
    encounterSelect.value = encounterId;
    renderTokens();
  } catch (error) {
    setMessage(`Synced ${updated} position(s) before the error: ${error.message}`, "error");
  } finally {
    updateSyncState();
  }
}

$("#refresh").addEventListener("click", refreshAll);
$("#sync").addEventListener("click", syncPositions);
startAnalysisButton.addEventListener("click", startBattleVision);
mapSelect.addEventListener("change", async () => {
  if (mapSelect.value === activeMapId) return;
  activeMapId = null;
  localStorage.removeItem("toolbox-active-map-id");
  obstacleSnapshotId = null;
  obstacleSuggestions = [];
  confirmedObstacles = [];
  obstaclePanel.hidden = true;
  tacticsPanel.hidden = true;
  try { await clearOverlay(); } catch (error) { setMessage("Could not clear the previous map overlay.", "error"); }
});
analyzeObstaclesButton.addEventListener("click", analyzeObstacleSuggestions);
previewSuggestionsButton.addEventListener("click", previewObstacleSuggestions);
selectAllObstaclesButton.addEventListener("click", selectAllObstacleCandidates);
confirmObstaclesButton.addEventListener("click", saveConfirmedObstacles);
$("#hide-overlay").addEventListener("click", async () => {
  try {
    await clearOverlay();
    setMessage("Toolbox overlays hidden. Confirmed blocker choices are still saved for this map.");
  } catch (error) {
    setMessage("Could not hide the toolbox overlay.", "error");
  }
});
$("#show-tactics").addEventListener("click", async () => {
  tacticsOverlayEnabled = true;
  try {
    await drawTacticRings();
    setMessage("Green rings mark targets in range with clear sight. Red rings mark targets blocked by obstacles or outside the selected range.", "success");
  } catch (error) {
    setMessage("Could not draw target lines.", "error");
  }
});
tacticsSource.addEventListener("change", () => {
  selectedTacticSourceId = tacticsSource.value;
  localStorage.setItem("toolbox-tactics-source-id", selectedTacticSourceId);
  selectedTacticTargetIds = new Set();
  renderTactics();
});
tacticsRange.addEventListener("input", () => renderTactics());
encounterSelect.addEventListener("change", renderTokens);
window.addEventListener("toolbox-encounters-loaded", (event) => {
  encounterList = event.detail || [];
  renderEncounterSelect();
});
OBR.onReady(async () => {
  window.__toolboxOwlbearReady = true;
  delete window.__toolboxOwlbearDiagnostic;
  $("#scene-status").textContent = "Owlbear connected - checking the open scene...";
  // Subscribe before any network calls. The scene can become ready while the
  // Toolbox API request is in flight, and registering afterward misses it.
  OBR.scene.onReadyChange((ready) => {
    if (ready) {
      readScene().catch((error) => {
        setSceneUnavailable(`Could not read the Owlbear scene: ${error.message}`);
      });
    } else {
      setSceneUnavailable("Owlbear is connected; waiting for an open scene.");
    }
  });
  OBR.scene.items.onChange(() => {
    if (!activeMapId || !sceneReady) return;
    clearTimeout(movementTimer);
    movementTimer = setTimeout(refreshSceneAndPublishPositions, 350);
  });
  try {
    await readScene();
  } catch (error) {
    setSceneUnavailable(`Could not initialize Owlbear scene access: ${error.message}`);
    setMessage(`Owlbear could not initialize the extension: ${error.message}`, "error");
  }
});
