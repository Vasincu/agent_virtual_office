// ============================================================================
// sprites.js — Sprite-uri Pixel-Art Procedurale pentru Agenți + Robot + Obiecte
// Animații pentru: tastat pe scaun, mers 4 direcții, stat pe canapea,
// ținut ceașcă de cafea, dus dosar la coleg și frustrare (💢 angry / retry)
// ============================================================================
(() => {
const CHARACTER_PROFILES = {
  brainstorm: {
    name: "Alex",
    role: "Brainstorming",
    isRobot: false,
    hairColor: "#facc15",
    hairShade: "#ca8a04",
    hairStyle: "spiky",
    skinColor: "#fed7aa",
    shirtColor: "#2563eb",
    shirtShade: "#1d4ed8",
    pantsColor: "#1e293b",
    accessory: "hoodie",
  },
  ideas: {
    name: "Maya",
    role: "Idei Proiect",
    isRobot: false,
    hairColor: "#a855f7",
    hairShade: "#7e22ce",
    hairStyle: "long",
    skinColor: "#fde68a",
    shirtColor: "#6366f1",
    shirtShade: "#4338ca",
    pantsColor: "#1e1b4b",
    accessory: "badge",
  },
  planner: {
    name: "Vlad",
    role: "Planificare",
    isRobot: false,
    hairColor: "#78350f",
    hairShade: "#451a03",
    hairStyle: "neat",
    skinColor: "#fed7aa",
    shirtColor: "#d6bfa3",
    shirtShade: "#a88f70",
    pantsColor: "#1e293b",
    accessory: "collar",
  },
  coder: {
    name: "Radu",
    role: "Coding",
    isRobot: false,
    hairColor: "#ef4444",
    hairShade: "#b91c1c",
    hairStyle: "spiky",
    skinColor: "#fed7aa",
    shirtColor: "#1d4ed8",
    shirtShade: "#1e3a8a",
    pantsColor: "#0f172a",
    accessory: "headphones",
  },
  reviewer: {
    name: "Elena",
    role: "Reviewer",
    isRobot: false,
    hairColor: "#1e293b",
    hairShade: "#090d16",
    hairStyle: "bob",
    skinColor: "#fde68a",
    shirtColor: "#64748b",
    shirtShade: "#475569",
    pantsColor: "#0f172a",
    accessory: "glasses",
  },
  messenger: {
    name: "Robo-Msg",
    role: "Mesaje",
    isRobot: true,
    bodyColor: "#2dd4bf",
    bodyShade: "#0d9488",
    earColor: "#f97316",
    pantsColor: "#64748b",
  },
};

// Desenează personajul la coordonatele (wx, wy) pe buffer-ul pixel-art worldCanvas
function drawAgentCharacter(g, agentId, agentState, now, isSelected) {
  const prof = CHARACTER_PROFILES[agentId];
  if (!prof) return;

  const isAngry = agentState.status === "angry";
  const isWorking = agentState.status === "working";
  const pose = agentState.pose; // "seated_desk" | "seated_sofa" | "walking" | "standing"
  const facing = agentState.facing || "SE"; // "NW" | "NE" | "SW" | "SE"
  const facingFront = facing === "SW" || facing === "SE";

  // Tremurat rapid când agentul e nervos (error / retry)
  const shakeX = isAngry ? Math.round(Math.sin(now / 32) * 1.8) : 0;
  const walkBounce =
    pose === "walking" ? Math.abs(Math.round(Math.sin(agentState.walkPhase) * 1.6)) : 0;
  const typingBob =
    pose === "seated_desk" && isWorking ? Math.round(Math.sin(now / 110) * 0.7) : 0;

  const x = Math.round(agentState.wx + shakeX);
  const y = Math.round(agentState.wy - walkBounce + typingBob);

  // Halo pe podea când e selectat sau nervos
  if (isSelected || isAngry) {
    g.fillStyle = isAngry ? "rgba(239, 68, 68, 0.36)" : "rgba(56, 189, 248, 0.34)";
    g.beginPath();
    g.ellipse(x, agentState.wy + 2, 9, 4.5, 0, 0, Math.PI * 2);
    g.fill();
  }

  // Umbră sub picioare
  g.fillStyle = "rgba(15, 23, 42, 0.28)";
  g.beginPath();
  g.ellipse(x, agentState.wy + 1.5, 6.5, 3.2, 0, 0, Math.PI * 2);
  g.fill();

  if (prof.isRobot) {
    drawRobotSprite(g, prof, x, y, pose, facing, facingFront, isWorking, isAngry, agentState, now);
  } else {
    drawHumanSprite(g, prof, x, y, pose, facing, facingFront, isWorking, isAngry, agentState, now);
  }

  // Dacă stă pe scaunul de birou cu spatele 3/4 (NW sau NE), desenăm spătarul ergonomic în spatele/dreapta lui
  if (pose === "seated_desk") {
    const backOffsetX = facing === "NW" ? 3 : -3;
    g.fillStyle = "#1e293b";
    g.fillRect(x + backOffsetX - 4, y - 14, 8, 9);
    g.fillStyle = "#334155";
    g.fillRect(x + backOffsetX - 3, y - 13, 6, 7);
  }

  // Obiect ținut în mână (ceașcă de cafea / dosar handoff / raport bug / telefon)
  if (agentState.heldItem) {
    drawHeldItem(g, x, y, facing, agentState.heldItem, now);
  }

  // Animație de frustrare 💢 când status === "angry"
  if (isAngry) {
    drawAngerEffect(g, x, y - 28, now);
  } else if (pose === "seated_desk" && isWorking) {
    // Mici particule pixel de productivitate deasupra monitorului/capului
    drawWorkingSpark(g, x, y - 27, agentId, now);
  }
}

function drawHumanSprite(g, prof, x, y, pose, facing, facingFront, isWorking, isAngry, st, now) {
  // 1. Picioare (mers vs stat jos)
  const legSwing = pose === "walking" ? Math.round(Math.sin(st.walkPhase) * 2.5) : 0;
  g.fillStyle = prof.pantsColor;
  if (pose === "seated_desk" || pose === "seated_sofa") {
    const kneeDir = facing === "NW" || facing === "SW" ? -2 : 2;
    g.fillRect(x - 3 + kneeDir, y - 6, 6, 4);
    g.fillStyle = "#090d16";
    g.fillRect(x - 3 + kneeDir, y - 2, 5, 2);
  } else {
    // Picior stâng + drept în mișcare
    g.fillRect(x - 4, y - 6 + Math.max(0, legSwing), 3, 6 - Math.max(0, legSwing));
    g.fillRect(x + 1, y - 6 + Math.max(0, -legSwing), 3, 6 - Math.max(0, -legSwing));
    // Pantofi pixel
    g.fillStyle = "#090d16";
    g.fillRect(x - 4, y - 1, 3, 2);
    g.fillRect(x + 1, y - 1, 3, 2);
  }

  // 2. Trunchi / Haine
  const bodyY = pose === "seated_desk" || pose === "seated_sofa" ? y - 14 : y - 15;
  g.fillStyle = isAngry ? "#dc2626" : prof.shirtColor;
  g.fillRect(x - 5, bodyY, 10, 9);
  g.fillStyle = isAngry ? "#991b1b" : prof.shirtShade;
  g.fillRect(x - 5, bodyY + 6, 10, 3);

  if (prof.accessory === "collar" && facingFront) {
    g.fillStyle = "#f8fafc";
    g.fillRect(x - 2, bodyY, 4, 2);
  } else if (prof.accessory === "headphones") {
    g.fillStyle = "#38bdf8";
    g.fillRect(x - 4, bodyY, 2, 2);
    g.fillRect(x + 2, bodyY, 2, 2);
  }

  // 3. Brațe (tastează rapid când lucrează, balansează la mers)
  const armSwing =
    pose === "walking"
      ? Math.round(Math.cos(st.walkPhase) * 2)
      : pose === "seated_desk" && isWorking
      ? Math.round(Math.sin(now / 70) * 1.5)
      : 0;

  g.fillStyle = isAngry ? "#ef4444" : prof.shirtShade;
  if (pose === "seated_desk") {
    const reachX = facing === "NW" ? -6 : 4;
    g.fillRect(x + reachX, bodyY + 2 + armSwing, 3, 4);
    g.fillStyle = prof.skinColor;
    g.fillRect(x + reachX + (facing === "NW" ? -1 : 2), bodyY + 3 - armSwing, 2, 2);
  } else {
    g.fillRect(x - 7, bodyY + 1 + armSwing, 2, 6);
    g.fillRect(x + 5, bodyY + 1 - armSwing, 2, 6);
    g.fillStyle = prof.skinColor;
    g.fillRect(x - 7, bodyY + 6 + armSwing, 2, 2);
    g.fillRect(x + 5, bodyY + 6 - armSwing, 2, 2);
  }

  // 4. Cap & Expresie facială
  const headY = bodyY - 9;
  g.fillStyle = isAngry ? "#fca5a5" : prof.skinColor;
  g.fillRect(x - 4, headY + 1, 8, 8);

  if (facingFront) {
    // Ochi pixel expresivi
    const blink = Math.floor(now / 180) % 19 === 0;
    g.fillStyle = "#0f172a";
    if (isAngry) {
      // Sprâncene încruntate
      g.fillRect(x - 3, headY + 3, 2, 1);
      g.fillRect(x + 1, headY + 3, 2, 1);
      g.fillRect(x - 2, headY + 4, 1, 2);
      g.fillRect(x + 1, headY + 4, 1, 2);
      g.fillRect(x - 2, headY + 7, 4, 1);
    } else if (!blink) {
      g.fillRect(x - 3, headY + 4, 1.5, 2);
      g.fillRect(x + 1.5, headY + 4, 1.5, 2);
    }
    if (prof.accessory === "glasses") {
      g.strokeStyle = "#38bdf8";
      g.lineWidth = 0.8;
      g.strokeRect(x - 3.5, headY + 3.5, 3, 2.5);
      g.strokeRect(x + 0.5, headY + 3.5, 3, 2.5);
    }
  } else {
    // Profil 3/4 când privește spre NW / NE
    const sideX = facing === "NW" ? x - 4 : x + 3;
    g.fillStyle = "#0f172a";
    g.fillRect(sideX, headY + 4, 1, 2);
  }

  // 5. Păr distinct pentru fiecare personaj (țepi, lung, bob, clasic)
  g.fillStyle = prof.hairColor;
  g.fillRect(x - 5, headY - 1, 10, 3);

  if (prof.hairStyle === "spiky") {
    g.fillRect(x - 6, headY - 3, 3, 3);
    g.fillRect(x - 1, headY - 4, 3, 3);
    g.fillRect(x + 3, headY - 3, 3, 3);
  } else if (prof.hairStyle === "long") {
    g.fillRect(x - 5, headY, 2, 7);
    g.fillRect(x + 3, headY, 2, 7);
    if (!facingFront) {
      g.fillStyle = prof.hairShade;
      g.fillRect(x - 4, headY + 1, 8, 7);
    }
  } else if (prof.hairStyle === "bob") {
    g.fillRect(x - 5, headY, 2, 6);
    g.fillRect(x + 3, headY, 2, 6);
    if (!facingFront) {
      g.fillStyle = prof.hairShade;
      g.fillRect(x - 4, headY + 1, 8, 5);
    }
  } else {
    // neat
    if (!facingFront) {
      g.fillStyle = prof.hairShade;
      g.fillRect(x - 4, headY + 1, 8, 4);
    }
  }
}

// Sprite special pentru Robotul de la Mesaje (inspirat direct din imaginea de referință!)
function drawRobotSprite(g, prof, x, y, pose, facing, facingFront, isWorking, isAngry, st, now) {
  const legSwing = pose === "walking" ? Math.round(Math.sin(st.walkPhase) * 2.2) : 0;

  // Picioare metalice articulate
  g.fillStyle = "#64748b";
  if (pose === "seated_desk" || pose === "seated_sofa") {
    g.fillRect(x - 4, y - 5, 7, 4);
  } else {
    g.fillRect(x - 4, y - 6 + Math.max(0, legSwing), 3, 6 - Math.max(0, legSwing));
    g.fillRect(x + 1, y - 6 + Math.max(0, -legSwing), 3, 6 - Math.max(0, -legSwing));
  }

  const bodyY = pose === "seated_desk" || pose === "seated_sofa" ? y - 14 : y - 15;
  // Corp robot turcoaz/mentă + accente cupru
  g.fillStyle = isAngry ? "#ef4444" : prof.bodyColor;
  g.fillRect(x - 5, bodyY, 10, 9);
  g.fillStyle = prof.bodyShade;
  g.fillRect(x - 4, bodyY + 2, 8, 5);
  // Led piept
  g.fillStyle = isWorking ? "#fde047" : "#67e8f9";
  g.fillRect(x - 2, bodyY + 3, 4, 2);

  // Brațe metalice
  const armBob = pose === "seated_desk" && isWorking ? Math.round(Math.sin(now / 75) * 1.5) : 0;
  g.fillStyle = "#94a3b8";
  g.fillRect(x - 7, bodyY + 1 + armBob, 2, 6);
  g.fillRect(x + 5, bodyY + 1 - armBob, 2, 6);

  // Cap CRT iconic cu urechi portocalii și antenă luminoasă
  const headY = bodyY - 10;
  g.fillStyle = isAngry ? "#f87171" : prof.bodyColor;
  g.fillRect(x - 6, headY, 12, 9);

  // Urechi portocalii laterale
  g.fillStyle = prof.earColor;
  g.fillRect(x - 7, headY + 2, 1, 4);
  g.fillRect(x + 6, headY + 2, 1, 4);

  // Antenă deasupra capului
  g.fillStyle = "#94a3b8";
  g.fillRect(x - 1, headY - 4, 2, 4);
  g.fillStyle = Math.floor(now / 260) % 2 === 0 ? "#f97316" : "#38bdf8";
  g.fillRect(x - 1.5, headY - 5, 3, 2);

  // Ecranul CRT al feței (vizibil clar)
  g.fillStyle = isAngry ? "#450a0a" : "#091e26";
  g.fillRect(x - 4, headY + 2, 8, 5);

  // Ochi LED pe ecranul CRT
  g.fillStyle = isAngry ? "#f87171" : isWorking ? "#4ade80" : "#38bdf8";
  if (isAngry) {
    g.fillRect(x - 3, headY + 3, 2, 2);
    g.fillRect(x + 1, headY + 3, 2, 2);
  } else {
    g.fillRect(x - 3, headY + 3.5, 2, 1.5);
    g.fillRect(x + 1, headY + 3.5, 2, 1.5);
  }
}

// Obiecte purtate în mână (Ceașcă de cafea aburindă, Dosar galben de handoff, Raport roșu, Telefon)
function drawHeldItem(g, x, y, facing, itemType, now) {
  const dirX = facing === "NW" || facing === "SW" ? -8 : 6;
  const ix = x + dirX;
  const iy = y - 11;

  if (itemType === "coffee") {
    // Ceașcă albă cu cafea caldă
    g.fillStyle = "#f8fafc";
    g.fillRect(ix, iy, 4, 5);
    g.fillStyle = "#78350f";
    g.fillRect(ix + 1, iy + 1, 2, 2);
    // Abur deasupra cănii
    const s = Math.floor((now / 240) % 4);
    g.fillStyle = "rgba(248, 250, 252, 0.78)";
    g.fillRect(ix + 1, iy - 2 - s, 1.5, 1.5);
  } else if (itemType === "folder" || itemType === "bug_report") {
    // Dosar / document fizic dus la colegul următor!
    g.fillStyle = itemType === "bug_report" ? "#ef4444" : "#f59e0b";
    g.fillRect(ix - 1, iy - 1, 7, 6);
    g.fillStyle = "#f8fafc";
    g.fillRect(ix, iy - 2, 5, 2);
    g.fillStyle = itemType === "bug_report" ? "#fca5a5" : "#fde047";
    g.fillRect(ix, iy + 1, 5, 3);
  } else if (itemType === "phone") {
    g.fillStyle = "#0f172a";
    g.fillRect(ix, iy - 1, 4, 6);
    g.fillStyle = "#38bdf8";
    g.fillRect(ix + 0.5, iy, 3, 4);
  }
}

// Simbol pixel-art de nervozitate 💢 + aburi roșii
function drawAngerEffect(g, x, y, now) {
  const pulse = Math.sin(now / 110) * 1.2;
  const ay = Math.round(y + pulse);

  // Crucea roșie 💢 de frustrare
  g.fillStyle = "#ef4444";
  g.fillRect(x - 4, ay - 3, 3, 1.5);
  g.fillRect(x - 2.5, ay - 4.5, 1.5, 3);

  g.fillRect(x + 1, ay - 3, 3, 1.5);
  g.fillRect(x + 1, ay - 4.5, 1.5, 3);

  g.fillRect(x - 4, ay + 1, 3, 1.5);
  g.fillRect(x - 2.5, ay + 1, 1.5, 3);

  g.fillRect(x + 1, ay + 1, 3, 1.5);
  g.fillRect(x + 1, ay + 1, 1.5, 3);
}

// Mici pixeli luminoși când agentul lucrează intens la birou
function drawWorkingSpark(g, x, y, agentId, now) {
  const step = Math.floor(now / 260) % 4;
  const py = y - step;
  const colors = {
    brainstorm: "#fde047",
    ideas: "#c084fc",
    planner: "#38bdf8",
    coder: "#4ade80",
    reviewer: "#fb7185",
    messenger: "#2dd4bf",
  };
  g.fillStyle = colors[agentId] || "#38bdf8";
  g.fillRect(x - 3 + (step % 2) * 5, py, 2, 2);
}

window.OfficeSprites = {
  CHARACTER_PROFILES,
  drawAgentCharacter,
};
})();
