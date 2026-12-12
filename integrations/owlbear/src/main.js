import OBR from "@owlbear-rodeo/sdk";

const $ = (selector) => document.querySelector(selector);
const apiInput = $("#api-url");
const encounterSelect = $("#encounter");
const tokenList = $("#tokens");
const syncButton = $("#sync");
const mapSelect = $("#map-image");
const sendMapButton = $("#send-map");
const message = $("#message");

window.__toolboxOwlbearScriptLoaded = true;
window.__toolboxOwlbearAvailable = OBR.isAvailable;
$("#scene-status").textContent = OBR.isAvailable
  ? "SDK loaded · waiting for Owlbear handshake…"
  : "SDK loaded · Owlbear room reference is missing.";

let sceneTokens = [];
let encounterList = [];
let gridState = null;
let sceneMaps = [];
let sceneWalls = [];
let sceneReady = false;
let activeMapId = localStorage.getItem("toolbox-active-map-id");
let movementTimer = null;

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
  sendMapButton.disabled = true;
  $("#scene-status").textContent = reason;
  $("#grid-status").textContent = "Open an Owlbear scene with a square grid.";
  renderTokens();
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
    (item) => item.layer === "CHARACTER" && item.position && item.name,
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
        name: item.name,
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
    mapSelect.add(new Option("Choose a map image…", ""));
    for (const map of sceneMaps) {
      mapSelect.add(new Option(map.name || "Map image", map.id));
    }
    mapSelect.disabled = false;
  } else {
    mapSelect.add(new Option("No map image found in the MAP layer", ""));
    mapSelect.disabled = true;
  }
  sendMapButton.disabled = !sceneMaps.some((map) => map.grid?.dpi > 0);
  gridState = { dpi, feetPerCell, measurement, scale: scale?.raw || "unknown" };
  $("#scene-status").textContent = `Connected · ${characters.length} character token(s) · ${sceneMaps.length} map image(s)`;
  $("#grid-status").textContent = `Square grid · ${gridState.scale} per cell · Owlbear measurement: ${measurement.toLowerCase()}`;
  renderTokens();
}

function scenePointToMapPixel(map, point, bounds) {
  const radians = (Number(map.rotation) || 0) * Math.PI / 180;
  const cosine = Math.abs(Math.cos(radians));
  const sine = Math.abs(Math.sin(radians));
  const center = bounds.center;
  const dx = point.x - center.x;
  const dy = point.y - center.y;
  const localX = dx * Math.cos(radians) + dy * Math.sin(radians);
  const localY = -dx * Math.sin(radians) + dy * Math.cos(radians);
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
  return {
    x: ((localX + worldWidth / 2) / worldWidth) * map.image.width,
    y: ((localY + worldHeight / 2) / worldHeight) * map.image.height,
  };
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
    return;
  }
  if (!Number.isFinite(map.grid?.dpi) || map.grid.dpi <= 0) {
    setMessage("Owlbear has no grid alignment saved for this map image.", "error");
    return;
  }
  sendMapButton.disabled = true;
  setMessage("Reading the map image and Owlbear scene data…");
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
    activeMapId = map.id;
    localStorage.setItem("toolbox-active-map-id", map.id);
    setMessage(
      `Sent ${result.scene_name} to BattleVision · ${result.tokens} tokens · ${result.walls} wall segments. Token positions now follow Owlbear.`,
      "success",
    );
  } catch (error) {
    const corsHint = error instanceof TypeError
      ? " The map host may block browser access (CORS); in that case, Owlbear cannot provide its pixels to the CV analyzer."
      : "";
    setMessage(`${error.message}${corsHint}`, "error");
  } finally {
    sendMapButton.disabled = !sceneMaps.some((item) => item.grid?.dpi > 0);
  }
}

async function sceneGeometryForMap(map) {
  const bounds = await OBR.scene.items.getItemBounds([map.id]);
  if (!bounds?.width || !bounds?.height) {
    throw new Error("Owlbear did not provide usable map bounds.");
  }
  const tokens = sceneTokens.map((token) => {
    const pixel = scenePointToMapPixel(map, { x: token.sceneX, y: token.sceneY }, bounds);
    const matchSelect = [...tokenList.querySelectorAll("select")].find(
      (select) => select.dataset.tokenId === token.id,
    );
    return {
      id: token.id,
      name: token.name,
      participant_id: matchSelect?.value || token.participantId || null,
      pixel_x: pixel.x,
      pixel_y: pixel.y,
      grid_x: Math.floor((pixel.x - (map.grid.offset?.x || 0)) / map.grid.dpi),
      grid_y: Math.floor((pixel.y - (map.grid.offset?.y || 0)) / map.grid.dpi),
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
    await apiRequest("/api/battlevision/owlbear-scene", {
      method: "PATCH",
      body: JSON.stringify(await sceneGeometryForMap(map)),
    });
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
    return;
  }
  encounterSelect.add(new Option("Choose an encounter…", ""));
  for (const encounter of encounterList) {
    encounterSelect.add(
      new Option(`${encounter.name} · Round ${encounter.round}`, encounter.id),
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
    info.querySelector("small").textContent = `Grid ${token.x}, ${token.y}${Number.isInteger(token.initiative) ? ` · Init ${token.initiative}` : ""}`;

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
    return;
  }
  try {
    const result = await apiRequest("/api/encounters");
    encounterList = result.encounters;
    renderEncounterSelect();
    setMessage(`Connected to DM Toolbox · ${encounterList.length} encounter(s)`, "success");
  } catch (error) {
    setMessage(
      `${error.message}. Start DM Toolbox with python run.py and allow the browser to connect to localhost if prompted.`,
      "error",
    );
  }
}

async function refreshAll() {
  setMessage("");
  try {
    await readScene();
    const result = await apiRequest("/api/encounters");
    encounterList = result.encounters;
    renderEncounterSelect();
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
    setMessage(`Synced ${updated} position(s) to “${encounter.name}”.`, "success");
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
sendMapButton.addEventListener("click", sendMapToBattleVision);
encounterSelect.addEventListener("change", renderTokens);
window.addEventListener("toolbox-encounters-loaded", (event) => {
  encounterList = event.detail || [];
  renderEncounterSelect();
});
OBR.onReady(async () => {
  window.__toolboxOwlbearReady = true;
  delete window.__toolboxOwlbearDiagnostic;
  $("#scene-status").textContent = "Owlbear connected · checking the open scene…";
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
    await connectToolbox();
  } catch (error) {
    setSceneUnavailable(`Could not initialize Owlbear scene access: ${error.message}`);
    setMessage(`Owlbear could not initialize the extension: ${error.message}`, "error");
  }
});
