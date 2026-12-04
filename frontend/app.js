// ============================================================================
// app.js — Simulare Izometrică Multi-Agent conectată în timp real la WebSocket,
//          Dialoguri de predare la birou, Test Retry (angry->handoff->working->done)
//          și Inspector complet cu lista fișierelor salvate în workspace/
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

  const realOutputs = {};
  const retryPreviewOutputs = {};
  let evolutionState = null;
  let selectedAgent = "brainstorm";
  let isPipelineRunning = false;
  let isRetrySimRunning = false;

  // Dreptunghiurile plăcuțelor flotante (pentru click precis pe eticheta fiecărui birou)
  const signHitBoxes = {};

  // Cameră cu suport de zoom și pan
  const camera = {
    zoom: 1.12,
    panX: 0,
    panY: 6,
    isDragging: false,
    dragStartX: 0,
    dragStartY: 0,
    movedDuringDrag: false,
  };

  // Replici naturale de dialog față-în-față între colegi când biroul e în repaus (idle)
  const COLLEAGUE_DIALOGUES = [
    {
      from: "brainstorm",
      to: "ideas",
      q: "Maya, ce zici de o arhitectură modulară la următorul proiect?",
      a: "Sună excelent, Alex! O trec pe lista scurtă! ✨",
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
      q: "Radu, îți pregătesc lista de fișiere clar ca să meargă șnur.",
      a: "Super, Vlad! Așa scriu codul în workspace de două ori mai repede! ⚡",
    },
    {
      from: "reviewer",
      to: "coder",
      q: "Radu, azi verific toate cazurile limită și README-ul! 😉",
      a: "Stai liniștită, Elena, validez fiecare input! 😄",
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
      q: "Elena, bem o cafea înainte de următorul code-review?",
      a: "Clar! Un espresso bun prinde mereu bine ☕",
    },
    {
      from: "messenger",
      to: "ideas",
      q: "Canalele de mesaje sunt 100% online! 📱",
      a: "Perfect, Robo-Msg, așteptăm următoarea idee!",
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
      speed: 3.5,
      path: [],
      onArrival: null,
      heldItem: null, // null | "coffee" | "folder" | "bug_report" | "phone"
      handoffSummary: "",
      handoffTargetLabel: "",
      coffeeExpireAt: 0,
      busyMode: "none", // "none" | "idle_routine" | "handoff" | "returning_work" | "retry_sim"
      nextIdleAt: performance.now() + 900 + idx * 1700,
      idleWaitTimer: null,
      bubble: null, // { text, kind: "talk"|"shout"|"angry"|"working", until }
    };
  });

  const flyingTransfers = [];

  // ==========================================================================
  // Jurnal cronologic de conversații și mișcare în dreapta jos (cu timestamp)
  // ==========================================================================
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
    feed.appendChild(item);

    while (feed.children.length > 60) {
      feed.removeChild(feed.firstChild);
    }
    feed.scrollTop = feed.scrollHeight;
  }

  document.getElementById("clearFeedBtn")?.addEventListener("click", () => {
    const feed = document.getElementById("activityFeed");
    if (feed) feed.innerHTML = "";
    addFeedLog("🧹 Jurnalul a fost curățat.", "chat");
  });

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function setBubble(agentId, text, durationMs = 3400, kind = "talk") {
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

  function syncStatusUI() {
    // Actualizăm bulinele de status de pe toate cele 6 tab-uri
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      const id = btn.dataset.agent;
      const dot = btn.querySelector(".tab-dot");
      const ag = agents[id];
      if (dot && ag) {
        dot.className = `tab-dot ${ag.status}`;
      }
    });

    // Actualizăm badge-ul și subtitlul din Inspector pentru agentul selectat
    const selAg = agents[selectedAgent];
    const prof = CHARACTER_PROFILES[selectedAgent];
    const subEl = document.getElementById("inspectorSub");
    const badgeEl = document.getElementById("inspectorStatusBadge");

    if (selAg && prof && subEl) {
      subEl.textContent = `${prof.name} • ${selAg.activityLabel}`;
    }
    if (selAg && badgeEl) {
      const labels = {
        idle: "IDLE",
        working: "WORKING",
        angry: "ANGRY / RETRY",
        done: "DONE",
      };
      badgeEl.className = `status-pill ${selAg.status}`;
      badgeEl.textContent = labels[selAg.status] || selAg.status.toUpperCase();
    }

    const retryBtn = document.getElementById("testAngryBtn");
    if (retryBtn) {
      retryBtn.disabled = isRetrySimRunning;
    }
  }

  // ==========================================================================
  // Deplasare A* pe grila logică 18x18 (ocolește birourile și obstacolele)
  // ==========================================================================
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
      if (onArrival) onArrival();
      return;
    }

    ag.pose = "walking";
    ag.speed = speed;
    ag.path = path;
    ag.onArrival = onArrival || null;
  }

  function sendAgentToOwnDesk(ag, fast = false, afterSit = null) {
    const { col, row } = ag.ws.chairTile;
    walkAgentTo(ag, col, row, fast ? 5.2 : 3.5, () => {
      ag.pose = "seated_desk";
      ag.facing = ag.ws.facing;
      if (ag.status === "working") {
        ag.activityLabel = "Lucrează la birou (monitor activ) 💻";
      } else if (ag.status === "done") {
        ag.activityLabel = "Sarcină finalizată ✅";
      } else if (ag.status === "angry") {
        ag.activityLabel = "Eroare / Reîncearcă! 💢";
      } else {
        ag.activityLabel = ag.heldItem === "coffee" ? "La birou cu cafeaua ☕" : "La birou";
      }
      syncStatusUI();
      if (afterSit) afterSit();
    });
  }

  // ==========================================================================
  // Comportament Autonom în starea `idle` (Cafea, Canapea, Plimbare, Dialoguri)
  // ==========================================================================
  function maybeTriggerIdleBehavior(ag, now) {
    if (isPipelineRunning || isRetrySimRunning) return;
    if (ag.status !== "idle") return;
    if (ag.busyMode !== "none") return;
    if (ag.path.length > 0) return;
    if (now < ag.nextIdleAt) return;

    const roll = Math.random();
    const prof = CHARACTER_PROFILES[ag.id];

    if (roll < 0.30) {
      // 1. Merge la automatul de cafea
      const spot = OFFICE_SPOTS.coffeeQueue[Math.floor(Math.random() * OFFICE_SPOTS.coffeeQueue.length)];
      ag.busyMode = "idle_routine";
      ag.activityLabel = "Pauză la automatul de cafea ☕";
      setBubble(ag.id, "Merg să-mi fac un espresso cald ☕", 2600, "talk");
      addFeedLog(`☕ ${prof.name} (${ag.ws.label}) merge la automatul de cafea.`, "chat");
      syncStatusUI();

      walkAgentTo(ag, spot.col, spot.row, 3.4, () => {
        ag.pose = "standing";
        ag.facing = spot.facing;
        ag.activityLabel = "Prepară cafeaua ☕";
        setBubble(ag.id, "Miroase grozav cafeaua proaspătă!", 2200, "talk");
        syncStatusUI();

        ag.idleWaitTimer = setTimeout(() => {
          if (ag.status !== "idle" || ag.busyMode !== "idle_routine" || isPipelineRunning) return;
          ag.heldItem = "coffee";
          ag.coffeeExpireAt = performance.now() + 16000;

          if (Math.random() < 0.55) {
            goRelaxOnSofa(ag);
          } else {
            ag.activityLabel = "Revine la birou cu cafeaua ☕";
            syncStatusUI();
            sendAgentToOwnDesk(ag, false, () => {
              ag.busyMode = "none";
              ag.nextIdleAt = performance.now() + 6500 + Math.random() * 6000;
            });
          }
        }, 2000);
      });
    } else if (roll < 0.58) {
      // 2. Vizitează un coleg și schimbă replici față în față
      const candidates = COLLEAGUE_DIALOGUES.filter(
        (d) =>
          d.from === ag.id &&
          agents[d.to] &&
          agents[d.to].busyMode === "none" &&
          agents[d.to].status === "idle"
      );
      const chosen =
        candidates.length > 0
          ? candidates[Math.floor(Math.random() * candidates.length)]
          : null;

      if (chosen) {
        const targetAg = agents[chosen.to];
        const targetProf = CHARACTER_PROFILES[targetAg.id];
        const visitSpot = targetAg.ws.visitorTile;
        ag.busyMode = "idle_routine";
        ag.activityLabel = `Discută cu ${targetProf.name} (${targetAg.ws.label})`;
        syncStatusUI();

        walkAgentTo(ag, visitSpot.col, visitSpot.row, 3.5, () => {
          ag.pose = "standing";
          ag.facing = facingBetween(ag.col, ag.row, targetAg.col, targetAg.row);
          if (targetAg.pose === "standing") {
            targetAg.facing = facingBetween(targetAg.col, targetAg.row, ag.col, ag.row);
          }

          setBubble(ag.id, chosen.q, 3200, "talk");
          addFeedLog(`💬 ${prof.name}: „${chosen.q}”`, "chat");

          ag.idleWaitTimer = setTimeout(() => {
            if (ag.status !== "idle" || ag.busyMode !== "idle_routine" || isPipelineRunning) return;
            setBubble(targetAg.id, chosen.a, 3200, "talk");
            addFeedLog(`💬 ${targetProf.name}: „${chosen.a}”`, "chat");

            ag.idleWaitTimer = setTimeout(() => {
              if (ag.status !== "idle" || ag.busyMode !== "idle_routine" || isPipelineRunning) return;
              sendAgentToOwnDesk(ag, false, () => {
                ag.busyMode = "none";
                ag.nextIdleAt = performance.now() + 7000 + Math.random() * 6000;
              });
            }, 2500);
          }, 1800);
        });
      } else {
        ag.nextIdleAt = now + 3000;
      }
    } else if (roll < 0.80) {
      // 3. Relaxare pe canapea în Lounge
      ag.busyMode = "idle_routine";
      goRelaxOnSofa(ag);
    } else {
      // 4. Inspectează un punct din birou (Whiteboard, Servere, Bibliotecă, Cubul Central)
      const poi = OFFICE_SPOTS.poi[Math.floor(Math.random() * OFFICE_SPOTS.poi.length)];
      ag.busyMode = "idle_routine";
      ag.activityLabel = "Se plimbă prin birou";
      syncStatusUI();

      walkAgentTo(ag, poi.col, poi.row, 3.3, () => {
        ag.pose = "standing";
        ag.facing = poi.facing;
        setBubble(ag.id, poi.line, 3000, "talk");

        ag.idleWaitTimer = setTimeout(() => {
          if (ag.status !== "idle" || ag.busyMode !== "idle_routine" || isPipelineRunning) return;
          sendAgentToOwnDesk(ag, false, () => {
            ag.busyMode = "none";
            ag.nextIdleAt = performance.now() + 6000 + Math.random() * 6500;
          });
        }, 2700);
      });
    }
  }

  function goRelaxOnSofa(ag) {
    const prof = CHARACTER_PROFILES[ag.id];
    const freeSeats = OFFICE_SPOTS.sofaSeats.filter(
      (s) =>
        !Object.values(agents).some(
          (other) =>
            other.id !== ag.id && Math.round(other.col) === s.col && Math.round(other.row) === s.row
        )
    );
    const seat =
      freeSeats.length > 0
        ? freeSeats[Math.floor(Math.random() * freeSeats.length)]
        : OFFICE_SPOTS.loungeStand[0];

    ag.activityLabel = "Pauză pe canapea în Lounge 🛋️";
    addFeedLog(`🛋️ ${prof.name} (${ag.ws.label}) ia o scurtă pauză în zona Lounge.`, "chat");
    syncStatusUI();

    walkAgentTo(ag, seat.col, seat.row, 3.3, () => {
      const isSofaTile = seat.row === 2 && seat.col >= 14 && seat.col <= 16;
      ag.pose = isSofaTile ? "seated_sofa" : "standing";
      ag.facing = seat.facing;
      ag.activityLabel = "Pauză pe canapea 🛋️";
      setBubble(
        ag.id,
        ag.heldItem === "coffee" ? "Cafea caldă și 2 minute de pauză ☕" : "Mă relaxez puțin pe canapea!",
        3000,
        "talk"
      );
      syncStatusUI();

      ag.idleWaitTimer = setTimeout(() => {
        if (ag.status !== "idle" || ag.busyMode !== "idle_routine" || isPipelineRunning) return;
        sendAgentToOwnDesk(ag, false, () => {
          ag.busyMode = "none";
          ag.nextIdleAt = performance.now() + 7000 + Math.random() * 6000;
        });
      }, 4000);
    });
  }

  // ==========================================================================
  // Predarea fizică a documentului la biroul colegului (Handoff cu dialoguri!)
  // ==========================================================================
  function executePhysicalHandoff(fromId, toId, summary, handoffId, options = {}) {
    const fromAg = agents[fromId];
    const toAg = agents[toId];
    if (!fromAg || !toAg) return;

    const fromProf = CHARACTER_PROFILES[fromId];
    const toProf = CHARACTER_PROFILES[toId];
    const isBug = Boolean(options.isBug) || /bug|eroare|problem|lips|retry|refăcut/i.test(summary);

    clearIdleTimers(fromAg);
    fromAg.busyMode = "handoff";
    fromAg.heldItem = isBug ? "bug_report" : "folder";
    fromAg.handoffSummary = summary;
    fromAg.handoffTargetLabel = toAg.ws.label;
    fromAg.activityLabel = `Duce «${summary}» la ${toAg.ws.label} 📁`;
    syncStatusUI();

    addFeedLog(
      `🚶 ${fromProf.name} (${fromAg.ws.label}) merge spre biroul ${toAg.ws.label} cu «${summary}».`,
      isBug ? "angry" : "handoff"
    );

    // Colegul destinatar răspunde și se asigură că e la birou ca să preia mapa
    if (toAg.pose !== "seated_desk") {
      clearIdleTimers(toAg);
      toAg.busyMode = "returning_work";
      setBubble(toAg.id, `Vin imediat la birou, ${fromProf.name}! 👋`, 2400, "talk");
      sendAgentToOwnDesk(toAg, true, () => {
        if (toAg.busyMode === "returning_work") toAg.busyMode = "none";
      });
    } else {
      setBubble(toAg.id, `Te aștept la birou, ${fromProf.name}! 👋`, 2300, "talk");
    }

    const targetTile = toAg.ws.visitorTile;
    walkAgentTo(fromAg, targetTile.col, targetTile.row, 5.1, () => {
      fromAg.pose = "standing";
      fromAg.facing = facingBetween(
        fromAg.col,
        fromAg.row,
        toAg.ws.chairTile.col,
        toAg.ws.chairTile.row
      );

      // Replică clară de înmânare chiar la biroul colegului!
      setBubble(
        fromAg.id,
        isBug
          ? `${toProf.name}, uite observațiile: «${summary}»! 💢`
          : `Poftim «${summary}», ${toProf.name}! 📄`,
        2600,
        isBug ? "angry" : "shout"
      );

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
        `📁 ${fromAg.ws.label} i-a înmânat «${summary}» lui ${toAg.ws.label} la birou.`,
        isBug ? "angry" : "handoff"
      );

      setTimeout(() => {
        fromAg.heldItem = null;
        fromAg.handoffSummary = "";
        fromAg.handoffTargetLabel = "";

        setBubble(
          toAg.id,
          isBug
            ? `Am înțeles, ${fromProf.name}! Repar acum! 🔧`
            : `Mersi, ${fromProf.name}! Am preluat «${summary}»! 💻`,
          2600,
          "talk"
        );

        // Confirmăm backend-ului că documentul a fost predat fizic
        if (handoffId && ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "handoff_complete", handoff_id: handoffId }));
        }

        if (typeof options.onDelivered === "function") {
          options.onDelivered();
        }

        // Păstrăm statusul `done` al expeditorului pe durata pipeline-ului și îl întoarcem la birou
        if (!options.keepSenderStatus) {
          fromAg.status = "done";
        }
        sendAgentToOwnDesk(fromAg, false, () => {
          fromAg.busyMode = "none";
          fromAg.nextIdleAt = performance.now() + 7500;
          syncStatusUI();
        });
      }, 540);
    });
  }

  // ==========================================================================
  // Simularea interactivă `Test Retry`: angry -> handoff -> working -> done
  // Fără a strica starea sau output-urile unei rulări reale!
  // ==========================================================================
  function runTestRetrySimulation() {
    if (isPipelineRunning) {
      addFeedLog(
        "⚠️ Pipeline-ul principal rulează în acest moment — Test Retry este blocat temporar ca să nu întrerupă proiectul curent.",
        "shout"
      );
      setBubble(selectedAgent, "Lucrez la proiectul curent, termin imediat! 💻", 2400, "shout");
      return;
    }
    if (isRetrySimRunning) return;

    isRetrySimRunning = true;
    syncStatusUI();

    // Alegem perechea: cine semnalează eroarea (`angry` + `handoff`) și cine reîncearcă (`working` -> `done`)
    const workerId = selectedAgent === "reviewer" ? "coder" : selectedAgent;
    const checkerId = workerId === "reviewer" ? "coder" : "reviewer";

    const checkerAg = agents[checkerId];
    const workerAg = agents[workerId];
    const checkerProf = CHARACTER_PROFILES[checkerId];
    const workerProf = CHARACTER_PROFILES[workerId];

    const savedCheckerStatus = checkerAg.status;
    const savedWorkerStatus = workerAg.status;

    clearIdleTimers(checkerAg);
    clearIdleTimers(workerAg);
    checkerAg.busyMode = "retry_sim";
    workerAg.busyMode = "retry_sim";

    // Pasul 1: ANGRY — eroare detectată, iconiță 💢 + monitor roșu + mesaj în log
    checkerAg.status = "angry";
    workerAg.status = "angry";
    checkerAg.activityLabel = "A găsit o eroare la verificare! 💢";
    workerAg.activityLabel = "Eroare semnalată — pregătește retry! 💢";

    if (!realOutputs[workerId]) {
      retryPreviewOutputs[workerId] =
        `[Simulare Test Retry — Pasul 1/4: ANGRY 💢]\n` +
        `Agentul ${workerAg.ws.label} (${workerProf.name}) a întâmpinat o problemă validată de ${checkerAg.ws.label}.\n` +
        `Urmează predarea fișei de remediere (handoff) și reîncercarea la birou...`;
      renderInspectorContent(workerId);
    }

    setBubble(
      checkerId,
      `Stai, ${workerProf.name}! Am găsit un bug — trebuie refăcut! 💢`,
      2400,
      "angry"
    );
    setBubble(workerId, "Uf, nu merge din prima! 💢 Mai încerc o dată!", 2400, "angry");
    addFeedLog(
      `💢 [Test Retry • ANGRY] ${checkerProf.name} (${checkerAg.ws.label}) și ${workerProf.name} (${workerAg.ws.label}) semnalează o eroare!`,
      "angry"
    );

    if (workerAg.pose !== "seated_desk") {
      sendAgentToOwnDesk(workerAg, true);
    }
    syncStatusUI();

    // Pasul 2: HANDOFF — deplasare fizică la biroul colegului cu fișa roșie de erori
    setTimeout(() => {
      addFeedLog(
        `📢 [Test Retry • HANDOFF] ${checkerAg.ws.label} duce fișa de corectare la biroul ${workerAg.ws.label}...`,
        "shout"
      );

      executePhysicalHandoff(
        checkerId,
        workerId,
        "Fișă remediere eroare (Retry)",
        null,
        {
          isBug: true,
          keepSenderStatus: true,
          onDelivered: () => {
            checkerAg.status = savedCheckerStatus === "angry" ? "idle" : savedCheckerStatus;

            // Pasul 3: WORKING — agentul reîncearcă rezolvarea la birou cu monitorul activ
            workerAg.status = "working";
            workerAg.heldItem = workerId === "messenger" ? "phone" : null;
            workerAg.activityLabel = "Reîncearcă rezolvarea la monitor (Retry) 💻";
            setBubble(workerId, "Rescriu modulul și repar eroarea acum... 🔧", 2800, "working");
            addFeedLog(
              `💻 [Test Retry • WORKING] ${workerProf.name} (${workerAg.ws.label}) reîncearcă sarcina la birou cu monitorul activ.`,
              "working"
            );

            if (!realOutputs[workerId]) {
              retryPreviewOutputs[workerId] =
                `[Simulare Test Retry — Pasul 3/4: WORKING 💻]\n` +
                `${workerProf.name} (${workerAg.ws.label}) a preluat fișa de la ${checkerAg.ws.label} și rulează reîncercarea...`;
              renderInspectorContent(workerId);
            }
            syncStatusUI();

            // Pasul 4: DONE — reîncercarea reușește, monitor verde + bifă
            setTimeout(() => {
              workerAg.status = "done";
              workerAg.activityLabel = "Eroare remediată la reîncercare ✅";
              setBubble(workerId, "Gata! A mers perfect la reîncercare! ✅", 3000, "shout");
              addFeedLog(
                `✅ [Test Retry • DONE] ${workerProf.name} (${workerAg.ws.label}) a finalizat cu succes reîncercarea!`,
                "handoff"
              );

              if (!realOutputs[workerId]) {
                retryPreviewOutputs[workerId] =
                  `[Simulare Test Retry — Pasul 4/4: DONE ✅]\n` +
                  `Flux complet executat cu succes:\n` +
                  `  1. ANGRY   💢 — Eroare semnalată pe hartă și în log\n` +
                  `  2. HANDOFF 📁 — Predare fizică a fișei la biroul ${workerAg.ws.label}\n` +
                  `  3. WORKING 💻 — Reîncercare cu monitor activ\n` +
                  `  4. DONE    ✅ — Soluție validată fără afectarea datelor reale.`;
                renderInspectorContent(workerId);
              }
              syncStatusUI();

              setTimeout(() => {
                if (!isPipelineRunning) {
                  workerAg.status = savedWorkerStatus === "angry" ? "idle" : savedWorkerStatus;
                  workerAg.busyMode = "none";
                  checkerAg.busyMode = "none";
                  workerAg.activityLabel =
                    workerAg.status === "done" ? "Sarcină finalizată ✅" : "La birou";
                  checkerAg.activityLabel =
                    checkerAg.status === "done" ? "Sarcină finalizată ✅" : "La birou";
                }
                isRetrySimRunning = false;
                syncStatusUI();
              }, 3400);
            }, 2700);
          },
        }
      );
    }, 2100);
  }

  // ==========================================================================
  // Fizică & Mișcare pe Cadru (60 FPS)
  // ==========================================================================
  let lastFrameTime = performance.now();

  function updateSimulation(now) {
    const dt = Math.min(0.08, (now - lastFrameTime) / 1000);
    lastFrameTime = now;

    for (const ag of Object.values(agents)) {
      if (ag.heldItem === "coffee" && now > ag.coffeeExpireAt) {
        ag.heldItem = null;
      }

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

  // ==========================================================================
  // Randarea Scenei (World Pixel Buffer + Etichete + Baloane de Dialog)
  // ==========================================================================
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

    wctx.imageSmoothingEnabled = false;
    drawFloorAndWalls(wctx, now, selectedAgent);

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
      const ag = agents[ws.id];
      const st = ag.status;

      renderables.push({
        depth: midCol + midRow,
        draw: () => drawWorkstationDesk(wctx, ws, st, now, selectedAgent === ws.id),
      });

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

    // Animația mapei înmânate peste birou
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

    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#11151e";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    const { scale, offsetX, offsetY } = getCanvasTransform();
    ctx.imageSmoothingEnabled = false;
    ctx.drawImage(worldCanvas, offsetX, offsetY, WORLD_W * scale, WORLD_H * scale);

    drawStationSigns();
    drawSpeechBubbles(now);

    requestAnimationFrame(renderScene);
  }

  function drawStationSigns() {
    ctx.font = "bold 13px 'Courier New', monospace";
    ctx.textAlign = "center";

    for (const ws of WORKSTATIONS) {
      const midCol = (ws.deskTiles[0].col + ws.deskTiles[1].col) / 2;
      const midRow = (ws.deskTiles[0].row + ws.deskTiles[1].row) / 2;
      const wp = isoCenterToWorld(midCol, midRow);
      const sp = worldToCanvas(wp.x, wp.y - 34);

      const st = agents[ws.id].status;
      const isSel = selectedAgent === ws.id;
      const agLevel = evolutionState?.agents?.[ws.id]?.level || 1;
      const label = ws.label;
      const lvlTag = `Lv.${agLevel}`;

      ctx.font = "bold 12.5px 'Courier New', monospace";
      const tw = ctx.measureText(label).width;
      ctx.font = "bold 10.5px 'Courier New', monospace";
      const lw = ctx.measureText(lvlTag).width + 8;

      const bw = tw + lw + 28;
      const bh = 22;
      const bx = sp.x - bw / 2;
      const by = sp.y - bh / 2;

      signHitBoxes[ws.id] = { x: bx, y: by, w: bw, h: bh };

      ctx.fillStyle = isSel ? "#fef08a" : "#efe3d0";
      ctx.strokeStyle = st === "angry" ? "#dc2626" : isSel ? "#0284c7" : "#334155";
      ctx.lineWidth = isSel ? 2.5 : 2;
      ctx.beginPath();
      ctx.roundRect(bx, by, bw, bh, 4);
      ctx.fill();
      ctx.stroke();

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

      ctx.font = "bold 12.5px 'Courier New', monospace";
      ctx.textAlign = "left";
      ctx.fillStyle = "#1e293b";
      ctx.fillText(label, bx + 17, sp.y + 4.5);

      // Etichetă discretă de nivel `Lv.X` în dreapta plăcuței biroului
      const pillX = bx + bw - lw - 5;
      const pillY = sp.y - 7.5;
      ctx.fillStyle = agLevel > 1 ? "#1e293b" : "#cbd5e1";
      ctx.beginPath();
      ctx.roundRect(pillX, pillY, lw, 15, 3);
      ctx.fill();

      ctx.font = "bold 10px 'Courier New', monospace";
      ctx.textAlign = "center";
      ctx.fillStyle = agLevel > 1 ? "#fde047" : "#1e293b";
      ctx.fillText(lvlTag, pillX + lw / 2, sp.y + 3.5);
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
      } else if (ag.busyMode === "handoff" && ag.pose === "walking" && ag.handoffSummary) {
        // Balon clar în timp ce merge la biroul colegului cu documentul în mână
        text = `Duc «${ag.handoffSummary}» la ${ag.handoffTargetLabel} 📁`;
        kind = ag.heldItem === "bug_report" ? "angry" : "shout";
      } else if (ag.status === "angry") {
        text = "Nu merge, mai încerc o dată! 💢";
        kind = "angry";
      } else if (ag.status === "working" && ag.pose === "seated_desk") {
        const dots = ".".repeat((Math.floor(now / 400) % 3) + 1);
        text = `Lucrez la monitor${dots}`;
        kind = "working";
      }

      if (!text) continue;

      const headScreen = worldToCanvas(ag.wx, ag.wy - 30);
      ctx.font =
        kind === "shout" || kind === "angry"
          ? "bold 12.5px 'Courier New', monospace"
          : "bold 11.5px 'Courier New', monospace";
      const maxW = 315;
      const measuredW = ctx.measureText(text).width;
      const boxW = Math.min(maxW, Math.max(80, measuredW + 22));
      const boxH = 25;

      let bx = Math.max(10, Math.min(canvas.width - boxW - 10, headScreen.x - boxW / 2));
      let by = Math.max(10, headScreen.y - boxH - 8);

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
        bg = "rgba(30, 41, 59, 0.92)";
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

  // ==========================================================================
  // Inspector: Formatare curată a output-ului + Lista fișierelor salvate
  // ==========================================================================
  function extractSavedFiles(rawText) {
    if (!rawText) return [];
    const found = [];
    const seen = new Set();

    // 1. Căi explicite `workspace/<proiect>/<fisier>`
    const wsRegex = /workspace\/[a-zA-Z0-9_-]+\/([a-zA-Z0-9_./-]+\.[a-zA-Z0-9]+)/g;
    let m;
    while ((m = wsRegex.exec(rawText)) !== null) {
      const fullPath = m[0];
      if (!seen.has(fullPath)) {
        seen.add(fullPath);
        found.push(fullPath);
      }
    }

    // 2. Fallback pe antetele `=== FILE: nume ===`
    const fileHeaderRegex = /===\s*FILE:\s*([^\r\n=]+?)\s*===/gi;
    while ((m = fileHeaderRegex.exec(rawText)) !== null) {
      const rel = m[1].trim();
      if (rel && ![...seen].some((p) => p.endsWith(`/${rel}`) || p === rel)) {
        seen.add(rel);
        found.push(rel);
      }
    }

    return found;
  }

  function cleanAgentOutputText(rawText) {
    if (!rawText) return "";
    return rawText
      .replace(/===\s*FILE:\s*([^\r\n=]+?)\s*===/gi, "────────── 📄 Fișier: $1 ──────────")
      .replace(/\r?\n===\s*END\s*FILE\s*===/gi, "")
      .trim();
  }

  function renderInspectorContent(agentId) {
    if (agentId !== selectedAgent) return;

    const raw = realOutputs[agentId] || retryPreviewOutputs[agentId] || "";
    const outEl = document.getElementById("inspectorOutput");
    const filesBar = document.getElementById("inspectorFiles");

    if (!raw) {
      if (filesBar) {
        filesBar.classList.add("hidden");
        filesBar.innerHTML = "";
      }
      if (outEl) {
        const ag = agents[agentId];
        outEl.textContent =
          ag && ag.status === "working"
            ? "⏳ Agentul lucrează acum la această etapă... rezultatul va apărea imediat ce termină!"
            : "Acest agent nu a generat încă un output în rularea curentă. Pornește un proiect de sus sau apasă pe un agent care a finalizat!";
      }
      return;
    }

    const savedFiles = extractSavedFiles(raw);
    if (filesBar) {
      if (savedFiles.length > 0 && (agentId === "coder" || agentId === "messenger" || agentId === "reviewer")) {
        filesBar.classList.remove("hidden");
        filesBar.innerHTML =
          `<span class="saved-files-title">📂 Fișiere salvate (${savedFiles.length}):</span>` +
          savedFiles.map((f) => `<span class="file-chip">${escapeHtml(f)}</span>`).join("");
      } else {
        filesBar.classList.add("hidden");
        filesBar.innerHTML = "";
      }
    }

    if (outEl) {
      outEl.textContent = cleanAgentOutputText(raw);
    }
  }

  function renderEvolutionUI() {
    const agEvo = evolutionState?.agents?.[selectedAgent];
    const lvlBadge = document.getElementById("inspectorLevelBadge");
    const xpText = document.getElementById("evoXpText");
    const statsText = document.getElementById("evoStatsText");
    const xpFill = document.getElementById("evoXpFill");
    const skillsEl = document.getElementById("evoSkillsList");
    const lessonsSum = document.getElementById("evoLessonsSummary");
    const lessonsList = document.getElementById("evoLessonsList");

    const level = agEvo?.level || 1;
    const totalXp = agEvo?.xp || 0;
    const xpInLevel = agEvo?.xp_in_level ?? (totalXp % 100);
    const xpNext = agEvo?.xp_for_next_level || 100;
    const tasksDone = agEvo?.tasks_completed || 0;
    const bugsFixed = agEvo?.bugs_caught_or_fixed || 0;
    const skills = agEvo?.skills || [];
    const lessons = evolutionState?.lessons_learned || [];

    if (lvlBadge) {
      lvlBadge.textContent = `Lv. ${level}`;
    }
    if (xpText) {
      xpText.textContent = `⭐ Lv. ${level} • ${xpInLevel} / ${xpNext} XP (Total: ${totalXp} XP)`;
    }
    if (statsText) {
      statsText.textContent = `Task-uri: ${tasksDone} • Bug-uri: ${bugsFixed}`;
    }
    if (xpFill) {
      const pct = Math.max(0, Math.min(100, Math.round((xpInLevel / xpNext) * 100)));
      xpFill.style.width = `${pct}%`;
    }
    if (skillsEl) {
      if (skills.length > 0) {
        skillsEl.innerHTML = skills
          .map((s) => `<span class="skill-chip">🏅 ${escapeHtml(s)}</span>`)
          .join("");
      } else {
        skillsEl.innerHTML = `<span class="skill-empty">Specializări: finalizează proiecte pentru a debloca abilități pe domenii!</span>`;
      }
    }
    if (lessonsSum) {
      lessonsSum.textContent = `🧠 Lecții învățate de echipă (${lessons.length})`;
    }
    if (lessonsList) {
      if (lessons.length === 0) {
        lessonsList.innerHTML = `<li>Nicio lecție salvată încă — memoria se populează după primul proiect!</li>`;
      } else {
        lessonsList.innerHTML = lessons
          .slice(0, 6)
          .map(
            (l) =>
              `<li><strong>[${escapeHtml(String(l.kind || "gen").toUpperCase())}]</strong> ${escapeHtml(l.rule || "")}</li>`
          )
          .join("");
      }
    }
  }

  async function loadInitialEvolution() {
    try {
      const resp = await fetch("/api/evolution");
      if (resp.ok) {
        evolutionState = await resp.json();
        renderEvolutionUI();
      }
    } catch (_err) {
      // Dacă serverul încă pornește, starea va sosi prin WebSocket la conectare
    }
  }

  // ==========================================================================
  // Mini-tab `Fișiere & Preview` + Buton `Rulează / Deschide Proiect`
  // ==========================================================================
  let currentProjectFiles = [];
  let selectedFilePath = "";

  function getCurrentProjectName() {
    const raw = document.getElementById("projectName")?.value || "proiect_laptop";
    return raw.trim() || "proiect_laptop";
  }

  function switchWorkspaceSubtab(tabName) {
    const isPreview = tabName === "preview";
    document.getElementById("subtabInspectorBtn")?.classList.toggle("active", !isPreview);
    document.getElementById("subtabPreviewBtn")?.classList.toggle("active", isPreview);
    document.getElementById("agentOutputPane")?.classList.toggle("hidden", isPreview);
    document.getElementById("projectPreviewPane")?.classList.toggle("hidden", !isPreview);
    if (isPreview) {
      loadProjectFiles();
    }
  }

  function renderProjectFilesPane() {
    const badge = document.getElementById("filesCountBadge");
    const tabsEl = document.getElementById("projectFileTabs");
    const viewerEl = document.getElementById("projectFileContent");

    if (badge) {
      badge.textContent = String(currentProjectFiles.length);
    }
    if (!tabsEl || !viewerEl) return;

    if (currentProjectFiles.length === 0) {
      tabsEl.innerHTML = "";
      viewerEl.textContent = `Niciun fișier generat încă în workspace/${getCurrentProjectName()}/.`;
      return;
    }

    if (!currentProjectFiles.some((f) => f.path === selectedFilePath)) {
      selectedFilePath = currentProjectFiles[0].path;
    }

    tabsEl.innerHTML = currentProjectFiles
      .map(
        (f) =>
          `<button type="button" class="proj-file-btn ${
            f.path === selectedFilePath ? "active" : ""
          }" data-fpath="${escapeHtml(f.path)}">${escapeHtml(f.path)}</button>`
      )
      .join("");

    tabsEl.querySelectorAll(".proj-file-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedFilePath = btn.dataset.fpath;
        renderProjectFilesPane();
      });
    });

    const activeFile = currentProjectFiles.find((f) => f.path === selectedFilePath);
    viewerEl.textContent = activeFile ? activeFile.content : "";
  }

  function syncProjectExistenceUI() {
    const hasExisting = currentProjectFiles.some((f) => f.path.toLowerCase() !== "main_draft.txt");
    const editBadge = document.getElementById("projectEditBadge");
    const resetWrap = document.getElementById("resetProjectWrap");
    const resetCheck = document.getElementById("resetProjectCheck");
    const promptEl = document.getElementById("promptInput");
    const startBtn = document.getElementById("startBtn");

    const isResetting = Boolean(resetCheck?.checked);

    if (editBadge) {
      editBadge.classList.toggle("hidden", !hasExisting || isResetting);
    }
    if (resetWrap) {
      resetWrap.classList.toggle("hidden", !hasExisting);
    }
    if (!hasExisting && resetCheck) {
      resetCheck.checked = false;
    }

    if (promptEl) {
      promptEl.placeholder =
        hasExisting && !isResetting
          ? "Ce vrei să modifici / adaugi la proiectul existent? (ex: adaugă scor maxim, repară bug...)"
          : "Ce idee sau proiect vrei să dezvolte echipa AI?";
    }
    if (startBtn) {
      startBtn.textContent = hasExisting && !isResetting ? "Actualizează Proiect" : "Pornește Echipa";
    }
  }

  async function loadProjectFiles() {
    const proj = getCurrentProjectName();
    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(proj)}/files`);
      if (!resp.ok) return;
      const data = await resp.json();
      currentProjectFiles = Array.isArray(data.files) ? data.files : [];
      renderProjectFilesPane();
      syncProjectExistenceUI();
    } catch (_err) {
      // Ignorăm erorile tranzitorii de rețea
    }
  }

  async function runCurrentProject() {
    const proj = getCurrentProjectName();
    const stdinVal = document.getElementById("projectStdinInput")?.value || "";
    const outBox = document.getElementById("projectRunOutput");
    const runBtn = document.getElementById("runProjectBtn");

    switchWorkspaceSubtab("preview");
    await loadProjectFiles();

    if (outBox) {
      outBox.classList.remove("error");
      outBox.textContent = `⏳ Se pregătește rularea proiectului «${proj}»...`;
    }
    if (runBtn) runBtn.disabled = true;

    try {
      const resp = await fetch(`/api/projects/${encodeURIComponent(proj)}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stdin: stdinVal }),
      });
      const res = await resp.json();

      if (res.mode === "preview" && res.preview_url) {
        window.open(res.preview_url, "_blank", "noopener");
        if (outBox) {
          outBox.classList.remove("error");
          outBox.innerHTML =
            `✅ Pagina / jocul a fost deschis pentru previzualizare!<br/>` +
            `<a class="preview-open-link" href="${escapeHtml(res.preview_url)}" target="_blank" rel="noopener">` +
            `🔗 Deschide ${escapeHtml(res.preview_url)} în tab nou</a>`;
        }
        addFeedLog(`🌐 Preview deschis pentru proiectul «${proj}»: ${res.preview_url}`, "handoff");
      } else {
        const lines = [];
        if (res.command) lines.push(`$ ${res.command}`);
        if (res.stdout && res.stdout.trim()) lines.push(res.stdout.trim());
        if (res.stderr && res.stderr.trim()) lines.push(`[stderr]\n${res.stderr.trim()}`);
        if (lines.length === 0) lines.push("(Execuție finalizată fără output în consolă)");

        if (outBox) {
          outBox.classList.toggle("error", !res.ok);
          outBox.textContent = lines.join("\n\n");
        }
        addFeedLog(
          `${res.ok ? "▶️" : "⚠️"} Execuție «${proj}» (${res.mode || "run"}) — cod ieșire: ${res.returncode ?? 0}`,
          res.ok ? "handoff" : "angry"
        );
      }
    } catch (err) {
      if (outBox) {
        outBox.classList.add("error");
        outBox.textContent = `Eroare la apelarea /api/projects/${proj}/run: ${err}`;
      }
    } finally {
      if (runBtn) runBtn.disabled = false;
    }
  }

  document.getElementById("subtabInspectorBtn")?.addEventListener("click", () => {
    switchWorkspaceSubtab("inspector");
  });
  document.getElementById("subtabPreviewBtn")?.addEventListener("click", () => {
    switchWorkspaceSubtab("preview");
  });
  document.getElementById("refreshFilesBtn")?.addEventListener("click", () => {
    loadProjectFiles();
  });
  document.getElementById("runProjectBtn")?.addEventListener("click", () => {
    runCurrentProject();
  });
  let projCheckTimer = null;
  document.getElementById("projectName")?.addEventListener("input", () => {
    clearTimeout(projCheckTimer);
    projCheckTimer = setTimeout(() => {
      loadProjectFiles();
    }, 220);
  });
  document.getElementById("projectName")?.addEventListener("change", () => {
    loadProjectFiles();
  });
  document.getElementById("resetProjectCheck")?.addEventListener("change", () => {
    syncProjectExistenceUI();
  });

  document.getElementById("newProjectBtn")?.addEventListener("click", async () => {
    const nameInput = document.getElementById("projectName");
    const resetCheck = document.getElementById("resetProjectCheck");
    const promptEl = document.getElementById("promptInput");
    let suggested = `proiect_${Math.floor(100 + Math.random() * 900)}`;
    try {
      const resp = await fetch("/api/projects-suggest");
      if (resp.ok) {
        const data = await resp.json();
        if (data.suggested_name) suggested = data.suggested_name;
      }
    } catch (_err) {
      // Folosim numele generat local ca fallback
    }
    if (nameInput) nameInput.value = suggested;
    if (resetCheck) resetCheck.checked = false;
    currentProjectFiles = [];
    renderProjectFilesPane();
    syncProjectExistenceUI();
    if (promptEl) {
      promptEl.value = "";
      promptEl.focus();
    }
    addFeedLog(`🆕 Pregătit pentru un proiect nou: «${suggested}»`, "chat");
  });

  function selectAgent(agentId, keepPreviewTab = false) {
    if (!agents[agentId]) return;
    selectedAgent = agentId;

    if (!keepPreviewTab) {
      switchWorkspaceSubtab("inspector");
    }

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.agent === agentId);
    });

    const wsInfo = WORKSTATIONS.find((w) => w.id === agentId);
    document.getElementById("inspectorTitle").textContent = `Inspector: ${wsInfo ? wsInfo.label : agentId}`;

    renderInspectorContent(agentId);
    renderEvolutionUI();
    syncStatusUI();
  }

  // ==========================================================================
  // Hit-testing complet pe Canvas (Plăcuță nume, Personaj în mișcare, Birou, Scaun)
  // ==========================================================================
  function hitTestAgentAtCanvasPoint(cx, cy) {
    // 1. Plăcuțele de nume de deasupra birourilor
    for (const [id, box] of Object.entries(signHitBoxes)) {
      if (cx >= box.x && cx <= box.x + box.w && cy >= box.y && cy <= box.y + box.h) {
        return id;
      }
    }

    const { wx, wy } = canvasToWorld(cx, cy);

    // 2. Personajele pixel-art (inclusiv când merg la cafea, pe canapea sau predau dosare)
    let bestAgent = null;
    let bestDist = Infinity;
    for (const ag of Object.values(agents)) {
      const d = Math.hypot(wx - ag.wx, wy - (ag.wy - 12));
      if (d < 24 && d < bestDist) {
        bestDist = d;
        bestAgent = ag.id;
      }
    }
    if (bestAgent) return bestAgent;

    // 3. Birourile + scaunele celor 6 posturi de lucru
    for (const ws of WORKSTATIONS) {
      const midCol = (ws.deskTiles[0].col + ws.deskTiles[1].col) / 2;
      const midRow = (ws.deskTiles[0].row + ws.deskTiles[1].row) / 2;
      const dp = isoCenterToWorld(midCol, midRow);
      const cp = isoCenterToWorld(ws.chairTile.col, ws.chairTile.row);
      const dDesk = Math.hypot(wx - dp.x, wy - (dp.y - 10));
      const dChair = Math.hypot(wx - cp.x, wy - (cp.y - 6));
      const d = Math.min(dDesk, dChair);
      if (d < 38 && d < bestDist) {
        bestDist = d;
        bestAgent = ws.id;
      }
    }

    return bestAgent;
  }

  canvas.addEventListener("mousedown", (e) => {
    camera.isDragging = true;
    camera.movedDuringDrag = false;
    camera.dragStartX = e.clientX - camera.panX;
    camera.dragStartY = e.clientY - camera.panY;
    canvas.classList.add("dragging");
  });

  window.addEventListener("mousemove", (e) => {
    if (camera.isDragging) {
      const nx = e.clientX - camera.dragStartX;
      const ny = e.clientY - camera.dragStartY;
      if (Math.hypot(nx - camera.panX, ny - camera.panY) > 5) {
        camera.movedDuringDrag = true;
      }
      camera.panX = Math.max(-260, Math.min(260, nx));
      camera.panY = Math.max(-180, Math.min(180, ny));
      return;
    }

    const rect = canvas.getBoundingClientRect();
    if (
      e.clientX >= rect.left &&
      e.clientX <= rect.right &&
      e.clientY >= rect.top &&
      e.clientY <= rect.bottom
    ) {
      const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
      const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;
      const hit = hitTestAgentAtCanvasPoint(cx, cy);
      canvas.classList.toggle("hover-target", Boolean(hit));
    }
  });

  window.addEventListener("mouseup", () => {
    camera.isDragging = false;
    canvas.classList.remove("dragging");
  });

  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const factor = e.deltaY < 0 ? 1.1 : 0.91;
      camera.zoom = Math.max(0.85, Math.min(1.85, camera.zoom * factor));
    },
    { passive: false }
  );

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
    const hitAgent = hitTestAgentAtCanvasPoint(cx, cy);
    if (hitAgent) {
      selectAgent(hitAgent);
    }
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => selectAgent(btn.dataset.agent));
  });

  document.getElementById("testAngryBtn").addEventListener("click", () => {
    runTestRetrySimulation();
  });

  // ==========================================================================
  // Conexiune WebSocket la `backend/main.py` (status, shout, handoff)
  // ==========================================================================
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

        const prof = CHARACTER_PROFILES[msg.agent];
        const prevStatus = ag.status;
        ag.status = msg.status;

        if (typeof msg.output === "string" && msg.output.length > 0) {
          realOutputs[msg.agent] = msg.output;
          delete retryPreviewOutputs[msg.agent];
          if (selectedAgent === msg.agent || msg.status === "done" || msg.status === "angry") {
            selectAgent(msg.agent);
          }
        } else if (selectedAgent === msg.agent) {
          renderInspectorContent(msg.agent);
        }

        if (msg.status === "working") {
          isPipelineRunning = true;
          clearIdleTimers(ag);
          ag.busyMode = "returning_work";
          ag.heldItem = msg.agent === "messenger" ? "phone" : null;
          ag.activityLabel = "Lucrează la birou (monitor activ) 💻";

          if (prevStatus !== "working") {
            addFeedLog(`💻 ${prof.name} (${ag.ws.label}) a început lucrul la monitor.`, "working");
          }

          sendAgentToOwnDesk(ag, true, () => {
            ag.busyMode = "none";
          });
        } else if (msg.status === "angry") {
          clearIdleTimers(ag);
          ag.activityLabel = "Eroare / Reîncearcă! 💢";
          setBubble(msg.agent, "Am găsit o problemă! 💢 Trebuie refăcut!", 3000, "angry");
          addFeedLog(`💢 ${prof.name} (${ag.ws.label}) a intrat în starea ANGRY / RETRY!`, "angry");
          if (ag.pose !== "seated_desk") {
            sendAgentToOwnDesk(ag, true);
          }
        } else if (msg.status === "done") {
          ag.heldItem = null;
          ag.activityLabel = "Sarcină finalizată ✅";
          addFeedLog(`✅ ${prof.name} (${ag.ws.label}) a finalizat etapa (done).`, "handoff");

          if (msg.agent === "coder" || msg.agent === "messenger") {
            loadProjectFiles();
          }

          // Când `messenger` finalizează ultimul pas, pipeline-ul principal s-a încheiat
          if (msg.agent === "messenger") {
            isPipelineRunning = false;
          }
        } else if (msg.status === "idle") {
          if (ag.busyMode === "none") {
            ag.activityLabel = ag.pose === "seated_desk" ? "La birou" : "În birou";
            ag.nextIdleAt = performance.now() + 2500 + Math.random() * 4500;
          }
          // Dacă toți agenții au revenit pe idle, eliberăm flag-ul de pipeline
          if (Object.values(agents).every((a) => a.status === "idle")) {
            isPipelineRunning = false;
          }
        }

        syncStatusUI();
      }

      if (msg.type === "shout") {
        const ag = agents[msg.agent];
        if (!ag) return;
        const bubbleKind = ag.status === "angry" ? "angry" : "shout";
        setBubble(msg.agent, msg.text, 3800, bubbleKind);
        addFeedLog(`📢 ${ag.ws.label}: „${msg.text}”`, bubbleKind === "angry" ? "angry" : "shout");

        // Dacă strigă către un coleg anume la predarea ștafetei, colegul răspunde scurt
        if (msg.target && agents[msg.target]) {
          const senderProf = CHARACTER_PROFILES[msg.agent];
          setBubble(
            msg.target,
            `Am auzit, ${senderProf.name}! Adu documentele la birou! 👋`,
            2500,
            "talk"
          );
        }
      }

      if (msg.type === "handoff") {
        isPipelineRunning = true;
        executePhysicalHandoff(msg.from, msg.to, msg.summary || "Document", msg.handoff_id);
      }

      if (msg.type === "evolution" && msg.data) {
        evolutionState = msg.data;
        renderEvolutionUI();

        const ev = msg.data.last_run_event;
        if (ev) {
          addFeedLog(
            `⭐ Evoluție actualizată (+XP pentru echipă) • Lecție memorată: „${ev.lesson_added || ""}”`,
            "handoff"
          );
          if (Array.isArray(ev.level_ups)) {
            for (const lu of ev.level_ups) {
              const prof = CHARACTER_PROFILES[lu.agent];
              const agObj = agents[lu.agent];
              if (prof && agObj) {
                setBubble(lu.agent, `🎉 LEVEL UP! Am urcat la Lv. ${lu.new_level}!`, 4000, "shout");
                addFeedLog(
                  `🏆 LEVEL UP! ${prof.name} (${agObj.ws.label}) a avansat la Lv. ${lu.new_level}!`,
                  "shout"
                );
              }
            }
          }
        }
      }
    };
  }

  connectWebSocket();

  document.getElementById("startBtn").addEventListener("click", async () => {
    if (isRetrySimRunning) return;
    const promptEl = document.getElementById("promptInput");
    const prompt = promptEl.value.trim() || "Aplicație web modernă de notițe și task-uri";
    if (!promptEl.value.trim()) {
      promptEl.value = prompt;
    }
    const projectName = document.getElementById("projectName").value.trim() || "proiect_laptop";
    const provider = document.getElementById("providerSelect").value;
    const resetCheck = document.getElementById("resetProjectCheck");
    const resetProject = Boolean(resetCheck?.checked);
    const hasExisting = currentProjectFiles.some((f) => f.path.toLowerCase() !== "main_draft.txt");

    // Curățăm output-urile anterioare pentru noua rulare
    for (const k of Object.keys(realOutputs)) delete realOutputs[k];
    for (const k of Object.keys(retryPreviewOutputs)) delete retryPreviewOutputs[k];
    isPipelineRunning = true;
    renderInspectorContent(selectedAgent);
    syncStatusUI();

    const modeMsg = resetProject
      ? "resetare de la zero"
      : hasExisting
      ? "editare proiect existent"
      : "proiect nou";
    addFeedLog(`🚀 Pornit (${modeMsg}): «${projectName}» [${provider}] — „${prompt}”`, "shout");

    if (resetCheck) resetCheck.checked = false;

    await fetch("/api/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        project_name: projectName,
        provider,
        reset_project: resetProject,
      }),
    });

    loadProjectFiles();
  });

  addFeedLog(
    "👋 Biroul izometric este online! Agenții iau cafea, se relaxează și discută până pornești un proiect.",
    "chat"
  );
  selectAgent("brainstorm");
  loadInitialEvolution();
  loadProjectFiles();
  requestAnimationFrame(renderScene);
})();
