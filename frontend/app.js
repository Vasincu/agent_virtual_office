// ============================================================================
// app.js — Motorul de simulare autonomă Multi-Agent, Dialoguri, Handoff fizic
//          pe grila A*, Cameră interactivă & sincronizare WebSocket
// ============================================================================
(() => {
const canvas = document.getElementById("officeCanvas");
const ctx = canvas.getContext("2d");

const {
  WORLD_W,
  WORLD_H,
  WORKSTATIONS,
  OFFICE_SPOTS,
  STATIC_PROPS,
  isoCenterToWorld,
  findPath,
  drawFloorAndWalls,
  drawStaticProp,
  drawWorkstationDesk,
  drawDeskChair,
} = window.OfficeMap;

const { CHARACTER_PROFILES, drawAgentCharacter } = window.OfficeSprites;

// Buffer offscreen pixel-art (640x400 -> scalat crisp pe canvas-ul 1280x800)
const worldCanvas = document.createElement("canvas");
worldCanvas.width = WORLD_W;
worldCanvas.height = WORLD_H;
const wctx = worldCanvas.getContext("2d");

const outputs = {};
let selectedAgent = "brainstorm";

// Cameră cu suport de zoom și pan ușor
const camera = {
  zoom: 1.12,
  panX: 0,
  panY: 6,
  isDragging: false,
  dragStartX: 0,
  dragStartY: 0,
  movedDuringDrag: false,
};

// Replici naturale de dialog față-în-față între colegi când biroul e liber
const COLLEAGUE_DIALOGUES = [
  {
    from: "brainstorm",
    to: "ideas",
    q: "Maya, ce zici de o arhitectură event-driven azi?",
    a: "Sună excelent, Alex! O trec pe lista de concepte! ✨",
  },
  {
    from: "ideas",
    to: "planner",
    q: "Vlad, ai văzut prototipul scos la imprimanta 3D?",
    a: "Da! Îl includem în planul următorului sprint! 📐",
  },
  {
    from: "planner",
    to: "coder",
    q: "Radu, îți pregătesc pașii clar ca să meargă șnur.",
    a: "Super, Vlad! Așa scriu codul de două ori mai repede! ⚡",
  },
  {
    from: "reviewer",
    to: "coder",
    q: "Radu, azi verific toate validările de input! 😉",
    a: "Stai liniștită, Elena, pun teste pe fiecare funcție! 😄",
  },
  {
    from: "messenger",
    to: "brainstorm",
    q: "Beep-boop! Aveți vești proaspete pentru echipă? 🤖",
    a: "Imediat ce vine următoarea comandă, Robo!",
  },
  {
    from: "coder",
    to: "reviewer",
    q: "Elena, bem o cafea înainte de code-review?",
    a: "Clar! Un espresso bun prinde mereu bine ☕",
  },
  {
    from: "messenger",
    to: "ideas",
    q: "Canalele de mesaje sunt 100% online! 📱",
    a: "Perfect, Robo-Msg, abia aștept următorul proiect!",
  },
  {
    from: "brainstorm",
    to: "planner",
    q: "Am schițat o diagramă nouă pe whiteboard!",
    a: "Mă duc imediat să arunc o privire pe ea!",
  },
];

// Starea completă a fiecărui agent pe grilă
const agents = {};
WORKSTATIONS.forEach((ws, idx) => {
  const startWorld = isoCenterToWorld(ws.chairTile.col, ws.chairTile.row);
  agents[ws.id] = {
    id: ws.id,
    ws,
    status: "idle", // idle | working | angry | done
    activityLabel: "La birou",
    col: ws.chairTile.col,
    row: ws.chairTile.row,
    wx: startWorld.x,
    wy: startWorld.y,
    facing: ws.facing,
    pose: "seated_desk", // seated_desk | seated_sofa | walking | standing
    walkPhase: idx * 1.1,
    speed: 3.5, // celule pe secundă
    path: [],
    onArrival: null,
    heldItem: null, // null | "coffee" | "folder" | "bug_report" | "phone"
    coffeeExpireAt: 0,
    busyMode: "none", // "none" | "idle_routine" | "handoff" | "returning_work"
    nextIdleAt: performance.now() + 900 + idx * 1700,
    idleWaitTimer: null,
    bubble: null, // { text, kind: "talk"|"shout"|"angry", until }
  };
});

// Animații scurte de predare a dosarului peste birou
const flyingTransfers = [];

// Jurnalul vizual din panoul dreapta
function addFeedLog(text, kind = "chat") {
  const feed = document.getElementById("activityFeed");
  if (!feed) return;
  const now = new Date();
  const hh = String(now.getHours()).padStart(2, "0");
  const mm = String(now.getMinutes()).padStart(2, "0");
  const ss = String(now.getSeconds()).padStart(2, "0");

  const item = document.createElement("div");
  item.className = `feed-item ${kind}`;
  item.innerHTML = `<span class="feed-time">[${hh}:${mm}:${ss}]</span>${escapeHtml(text)}`;
  feed.prepend(item);

  while (feed.children.length > 40) {
    feed.removeChild(feed.lastChild);
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function setBubble(agentId, text, durationMs = 3200, kind = "talk") {
  const ag = agents[agentId];
  if (!ag) return;
  ag.bubble = {
    text,
    kind,
    until: performance.now() + durationMs,
  };
}

function clearIdleTimers(ag) {
  if (ag.idleWaitTimer) {
    clearTimeout(ag.idleWaitTimer);
    ag.idleWaitTimer = null;
  }
}

function facingBetween(fromCol, fromRow, toCol, toRow) {
  const dc = toCol - fromCol;
  const dr = toRow - fromRow;
  if (Math.abs(dc) >= Math.abs(dr)) {
    return dc < 0 ? "NW" : "SE";
  }
  return dr < 0 ? "NE" : "SW";
}

// Trimite agentul pe traseul A* până la (goalCol, goalRow) ocolind toate birourile
function walkAgentTo(ag, goalCol, goalRow, speed, onArrival) {
  clearIdleTimers(ag);
  const startC = Math.round(ag.col);
  const startR = Math.round(ag.row);

  if (startC === goalCol && startR === goalRow) {
    ag.path = [];
    ag.col = goalCol;
    ag.row = goalRow;
    const p = isoCenterToWorld(goalCol, goalRow);
    ag.wx = p.x;
    ag.wy = p.y;
    if (onArrival) onArrival();
    return;
  }

  const path = findPath(startC, startR, goalCol, goalRow, ag.id);
  if (path.length === 0) {
    // Dacă ținta e temporar ocupată, rămâne pe loc și execută callback-ul în siguranță
    if (onArrival) onArrival();
    return;
  }

  ag.pose = "walking";
  ag.speed = speed;
  ag.path = path;
  ag.onArrival = onArrival || null;
}

// Trimite agentul înapoi la scaunul propriului birou
function sendAgentToOwnDesk(ag, fast = false, afterSit = null) {
  const { col, row } = ag.ws.chairTile;
  walkAgentTo(ag, col, row, fast ? 5.0 : 3.5, () => {
    ag.pose = "seated_desk";
    ag.facing = ag.ws.facing;
    ag.activityLabel = ag.status === "working" ? "Lucrează la monitor 💻" : "La birou";
    updateInspectorSubtitle();
    if (afterSit) afterSit();
  });
}

// ============================================================================
// Comportament Autonom în starea `idle` (Cafea, Canapea, Plimbare, Dialoguri!)
// ============================================================================
function maybeTriggerIdleBehavior(ag, now) {
  if (ag.status !== "idle") return;
  if (ag.busyMode !== "none") return;
  if (ag.path.length > 0) return;
  if (now < ag.nextIdleAt) return;

  const roll = Math.random();

  if (roll < 0.30) {
    // 1. Merge la automatul de cafea și ia o ceașcă aburindă în mână!
    const spot = OFFICE_SPOTS.coffeeQueue[Math.floor(Math.random() * OFFICE_SPOTS.coffeeQueue.length)];
    ag.busyMode = "idle_routine";
    ag.activityLabel = "Merge la automatul de cafea ☕";
    setBubble(ag.id, "Merg să-mi fac o cafea caldă ☕", 2600, "talk");
    updateInspectorSubtitle();

    walkAgentTo(ag, spot.col, spot.row, 3.4, () => {
      ag.pose = "standing";
      ag.facing = spot.facing;
      ag.activityLabel = "Prepară un espresso ☕";
      setBubble(ag.id, "Se prepară espresso-ul... mmm!", 2200, "talk");
      updateInspectorSubtitle();

      ag.idleWaitTimer = setTimeout(() => {
        if (ag.status !== "idle" || ag.busyMode !== "idle_routine") return;
        ag.heldItem = "coffee";
        ag.coffeeExpireAt = performance.now() + 16000;
        const prof = CHARACTER_PROFILES[ag.id];
        addFeedLog(`${prof.name} (${ag.ws.label}) și-a luat o cafea proaspătă ☕`, "chat");

        // Cu cafeaua în mână, fie merge la canapea, fie revine la birou
        if (Math.random() < 0.55) {
          goRelaxOnSofa(ag);
        } else {
          ag.activityLabel = "Se întoarce cu cafeaua la birou ☕";
          sendAgentToOwnDesk(ag, false, () => {
            ag.busyMode = "none";
            ag.nextIdleAt = performance.now() + 6500 + Math.random() * 6000;
          });
        }
      }, 2100);
    });
  } else if (roll < 0.56) {
    // 2. Merge la un coleg și poartă un dialog real față în față!
    const candidates = COLLEAGUE_DIALOGUES.filter(
      (d) => d.from === ag.id && agents[d.to] && agents[d.to].busyMode !== "handoff"
    );
    const chosen =
      candidates.length > 0
        ? candidates[Math.floor(Math.random() * candidates.length)]
        : null;

    if (chosen) {
      const targetAg = agents[chosen.to];
      const visitSpot = targetAg.ws.visitorTile;
      ag.busyMode = "idle_routine";
      ag.activityLabel = `Merge să discute cu ${CHARACTER_PROFILES[targetAg.id].name}`;
      updateInspectorSubtitle();

      walkAgentTo(ag, visitSpot.col, visitSpot.row, 3.5, () => {
        ag.pose = "standing";
        ag.facing = facingBetween(ag.col, ag.row, targetAg.col, targetAg.row);
        if (targetAg.pose === "standing") {
          targetAg.facing = facingBetween(targetAg.col, targetAg.row, ag.col, ag.row);
        }

        setBubble(ag.id, chosen.q, 3200, "talk");
        addFeedLog(`${CHARACTER_PROFILES[ag.id].name}: „${chosen.q}”`, "chat");

        ag.idleWaitTimer = setTimeout(() => {
          if (ag.status !== "idle" || ag.busyMode !== "idle_routine") return;
          setBubble(targetAg.id, chosen.a, 3200, "talk");
          addFeedLog(`${CHARACTER_PROFILES[targetAg.id].name}: „${chosen.a}”`, "chat");

          ag.idleWaitTimer = setTimeout(() => {
            if (ag.status !== "idle" || ag.busyMode !== "idle_routine") return;
            sendAgentToOwnDesk(ag, false, () => {
              ag.busyMode = "none";
              ag.nextIdleAt = performance.now() + 7000 + Math.random() * 6000;
            });
          }, 2600);
        }, 1800);
      });
    } else {
      ag.nextIdleAt = now + 3000;
    }
  } else if (roll < 0.78) {
    // 3. Merge în zona de Lounge pe canapea
    ag.busyMode = "idle_routine";
    goRelaxOnSofa(ag);
  } else {
    // 4. Se plimbă prin birou (Whiteboard / Bibliotecă / Servere / Imprimantă 3D / Cub)
    const poi = OFFICE_SPOTS.poi[Math.floor(Math.random() * OFFICE_SPOTS.poi.length)];
    ag.busyMode = "idle_routine";
    ag.activityLabel = "Se plimbă prin birou";
    updateInspectorSubtitle();

    walkAgentTo(ag, poi.col, poi.row, 3.3, () => {
      ag.pose = "standing";
      ag.facing = poi.facing;
      setBubble(ag.id, poi.line, 3000, "talk");

      ag.idleWaitTimer = setTimeout(() => {
        if (ag.status !== "idle" || ag.busyMode !== "idle_routine") return;
        sendAgentToOwnDesk(ag, false, () => {
          ag.busyMode = "none";
          ag.nextIdleAt = performance.now() + 6000 + Math.random() * 6500;
        });
      }, 2800);
    });
  }
}

function goRelaxOnSofa(ag) {
  // Alegem un loc liber pe canapea
  const freeSeats = OFFICE_SPOTS.sofaSeats.filter(
    (s) => !Object.values(agents).some((other) => other.id !== ag.id && Math.round(other.col) === s.col && Math.round(other.row) === s.row)
  );
  const seat =
    freeSeats.length > 0
      ? freeSeats[Math.floor(Math.random() * freeSeats.length)]
      : OFFICE_SPOTS.loungeStand[0];

  ag.activityLabel = "Merge la canapea în Lounge 🛋️";
  updateInspectorSubtitle();

  walkAgentTo(ag, seat.col, seat.row, 3.3, () => {
    const isSofaTile = seat.row === 2 && seat.col >= 14 && seat.col <= 16;
    ag.pose = isSofaTile ? "seated_sofa" : "standing";
    ag.facing = seat.facing;
    ag.activityLabel = "Pauză pe canapea 🛋️";
    setBubble(
      ag.id,
      ag.heldItem === "coffee" ? "Cafea bună și 2 minute de relaxare ☕" : "Pauză scurtă pe canapea!",
      3000,
      "talk"
    );
    updateInspectorSubtitle();

    ag.idleWaitTimer = setTimeout(() => {
      if (ag.status !== "idle" || ag.busyMode !== "idle_routine") return;
      sendAgentToOwnDesk(ag, false, () => {
        ag.busyMode = "none";
        ag.nextIdleAt = performance.now() + 7000 + Math.random() * 6000;
      });
    }, 4200);
  });
}

// ============================================================================
// Predarea fizică a documentului / dosarului (Handoff între agenți!)
// ============================================================================
function executePhysicalHandoff(fromId, toId, summary, handoffId) {
  const fromAg = agents[fromId];
  const toAg = agents[toId];
  if (!fromAg || !toAg) return;

  clearIdleTimers(fromAg);
  fromAg.busyMode = "handoff";
  const isBug = /bug|eroare|problem|refăcut/i.test(summary);
  fromAg.heldItem = isBug ? "bug_report" : "folder";
  fromAg.activityLabel = `Duce «${summary}» la ${toAg.ws.label} 📁`;
  updateInspectorSubtitle();

  // Dacă destinatarul era la cafea sau pe canapea, se întoarce rapid la biroul lui să primească dosarul!
  if (toAg.pose !== "seated_desk") {
    clearIdleTimers(toAg);
    toAg.busyMode = "returning_work";
    setBubble(toAg.id, "Vin acum la birou să preiau dosarul!", 2200, "talk");
    sendAgentToOwnDesk(toAg, true, () => {
      if (toAg.busyMode === "returning_work") toAg.busyMode = "none";
    });
  } else {
    setBubble(toAg.id, `Te aștept cu documentul, ${CHARACTER_PROFILES[fromId].name}!`, 2200, "talk");
  }

  const targetTile = toAg.ws.visitorTile;
  walkAgentTo(fromAg, targetTile.col, targetTile.row, 5.0, () => {
    fromAg.pose = "standing";
    fromAg.facing = facingBetween(fromAg.col, fromAg.row, toAg.ws.chairTile.col, toAg.ws.chairTile.row);

    // Animație scurtă a mapei înmânate peste birou
    const pStart = { x: fromAg.wx, y: fromAg.wy - 14 };
    const pEnd = isoCenterToWorld(toAg.ws.chairTile.col, toAg.ws.chairTile.row);
    flyingTransfers.push({
      x0: pStart.x,
      y0: pStart.y,
      x1: pEnd.x,
      y1: pEnd.y - 14,
      isBug,
      start: performance.now(),
      duration: 520,
    });

    addFeedLog(
      `📁 ${fromAg.ws.label} i-a înmânat «${summary}» lui ${toAg.ws.label}`,
      "handoff"
    );

    setTimeout(() => {
      fromAg.heldItem = null;
      setBubble(toAg.id, `Am primit «${summary}»! Trec la treabă! 🚀`, 2500, "talk");

      // Confirmăm pe WebSocket că predarea fizică s-a încheiat -> următorul agent pornește exact acum!
      if (handoffId && ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "handoff_complete", handoff_id: handoffId }));
      }

      // După predarea documentului, agentul se întoarce la biroul lui sau ia o pauză de cafea!
      fromAg.status = "done";
      if (Math.random() < 0.45) {
        fromAg.status = "idle";
        fromAg.busyMode = "idle_routine";
        const cSpot = OFFICE_SPOTS.coffeeQueue[0];
        setBubble(fromAg.id, "Mi-am terminat partea, iau o cafea! ☕", 2600, "talk");
        walkAgentTo(fromAg, cSpot.col, cSpot.row, 3.6, () => {
          fromAg.pose = "standing";
          fromAg.facing = cSpot.facing;
          fromAg.heldItem = "coffee";
          fromAg.coffeeExpireAt = performance.now() + 14000;
          setTimeout(() => {
            if (fromAg.busyMode !== "idle_routine") return;
            sendAgentToOwnDesk(fromAg, false, () => {
              fromAg.busyMode = "none";
              fromAg.nextIdleAt = performance.now() + 8000;
            });
          }, 1600);
        });
      } else {
        sendAgentToOwnDesk(fromAg, false, () => {
          fromAg.busyMode = "none";
          fromAg.nextIdleAt = performance.now() + 7500;
        });
      }
    }, 520);
  });
}

// ============================================================================
// Actualizare Fizică & Mișcare pe Cadru (60 FPS)
// ============================================================================
let lastFrameTime = performance.now();

function updateSimulation(now) {
  const dt = Math.min(0.08, (now - lastFrameTime) / 1000);
  lastFrameTime = now;

  for (const ag of Object.values(agents)) {
    // Expirare ceașcă de cafea după un timp
    if (ag.heldItem === "coffee" && now > ag.coffeeExpireAt) {
      ag.heldItem = null;
    }

    // Urmărire traseu A* celulă cu celulă
    if (ag.path.length > 0) {
      const nextNode = ag.path[0];
      const targetWorld = isoCenterToWorld(nextNode.col, nextNode.row);

      ag.facing = facingBetween(ag.col, ag.row, nextNode.col, nextNode.row);

      const dCol = nextNode.col - ag.col;
      const dRow = nextNode.row - ag.row;
      const distTiles = Math.hypot(dCol, dRow);
      const stepTiles = ag.speed * dt;

      ag.walkPhase += dt * ag.speed * 4.2;

      if (distTiles <= stepTiles) {
        ag.col = nextNode.col;
        ag.row = nextNode.row;
        ag.wx = targetWorld.x;
        ag.wy = targetWorld.y;
        ag.path.shift();

        if (ag.path.length === 0) {
          const cb = ag.onArrival;
          ag.onArrival = null;
          if (cb) cb();
        }
      } else {
        ag.col += (dCol / distTiles) * stepTiles;
        ag.row += (dRow / distTiles) * stepTiles;
        const interpWorld = isoCenterToWorld(ag.col, ag.row);
        ag.wx = interpWorld.x;
        ag.wy = interpWorld.y;
      }
    } else {
      maybeTriggerIdleBehavior(ag, now);
    }
  }
}

// ============================================================================
// Randarea Completă a Scenei (World Pixel Buffer + UI Crisp pe Canvas)
// ============================================================================
function getCanvasTransform() {
  const baseScale = Math.min(canvas.width / WORLD_W, canvas.height / WORLD_H);
  const scale = baseScale * camera.zoom;
  const offsetX = (canvas.width - WORLD_W * scale) / 2 + camera.panX;
  const offsetY = (canvas.height - WORLD_H * scale) / 2 + camera.panY;
  return { scale, offsetX, offsetY };
}

function worldToCanvas(wx, wy) {
  const { scale, offsetX, offsetY } = getCanvasTransform();
  return {
    x: offsetX + wx * scale,
    y: offsetY + wy * scale,
  };
}

function canvasToWorld(cx, cy) {
  const { scale, offsetX, offsetY } = getCanvasTransform();
  return {
    wx: (cx - offsetX) / scale,
    wy: (cy - offsetY) / scale,
  };
}

function renderScene(now) {
  updateSimulation(now);

  // 1. Desenăm podeaua și pereții pe worldCanvas (640x400 pixel-art)
  wctx.imageSmoothingEnabled = false;
  drawFloorAndWalls(wctx, now, selectedAgent);

  // 2. Construim lista Z-sorted (Painter's Algorithm după adâncimea col + row)
  const renderables = [];

  for (const prop of STATIC_PROPS) {
    renderables.push({
      depth: prop.anchor.col + prop.anchor.row,
      draw: () => drawStaticProp(wctx, prop, now, agents),
    });
  }

  for (const ws of WORKSTATIONS) {
    const midCol = (ws.deskTiles[0].col + ws.deskTiles[1].col) / 2;
    const midRow = (ws.deskTiles[0].row + ws.deskTiles[1].row) / 2;
    const st = agents[ws.id].status;

    renderables.push({
      depth: midCol + midRow,
      draw: () => drawWorkstationDesk(wctx, ws, st, now, selectedAgent === ws.id),
    });

    // Scaunul postului de lucru (desenat chiar înaintea personajului așezat pe el)
    renderables.push({
      depth: ws.chairTile.col + ws.chairTile.row - 0.08,
      draw: () => drawDeskChair(wctx, ws),
    });
  }

  for (const ag of Object.values(agents)) {
    renderables.push({
      depth: ag.col + ag.row + 0.05,
      draw: () => drawAgentCharacter(wctx, ag.id, ag, now, selectedAgent === ag.id),
    });
  }

  renderables.sort((a, b) => a.depth - b.depth);
  for (const item of renderables) {
    item.draw();
  }

  // Animație predare dosar peste birou (pe worldCanvas)
  for (let i = flyingTransfers.length - 1; i >= 0; i--) {
    const tr = flyingTransfers[i];
    const t = (now - tr.start) / tr.duration;
    if (t >= 1) {
      flyingTransfers.splice(i, 1);
      continue;
    }
    const fx = tr.x0 + (tr.x1 - tr.x0) * t;
    const fy = tr.y0 + (tr.y1 - tr.y0) * t - Math.sin(t * Math.PI) * 10;
    wctx.fillStyle = tr.isBug ? "#ef4444" : "#facc15";
    wctx.fillRect(Math.round(fx - 4), Math.round(fy - 3), 8, 6);
    wctx.fillStyle = "#f8fafc";
    wctx.fillRect(Math.round(fx - 3), Math.round(fy - 4), 6, 2);
  }

  // 3. Afișăm buffer-ul pixel-art pe canvas-ul principal fără blur!
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#11151e";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const { scale, offsetX, offsetY } = getCanvasTransform();
  ctx.imageSmoothingEnabled = false;
  ctx.drawImage(worldCanvas, offsetX, offsetY, WORLD_W * scale, WORLD_H * scale);

  // 4. Plăcuțele de nume deasupra fiecărui post de lucru (stil pixel-art cald ca în imaginea de referință)
  drawStationSigns(now);

  // 5. Baloanele de dialog / strigăte ("shout") / frustrare ("angry") deasupra personajelor în mișcare
  drawSpeechBubbles(now);

  requestAnimationFrame(renderScene);
}

function drawStationSigns(now) {
  ctx.font = "bold 13px 'Courier New', monospace";
  ctx.textAlign = "center";

  for (const ws of WORKSTATIONS) {
    const midCol = (ws.deskTiles[0].col + ws.deskTiles[1].col) / 2;
    const midRow = (ws.deskTiles[0].row + ws.deskTiles[1].row) / 2;
    const wp = isoCenterToWorld(midCol, midRow);
    const sp = worldToCanvas(wp.x, wp.y - 34);

    const st = agents[ws.id].status;
    const isSel = selectedAgent === ws.id;
    const label = ws.label;
    const tw = ctx.measureText(label).width;
    const bw = tw + 24;
    const bh = 22;
    const bx = sp.x - bw / 2;
    const by = sp.y - bh / 2;

    // Plăcuță bej cald cu ramă pixel închisă (inspirată din imaginea model)
    ctx.fillStyle = isSel ? "#fef08a" : "#efe3d0";
    ctx.strokeStyle = st === "angry" ? "#dc2626" : isSel ? "#0284c7" : "#334155";
    ctx.lineWidth = isSel ? 2.5 : 2;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 4);
    ctx.fill();
    ctx.stroke();

    // Bulină status în stânga numelui
    ctx.fillStyle =
      st === "working"
        ? "#eab308"
        : st === "angry"
        ? "#ef4444"
        : st === "done"
        ? "#16a34a"
        : "#38bdf8";
    ctx.beginPath();
    ctx.arc(bx + 9, sp.y, 3.8, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = "#1e293b";
    ctx.fillText(label, sp.x + 5, sp.y + 4.5);
  }
}

function drawSpeechBubbles(now) {
  const placedBoxes = [];

  for (const ag of Object.values(agents)) {
    let text = null;
    let kind = "talk";

    if (ag.bubble && now < ag.bubble.until) {
      text = ag.bubble.text;
      kind = ag.bubble.kind;
    } else if (ag.status === "angry") {
      text = "Nu merge, mai încerc o dată! 💢";
      kind = "angry";
    } else if (ag.status === "working" && ag.pose === "seated_desk") {
      const dots = ".".repeat((Math.floor(now / 400) % 3) + 1);
      text = `Lucrez${dots}`;
      kind = "working";
    }

    if (!text) continue;

    const headScreen = worldToCanvas(ag.wx, ag.wy - 30);
    ctx.font = kind === "shout" || kind === "angry" ? "bold 12.5px 'Courier New', monospace" : "bold 11.5px 'Courier New', monospace";
    const maxW = 290;
    const measuredW = ctx.measureText(text).width;
    const boxW = Math.min(maxW, Math.max(76, measuredW + 20));
    const boxH = 25;

    let bx = Math.max(10, Math.min(canvas.width - boxW - 10, headScreen.x - boxW / 2));
    let by = Math.max(10, headScreen.y - boxH - 8);

    // Evităm suprapunerea baloanelor când doi agenți stau de vorbă față în față!
    for (const prev of placedBoxes) {
      const overlapX = bx < prev.x + prev.w + 4 && bx + boxW + 4 > prev.x;
      const overlapY = by < prev.y + prev.h + 4 && by + boxH + 4 > prev.y;
      if (overlapX && overlapY) {
        by = Math.max(8, prev.y - boxH - 6);
      }
    }
    placedBoxes.push({ x: bx, y: by, w: boxW, h: boxH });

    let bg = "rgba(15, 23, 42, 0.94)";
    let border = "#38bdf8";
    let fg = "#f8fafc";

    if (kind === "shout") {
      bg = "#fef08a";
      border = "#eab308";
      fg = "#0f172a";
    } else if (kind === "angry") {
      bg = "#7f1d1d";
      border = "#f87171";
      fg = "#fef2f2";
    } else if (kind === "working") {
      bg = "rgba(30, 41, 59, 0.90)";
      border = "#facc15";
      fg = "#fde047";
    }

    ctx.fillStyle = bg;
    ctx.strokeStyle = border;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(bx, by, boxW, boxH, 6);
    ctx.fill();
    ctx.stroke();

    // Codița balonului spre personaj
    const tailX = Math.max(bx + 10, Math.min(bx + boxW - 10, headScreen.x));
    ctx.beginPath();
    ctx.moveTo(tailX - 5, by + boxH);
    ctx.lineTo(tailX + 5, by + boxH);
    ctx.lineTo(tailX, by + boxH + 6);
    ctx.closePath();
    ctx.fillStyle = bg;
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = fg;
    ctx.textAlign = "center";
    ctx.fillText(text, bx + boxW / 2, by + 16.5, boxW - 14);
  }
}

// ============================================================================
// Interacțiune: Click pe orice Agent sau Birou + Pan/Zoom + Inspector
// ============================================================================
function updateInspectorSubtitle() {
  const ag = agents[selectedAgent];
  const prof = CHARACTER_PROFILES[selectedAgent];
  const subEl = document.getElementById("inspectorSub");
  if (ag && prof && subEl) {
    subEl.textContent = `${prof.name} • ${ag.activityLabel}`;
  }
}

function selectAgent(agentId) {
  selectedAgent = agentId;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.agent === agentId);
  });
  const ws = WORKSTATIONS.find((w) => w.id === agentId);
  document.getElementById("inspectorTitle").textContent = `Inspector: ${ws ? ws.label : agentId}`;
  document.getElementById("inspectorOutput").textContent =
    outputs[agentId] || "Acest agent nu a generat încă un output în rularea curentă. Pornește echipa de sus ca să vezi rezultatul!";
  updateInspectorSubtitle();
}

canvas.addEventListener("mousedown", (e) => {
  camera.isDragging = true;
  camera.movedDuringDrag = false;
  camera.dragStartX = e.clientX - camera.panX;
  camera.dragStartY = e.clientY - camera.panY;
});

window.addEventListener("mousemove", (e) => {
  if (!camera.isDragging) return;
  const nx = e.clientX - camera.dragStartX;
  const ny = e.clientY - camera.dragStartY;
  if (Math.hypot(nx - camera.panX, ny - camera.panY) > 5) {
    camera.movedDuringDrag = true;
  }
  camera.panX = Math.max(-260, Math.min(260, nx));
  camera.panY = Math.max(-180, Math.min(180, ny));
});

window.addEventListener("mouseup", () => {
  camera.isDragging = false;
});

canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  const factor = e.deltaY < 0 ? 1.1 : 0.91;
  camera.zoom = Math.max(0.85, Math.min(1.85, camera.zoom * factor));
}, { passive: false });

document.getElementById("resetCamBtn").addEventListener("click", () => {
  camera.zoom = 1.12;
  camera.panX = 0;
  camera.panY = 6;
});

canvas.addEventListener("click", (e) => {
  if (camera.movedDuringDrag) return;
  const rect = canvas.getBoundingClientRect();
  const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
  const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;
  const { wx, wy } = canvasToWorld(cx, cy);

  // 1. Verificăm întâi dacă utilizatorul a dat click direct pe un personaj (chiar și în mișcare!)
  let bestAgent = null;
  let bestDist = Infinity;
  for (const ag of Object.values(agents)) {
    const d = Math.hypot(wx - ag.wx, wy - (ag.wy - 12));
    if (d < 22 && d < bestDist) {
      bestDist = d;
      bestAgent = ag.id;
    }
  }

  // 2. Dacă nu, verificăm dacă a dat click pe unul dintre cele 6 birouri
  if (!bestAgent) {
    for (const ws of WORKSTATIONS) {
      const midCol = (ws.deskTiles[0].col + ws.deskTiles[1].col) / 2;
      const midRow = (ws.deskTiles[0].row + ws.deskTiles[1].row) / 2;
      const dp = isoCenterToWorld(midCol, midRow);
      const d = Math.hypot(wx - dp.x, wy - (dp.y - 12));
      if (d < 38 && d < bestDist) {
        bestDist = d;
        bestAgent = ws.id;
      }
    }
  }

  if (bestAgent) {
    selectAgent(bestAgent);
  }
});

document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => selectAgent(btn.dataset.agent));
});

// Buton de testare rapidă a stării `angry` / retry pe agentul selectat
document.getElementById("testAngryBtn").addEventListener("click", () => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "trigger_angry", agent: selectedAgent }));
  } else {
    triggerLocalAngryDemo(selectedAgent);
  }
});

function triggerLocalAngryDemo(agentId) {
  const ag = agents[agentId];
  if (!ag) return;
  const prevStatus = ag.status;
  ag.status = "angry";
  ag.activityLabel = "Eroare detectată / Reîncearcă! 💢";
  setBubble(agentId, "Nu merge bucata asta, mai încerc o dată! 💢", 2700, "angry");
  addFeedLog(`💢 ${ag.ws.label}: „Nu merge bucata asta, mai încerc o dată!”`, "angry");
  updateInspectorSubtitle();

  setTimeout(() => {
    if (ag.status === "angry") {
      ag.status = prevStatus === "angry" ? "idle" : prevStatus;
      ag.activityLabel = ag.pose === "seated_desk" ? "La birou" : "În birou";
      updateInspectorSubtitle();
    }
  }, 2700);
}

// ============================================================================
// Conexiune WebSocket cu reconectare automată + Procesare evenimente Backend
// ============================================================================
let ws = null;

function connectWebSocket() {
  const wsScheme = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${wsScheme}//${location.host}/ws`);
  const badge = document.getElementById("wsBadge");

  ws.onopen = () => {
    if (badge) {
      badge.textContent = "LIVE";
      badge.classList.remove("offline");
    }
  };

  ws.onclose = () => {
    if (badge) {
      badge.textContent = "RECONECTARE...";
      badge.classList.add("offline");
    }
    setTimeout(connectWebSocket, 2000);
  };

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);

    if (msg.type === "status") {
      const ag = agents[msg.agent];
      if (!ag) return;

      ag.status = msg.status;
      if (typeof msg.output === "string" && msg.output.length > 0) {
        outputs[msg.agent] = msg.output;
        if (selectedAgent === msg.agent || msg.status === "done" || msg.status === "angry") {
          selectAgent(msg.agent);
        }
      }

      if (msg.status === "working") {
        clearIdleTimers(ag);
        ag.busyMode = "returning_work";
        ag.heldItem = msg.agent === "messenger" ? "phone" : null;
        ag.activityLabel = "Lucrează intens la proiect 💻";
        sendAgentToOwnDesk(ag, true, () => {
          ag.busyMode = "none";
        });
      } else if (msg.status === "angry") {
        clearIdleTimers(ag);
        ag.activityLabel = "Eroare / Reîncearcă! 💢";
        setBubble(msg.agent, "Nu merge, mai încerc o dată! 💢", 2800, "angry");
        addFeedLog(`💢 ${ag.ws.label} a întâmpinat o problemă și reîncearcă!`, "angry");
        if (ag.pose !== "seated_desk") {
          sendAgentToOwnDesk(ag, true);
        }
      } else if (msg.status === "done") {
        ag.heldItem = null;
        ag.activityLabel = "Sarcină finalizată ✅";
      } else if (msg.status === "idle") {
        if (ag.busyMode === "none") {
          ag.activityLabel = ag.pose === "seated_desk" ? "La birou" : "În birou";
          ag.nextIdleAt = performance.now() + 2500 + Math.random() * 4500;
        }
      }

      updateInspectorSubtitle();
    }

    if (msg.type === "shout") {
      const ag = agents[msg.agent];
      if (!ag) return;
      const bubbleKind = ag.status === "angry" ? "angry" : "shout";
      setBubble(msg.agent, msg.text, 3600, bubbleKind);
      addFeedLog(`📢 ${ag.ws.label}: „${msg.text}”`, bubbleKind === "angry" ? "angry" : "shout");
    }

    if (msg.type === "handoff") {
      executePhysicalHandoff(msg.from, msg.to, msg.summary || "Document", msg.handoff_id);
    }
  };
}

connectWebSocket();

document.getElementById("startBtn").addEventListener("click", async () => {
  const promptEl = document.getElementById("promptInput");
  const prompt = promptEl.value.trim() || "Aplicație web modernă de task management cu notificări live";
  if (!promptEl.value.trim()) {
    promptEl.value = prompt;
  }
  const projectName = document.getElementById("projectName").value.trim() || "proiect_laptop";
  const provider = document.getElementById("providerSelect").value;

  addFeedLog(`🚀 Proiect nou pornit: «${projectName}» (${provider})`, "shout");

  await fetch("/api/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt, project_name: projectName, provider }),
  });
});

addFeedLog("👋 Biroul izometric pixel-art este activ! Agenții discută și își iau cafea până la următoarea comandă.", "chat");
selectAgent("brainstorm");
requestAnimationFrame(renderScene);
})();
