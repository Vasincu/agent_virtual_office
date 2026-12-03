// ============================================================================
// office_map.js — Grilă izometrică 18x18, A* Pathfinding & Randare Pixel-Art
// Fără nicio imagine statică de fundal: tot biroul este desenat procedural live
// ============================================================================
(() => {
const GRID_COLS = 18;
const GRID_ROWS = 18;
const TILE_W = 32;
const TILE_H = 16;
const WALL_H = 66;

// Dimensiunea buffer-ului intern pixel-art (scalat crisp cu imageSmoothingEnabled = false)
const WORLD_W = 640;
const WORLD_H = 400;
const ORIGIN_X = 320;
const ORIGIN_Y = 82;

// Definițiile celor 6 posturi de lucru pe grila logică (col, row)
// Orientare:
//   "NW" -> biroul e pe axa row (ex: (3,9)-(3,10)), scaunul la col+1 (ex: (4,10)) privește spre col-1
//   "NE" -> biroul e pe axa col (ex: (5,3)-(6,3)), scaunul la row+1 (ex: (5,4)) privește spre row-1
const WORKSTATIONS = [
  {
    id: "brainstorm",
    label: "Brainstorming",
    deskTiles: [
      { col: 3, row: 9 },
      { col: 3, row: 10 },
    ],
    chairTile: { col: 4, row: 10 },
    visitorTile: { col: 5, row: 10 },
    facing: "NW",
    accent: "#facc15",
    propType: "lightbulb",
  },
  {
    id: "ideas",
    label: "Idei Proiect",
    deskTiles: [
      { col: 5, row: 3 },
      { col: 6, row: 3 },
    ],
    chairTile: { col: 5, row: 4 },
    visitorTile: { col: 6, row: 5 },
    facing: "NE",
    accent: "#c084fc",
    propType: "target",
  },
  {
    id: "planner",
    label: "Planificare",
    deskTiles: [
      { col: 10, row: 3 },
      { col: 11, row: 3 },
    ],
    chairTile: { col: 10, row: 4 },
    visitorTile: { col: 10, row: 5 },
    facing: "NE",
    accent: "#38bdf8",
    propType: "blueprint",
  },
  {
    id: "coder",
    label: "Coding",
    deskTiles: [
      { col: 10, row: 13 },
      { col: 10, row: 14 },
    ],
    chairTile: { col: 11, row: 14 },
    visitorTile: { col: 11, row: 13 },
    facing: "NW",
    accent: "#4ade80",
    propType: "cactus",
  },
  {
    id: "reviewer",
    label: "Reviewer",
    deskTiles: [
      { col: 4, row: 13 },
      { col: 4, row: 14 },
    ],
    chairTile: { col: 5, row: 14 },
    visitorTile: { col: 6, row: 14 },
    facing: "NW",
    accent: "#fb7185",
    propType: "diff",
  },
  {
    id: "messenger",
    label: "Mesaje",
    deskTiles: [
      { col: 13, row: 9 },
      { col: 13, row: 10 },
    ],
    chairTile: { col: 14, row: 10 },
    visitorTile: { col: 14, row: 11 },
    facing: "NW",
    accent: "#2dd4bf",
    propType: "antenna",
  },
];

// Puncte de interes pentru comportamentul autonom (idle)
const OFFICE_SPOTS = {
  coffeeQueue: [
    { col: 11, row: 1, facing: "NE" },
    { col: 12, row: 1, facing: "NE" },
  ],
  sofaSeats: [
    { col: 14, row: 2, facing: "SW" },
    { col: 15, row: 2, facing: "SW" },
    { col: 16, row: 2, facing: "SW" },
  ],
  loungeStand: [
    { col: 14, row: 4, facing: "NE" },
    { col: 16, row: 4, facing: "NW" },
    { col: 13, row: 3, facing: "SE" },
  ],
  poi: [
    { col: 1, row: 2, facing: "NW", tag: "bookshelf", line: "Răsfoiesc puțină documentație..." },
    { col: 1, row: 12, facing: "NW", tag: "whiteboard", line: "Mă uit pe diagrama de arhitectură." },
    { col: 2, row: 16, facing: "NW", tag: "servers", line: "Serverele torc liniștit, latență 4ms!" },
    { col: 7, row: 4, facing: "NE", tag: "printer3d", line: "Ce tare iese prototipul la imprimanta 3D!" },
    { col: 7, row: 8, facing: "SE", tag: "hub", line: "Fluxul de date din nucleu e stabil." },
    { col: 10, row: 8, facing: "NW", tag: "hub", line: "Sincronizez contextul cu echipa." },
  ],
};

// Obiecte statice pe grilă (pentru coliziuni + depth-sorting)
const STATIC_PROPS = [
  // Colț Nord & Bibliotecă
  { type: "plant", tiles: [{ col: 0, row: 0 }], anchor: { col: 0, row: 0 } },
  { type: "bookshelf", tiles: [{ col: 0, row: 1 }, { col: 0, row: 2 }], anchor: { col: 0.4, row: 1.5 } },

  // Imprimantă 3D lângă Idei Proiect
  { type: "printer3d", tiles: [{ col: 7, row: 3 }], anchor: { col: 7, row: 3 } },

  // Automat de cafea (Coffee Machine Corner) sub ceasul LIVE
  { type: "coffee_machine", tiles: [{ col: 11, row: 0 }, { col: 12, row: 0 }], anchor: { col: 11.5, row: 0.3 } },
  { type: "plant", tiles: [{ col: 13, row: 0 }], anchor: { col: 13, row: 0 } },

  // Whiteboard & Plante pe peretele de Vest
  { type: "whiteboard", tiles: [{ col: 0, row: 12 }, { col: 0, row: 13 }], anchor: { col: 0.2, row: 12.2 } },
  { type: "plant", tiles: [{ col: 0, row: 15 }], anchor: { col: 0, row: 15 } },

  // Rack-ul dublu de servere în Sud-Vest
  {
    type: "server_rack",
    tiles: [
      { col: 0, row: 16 },
      { col: 0, row: 17 },
      { col: 1, row: 16 },
      { col: 1, row: 17 },
    ],
    anchor: { col: 0.8, row: 16.5 },
  },

  // Zona de Lounge în Est (canapea la peretele NE cu fața spre măsuță + plante)
  {
    type: "sofa",
    tiles: [
      { col: 14, row: 1 },
      { col: 15, row: 1 },
      { col: 16, row: 1 },
    ],
    anchor: { col: 15, row: 1.2 },
  },
  { type: "plant", tiles: [{ col: 17, row: 1 }], anchor: { col: 17, row: 1 } },
  { type: "coffee_table", tiles: [{ col: 15, row: 3 }], anchor: { col: 15, row: 3.2 } },
  { type: "plant", tiles: [{ col: 17, row: 5 }], anchor: { col: 17, row: 5 } },

  // Cubul central de date (Hub-ul luminos din mijlocul biroului)
  {
    type: "central_cube",
    tiles: [
      { col: 8, row: 8 },
      { col: 9, row: 8 },
      { col: 8, row: 9 },
      { col: 9, row: 9 },
    ],
    anchor: { col: 8.6, row: 8.6 },
  },

  // Plante decorative la marginea de Sud
  { type: "plant", tiles: [{ col: 3, row: 17 }], anchor: { col: 3, row: 17 } },
  { type: "plant", tiles: [{ col: 8, row: 17 }], anchor: { col: 8, row: 17 } },
  { type: "plant", tiles: [{ col: 16, row: 16 }], anchor: { col: 16, row: 16 } },
];

// Construim matricea de coliziuni
const blockedGrid = Array.from({ length: GRID_ROWS }, () => Array(GRID_COLS).fill(false));
for (const prop of STATIC_PROPS) {
  for (const t of prop.tiles) {
    if (t.row >= 0 && t.row < GRID_ROWS && t.col >= 0 && t.col < GRID_COLS) {
      blockedGrid[t.row][t.col] = true;
    }
  }
}
for (const ws of WORKSTATIONS) {
  for (const t of ws.deskTiles) {
    blockedGrid[t.row][t.col] = true;
  }
}

function isoToWorld(col, row) {
  return {
    x: Math.round(ORIGIN_X + (col - row) * (TILE_W / 2)),
    y: Math.round(ORIGIN_Y + (col + row) * (TILE_H / 2)),
  };
}

function isoCenterToWorld(col, row) {
  return {
    x: ORIGIN_X + (col - row) * (TILE_W / 2),
    y: ORIGIN_Y + (col + row) * (TILE_H / 2) + TILE_H / 2,
  };
}

function worldToIso(wx, wy) {
  const dx = wx - ORIGIN_X;
  const dy = wy - ORIGIN_Y;
  const col = Math.floor((dx / (TILE_W / 2) + dy / (TILE_H / 2)) / 2);
  const row = Math.floor((dy / (TILE_H / 2) - dx / (TILE_W / 2)) / 2);
  return { col, row };
}

function isTileWalkable(col, row, agentId = null) {
  if (col < 0 || col >= GRID_COLS || row < 0 || row >= GRID_ROWS) return false;
  if (blockedGrid[row][col]) return false;

  // Scaunele altor agenți sunt evitate ca să nu treacă nimeni prin colegul așezat
  for (const ws of WORKSTATIONS) {
    if (ws.id !== agentId && ws.chairTile.col === col && ws.chairTile.row === row) {
      return false;
    }
  }
  return true;
}

// ============================================================================
// A* Pathfinding pe grila logică 18x18 (cu ocolire garantată a birourilor)
// ============================================================================
function findPath(startCol, startRow, goalCol, goalRow, agentId = null) {
  const sc = Math.max(0, Math.min(GRID_COLS - 1, Math.round(startCol)));
  const sr = Math.max(0, Math.min(GRID_ROWS - 1, Math.round(startRow)));
  const gc = Math.max(0, Math.min(GRID_COLS - 1, Math.round(goalCol)));
  const gr = Math.max(0, Math.min(GRID_ROWS - 1, Math.round(goalRow)));

  if (sc === gc && sr === gr) return [];

  const key = (c, r) => `${c},${r}`;
  const open = [{ col: sc, row: sr, g: 0, f: Math.abs(gc - sc) + Math.abs(gr - sr) }];
  const cameFrom = new Map();
  const gScore = new Map([[key(sc, sr), 0]]);
  const closed = new Set();

  const dirs = [
    { dc: 1, dr: 0, cost: 1 },
    { dc: -1, dr: 0, cost: 1 },
    { dc: 0, dr: 1, cost: 1 },
    { dc: 0, dr: -1, cost: 1 },
    // Diagonale permise doar când ambele celule adiacente sunt libere (nu taie colțul biroului!)
    { dc: 1, dr: 1, cost: 1.42, diag: true },
    { dc: 1, dr: -1, cost: 1.42, diag: true },
    { dc: -1, dr: 1, cost: 1.42, diag: true },
    { dc: -1, dr: -1, cost: 1.42, diag: true },
  ];

  while (open.length > 0) {
    open.sort((a, b) => a.f - b.f);
    const current = open.shift();
    const cKey = key(current.col, current.row);

    if (current.col === gc && current.row === gr) {
      const path = [];
      let cur = { col: gc, row: gr };
      while (cur.col !== sc || cur.row !== sr) {
        path.push(cur);
        cur = cameFrom.get(key(cur.col, cur.row));
        if (!cur) break;
      }
      path.reverse();
      return path;
    }

    closed.add(cKey);

    for (const d of dirs) {
      const nc = current.col + d.dc;
      const nr = current.row + d.dr;
      const nKey = key(nc, nr);
      if (closed.has(nKey)) continue;

      const isGoal = nc === gc && nr === gr;
      if (!isGoal && !isTileWalkable(nc, nr, agentId)) continue;
      if (isGoal && blockedGrid[nr]?.[nc]) continue;

      if (d.diag) {
        if (
          !isTileWalkable(current.col + d.dc, current.row, agentId) ||
          !isTileWalkable(current.col, current.row + d.dr, agentId)
        ) {
          continue;
        }
      }

      const tentativeG = current.g + d.cost;
      if (tentativeG < (gScore.get(nKey) ?? Infinity)) {
        cameFrom.set(nKey, { col: current.col, row: current.row });
        gScore.set(nKey, tentativeG);
        const h = Math.hypot(gc - nc, gr - nr);
        const existing = open.find((n) => n.col === nc && n.row === nr);
        if (existing) {
          existing.g = tentativeG;
          existing.f = tentativeG + h;
        } else {
          open.push({ col: nc, row: nr, g: tentativeG, f: tentativeG + h });
        }
      }
    }
  }

  return [];
}

// ============================================================================
// Utilitare geometrice Pixel-Art Izometrice
// ============================================================================
function drawIsoDiamond(g, x, y, w, h, fill, stroke = null) {
  g.beginPath();
  g.moveTo(x, y);
  g.lineTo(x + w / 2, y + h / 2);
  g.lineTo(x, y + h);
  g.lineTo(x - w / 2, y + h / 2);
  g.closePath();
  if (fill) {
    g.fillStyle = fill;
    g.fill();
  }
  if (stroke) {
    g.strokeStyle = stroke;
    g.lineWidth = 1;
    g.stroke();
  }
}

// Cub / prismă izometrică întinsă pe spanCol x spanRow celule, înălțime heightPx
// Pornind din celula de colț minCol, minRow
function drawIsoPrism(g, minCol, minRow, spanCol, spanRow, heightPx, colors, elevation = 0) {
  const pTop = isoToWorld(minCol, minRow);
  const pRight = isoToWorld(minCol + spanCol, minRow);
  const pBottom = isoToWorld(minCol + spanCol, minRow + spanRow);
  const pLeft = isoToWorld(minCol, minRow + spanRow);

  const z = elevation;
  const h = heightPx;

  // Fața Stânga-Jos (SW)
  g.beginPath();
  g.moveTo(pLeft.x, pLeft.y - z - h);
  g.lineTo(pBottom.x, pBottom.y - z - h);
  g.lineTo(pBottom.x, pBottom.y - z);
  g.lineTo(pLeft.x, pLeft.y - z);
  g.closePath();
  g.fillStyle = colors.left;
  g.fill();

  // Fața Dreapta-Jos (SE)
  g.beginPath();
  g.moveTo(pBottom.x, pBottom.y - z - h);
  g.lineTo(pRight.x, pRight.y - z - h);
  g.lineTo(pRight.x, pRight.y - z);
  g.lineTo(pBottom.x, pBottom.y - z);
  g.closePath();
  g.fillStyle = colors.right;
  g.fill();

  // Fața Superioară (Top)
  g.beginPath();
  g.moveTo(pTop.x, pTop.y - z - h);
  g.lineTo(pRight.x, pRight.y - z - h);
  g.lineTo(pBottom.x, pBottom.y - z - h);
  g.lineTo(pLeft.x, pLeft.y - z - h);
  g.closePath();
  g.fillStyle = colors.top;
  g.fill();

  if (colors.outline) {
    g.strokeStyle = colors.outline;
    g.lineWidth = 1;
    g.stroke();
  }
}

// ============================================================================
// Randarea Podelei, Covorului de Lounge, Canalelor de Date & Pereților cu Ferestre
// ============================================================================
function drawFloorAndWalls(g, now, selectedAgentId) {
  // Fundal exterior nocturn
  g.fillStyle = "#141821";
  g.fillRect(0, 0, WORLD_W, WORLD_H);

  // 1. Pereții din spate (NW și NE)
  // Peretele Stânga-Sus (NW): de la (0,0) la (0, GRID_ROWS)
  const nwStart = isoToWorld(0, 0);
  const nwEnd = isoToWorld(0, GRID_ROWS);
  g.beginPath();
  g.moveTo(nwStart.x, nwStart.y - WALL_H);
  g.lineTo(nwStart.x, nwStart.y);
  g.lineTo(nwEnd.x, nwEnd.y);
  g.lineTo(nwEnd.x, nwEnd.y - WALL_H);
  g.closePath();
  g.fillStyle = "#3b4456";
  g.fill();

  // Peretele Dreapta-Sus (NE): de la (0,0) la (GRID_COLS, 0)
  const neEnd = isoToWorld(GRID_COLS, 0);
  g.beginPath();
  g.moveTo(nwStart.x, nwStart.y - WALL_H);
  g.lineTo(neEnd.x, neEnd.y - WALL_H);
  g.lineTo(neEnd.x, neEnd.y);
  g.lineTo(nwStart.x, nwStart.y);
  g.closePath();
  g.fillStyle = "#323a4a";
  g.fill();

  // Muchia centrală a pereților + bordură superioară groasă
  g.strokeStyle = "#1d222c";
  g.lineWidth = 2;
  g.beginPath();
  g.moveTo(nwEnd.x, nwEnd.y - WALL_H);
  g.lineTo(nwStart.x, nwStart.y - WALL_H);
  g.lineTo(neEnd.x, neEnd.y - WALL_H);
  g.stroke();

  g.strokeStyle = "#252c38";
  g.lineWidth = 1;
  g.beginPath();
  g.moveTo(nwStart.x, nwStart.y - WALL_H);
  g.lineTo(nwStart.x, nwStart.y);
  g.stroke();

  // Plintă caldă la baza pereților
  g.fillStyle = "#54473f";
  g.beginPath();
  g.moveTo(nwStart.x, nwStart.y - 5);
  g.lineTo(nwStart.x, nwStart.y);
  g.lineTo(nwEnd.x, nwEnd.y);
  g.lineTo(nwEnd.x, nwEnd.y - 5);
  g.closePath();
  g.fill();

  g.fillStyle = "#483c35";
  g.beginPath();
  g.moveTo(nwStart.x, nwStart.y - 5);
  g.lineTo(neEnd.x, neEnd.y - 5);
  g.lineTo(neEnd.x, neEnd.y);
  g.lineTo(nwStart.x, nwStart.y);
  g.closePath();
  g.fill();

  // 2. Elemente pe pereți: Ferestre cu oraș animat, panou circuite, Ceas + LIVE, tablou
  drawWallWindowNW(g, 4.2, 6.8, now, false);
  drawWallCircuitBoardNW(g, 7.6, 9.6, now);
  drawWallWindowNW(g, 10.1, 11.9, now, false);

  drawWallWindowNE(g, 4.2, 6.8, now, false);
  drawWallWindowNE(g, 7.6, 9.9, now, false);
  drawWallClockAndLiveNE(g, 10.65, now);
  drawWallWindowNE(g, 14.3, 16.5, now, true); // fereastra cyberpunk roz/mov
  drawWallPosterNE(g, 16.9, 17.7);

  // 3. Podeaua în carouri calde + grosimea plăcii la Sud-Vest și Sud-Est
  for (let r = 0; r < GRID_ROWS; r++) {
    for (let c = 0; c < GRID_COLS; c++) {
      const p = isoToWorld(c, r);
      const isAlt = (c + r) % 2 === 0;

      // Zonă covor verde în Lounge (c: 13..17, r: 1..4)
      const isRug = c >= 13 && c <= 17 && r >= 1 && r <= 4;
      // Canale luminoase cyan pe podea spre cubul central
      const isTrack =
        ((c === 8 || c === 9) && r >= 3 && r <= 14) ||
        ((r === 8 || r === 9) && c >= 3 && c <= 14);

      let tileFill = isAlt ? "#ede0cf" : "#e3d3be";
      let tileStroke = "#d2c0a8";

      if (isRug) {
        tileFill = isAlt ? "#4d6b53" : "#446049";
        tileStroke = "#3b5440";
      } else if (isTrack) {
        tileFill = isAlt ? "#ccebf2" : "#bde3ec";
        tileStroke = "#8fd4e6";
      }

      drawIsoDiamond(g, p.x, p.y, TILE_W, TILE_H, tileFill, tileStroke);

      // Linie luminoasă animată pe canalele de date
      if (isTrack && !blockedGrid[r][c]) {
        const pulse = Math.sin(now / 260 - Math.hypot(c - 8.5, r - 8.5) * 0.9);
        if (pulse > 0.35) {
          g.fillStyle = "rgba(56, 189, 248, 0.48)";
          drawIsoDiamond(g, p.x, p.y + 4, TILE_W * 0.5, TILE_H * 0.5, "rgba(56, 189, 248, 0.42)", null);
        }
      }
    }
  }

  // Marginea groasă 3D a podelei în față (SW și SE)
  const swCorner = isoToWorld(0, GRID_ROWS);
  const sCorner = isoToWorld(GRID_COLS, GRID_ROWS);
  const seCorner = isoToWorld(GRID_COLS, 0);
  const slabH = 9;

  g.fillStyle = "#9e8b76";
  g.beginPath();
  g.moveTo(swCorner.x, swCorner.y);
  g.lineTo(sCorner.x, sCorner.y);
  g.lineTo(sCorner.x, sCorner.y + slabH);
  g.lineTo(swCorner.x, swCorner.y + slabH);
  g.closePath();
  g.fill();

  g.fillStyle = "#857360";
  g.beginPath();
  g.moveTo(sCorner.x, sCorner.y);
  g.lineTo(seCorner.x, seCorner.y);
  g.lineTo(seCorner.x, seCorner.y + slabH);
  g.lineTo(sCorner.x, sCorner.y + slabH);
  g.closePath();
  g.fill();

  // Evidențiere subtilă pe podea pentru postul selectat
  const selWs = WORKSTATIONS.find((w) => w.id === selectedAgentId);
  if (selWs) {
    const cp = isoToWorld(selWs.chairTile.col, selWs.chairTile.row);
    drawIsoDiamond(g, cp.x, cp.y, TILE_W, TILE_H, "rgba(56, 189, 248, 0.32)", "#38bdf8");
  }
}

// Ferestre pe peretele NW (axa row)
function drawWallWindowNW(g, rStart, rEnd, now, neon) {
  const p1 = isoToWorld(0, rStart);
  const p2 = isoToWorld(0, rEnd);
  const topOff = 52;
  const botOff = 18;

  // Ramă exterioară
  g.fillStyle = "#202632";
  g.beginPath();
  g.moveTo(p1.x, p1.y - topOff - 2);
  g.lineTo(p2.x, p2.y - topOff - 2);
  g.lineTo(p2.x, p2.y - botOff + 2);
  g.lineTo(p1.x, p1.y - botOff + 2);
  g.closePath();
  g.fill();

  // Cerul & clădirile văzute pe geam
  g.fillStyle = neon ? "#2c1d47" : "#4b6b88";
  g.beginPath();
  g.moveTo(p1.x + 2, p1.y - topOff + 1);
  g.lineTo(p2.x - 2, p2.y - topOff + 1);
  g.lineTo(p2.x - 2, p2.y - botOff - 1);
  g.lineTo(p1.x + 2, p1.y - botOff - 1);
  g.closePath();
  g.fill();

  // Siluete clădiri pixel-art în fereastră
  for (let i = 0; i < 4; i++) {
    const t = (i + 0.3) / 4;
    const bx = Math.round(p1.x + (p2.x - p1.x) * t);
    const by = Math.round(p1.y + (p2.y - p1.y) * t - botOff);
    const bh = 10 + ((i * 7) % 14);
    g.fillStyle = "#334b63";
    g.fillRect(bx - 4, by - bh, 6, bh - 2);
    if (Math.floor(now / 900 + i) % 2 === 0) {
      g.fillStyle = "#fde047";
      g.fillRect(bx - 2, by - bh + 3, 2, 2);
    }
  }

  // Bară mijloc fereastră
  const midX = (p1.x + p2.x) / 2;
  const midY = (p1.y + p2.y) / 2;
  g.strokeStyle = "#202632";
  g.lineWidth = 2;
  g.beginPath();
  g.moveTo(midX, midY - topOff);
  g.lineTo(midX, midY - botOff);
  g.stroke();
}

// Panou verde cu circuite pe peretele NW (deasupra Brainstorming)
function drawWallCircuitBoardNW(g, rStart, rEnd, now) {
  const p1 = isoToWorld(0, rStart);
  const p2 = isoToWorld(0, rEnd);
  const topOff = 48;
  const botOff = 22;

  g.fillStyle = "#162029";
  g.beginPath();
  g.moveTo(p1.x, p1.y - topOff);
  g.lineTo(p2.x, p2.y - topOff);
  g.lineTo(p2.x, p2.y - botOff);
  g.lineTo(p1.x, p1.y - botOff);
  g.closePath();
  g.fill();

  g.strokeStyle = "#4ade80";
  g.lineWidth = 1;
  const blink = Math.floor(now / 450) % 3;
  for (let i = 0; i < 4; i++) {
    const k = (i + 0.5) / 4;
    const cx = Math.round(p1.x + (p2.x - p1.x) * k);
    const cy = Math.round(p1.y + (p2.y - p1.y) * k);
    g.fillStyle = i === blink ? "#86efac" : "#22c55e";
    g.fillRect(cx - 2, cy - 38 + (i % 2) * 6, 4, 3);
  }
}

// Ferestre pe peretele NE (axa col)
function drawWallWindowNE(g, cStart, cEnd, now, neonCity) {
  const p1 = isoToWorld(cStart, 0);
  const p2 = isoToWorld(cEnd, 0);
  const topOff = 52;
  const botOff = 18;

  g.fillStyle = "#1e2430";
  g.beginPath();
  g.moveTo(p1.x, p1.y - topOff - 2);
  g.lineTo(p2.x, p2.y - topOff - 2);
  g.lineTo(p2.x, p2.y - botOff + 2);
  g.lineTo(p1.x, p1.y - botOff + 2);
  g.closePath();
  g.fill();

  g.fillStyle = neonCity ? "#2a1b4e" : "#486884";
  g.beginPath();
  g.moveTo(p1.x + 2, p1.y - topOff + 1);
  g.lineTo(p2.x - 2, p2.y - topOff + 1);
  g.lineTo(p2.x - 2, p2.y - botOff - 1);
  g.lineTo(p1.x + 2, p1.y - botOff - 1);
  g.closePath();
  g.fill();

  for (let i = 0; i < 4; i++) {
    const t = (i + 0.28) / 4;
    const bx = Math.round(p1.x + (p2.x - p1.x) * t);
    const by = Math.round(p1.y + (p2.y - p1.y) * t - botOff);
    const bh = 11 + ((i * 5 + 3) % 14);
    g.fillStyle = neonCity ? (i % 2 === 0 ? "#4c1d95" : "#831843") : "#2f475e";
    g.fillRect(bx - 2, by - bh, 6, bh - 2);
    g.fillStyle = neonCity ? "#f472b6" : "#bae6fd";
    if ((Math.floor(now / 700) + i) % 2 === 0) {
      g.fillRect(bx, by - bh + 3, 2, 2);
      g.fillRect(bx, by - bh + 7, 2, 2);
    }
  }

  const midX = (p1.x + p2.x) / 2;
  const midY = (p1.y + p2.y) / 2;
  g.strokeStyle = "#1e2430";
  g.lineWidth = 2;
  g.beginPath();
  g.moveTo(midX, midY - topOff);
  g.lineTo(midX, midY - botOff);
  g.stroke();
}

// Ceasul de perete + semnul luminos "LIVE" pe peretele NE
function drawWallClockAndLiveNE(g, colPos, now) {
  const p = isoToWorld(colPos, 0);
  const cx = p.x;
  const cy = p.y - 46;

  // Cadran ceas rotund pixel-art
  g.fillStyle = "#1e293b";
  g.beginPath();
  g.arc(cx, cy, 8, 0, Math.PI * 2);
  g.fill();

  g.fillStyle = "#f8fafc";
  g.beginPath();
  g.arc(cx, cy, 6, 0, Math.PI * 2);
  g.fill();

  // Limbi ceas animate în timp real
  const secAngle = (now / 1000) * ((Math.PI * 2) / 12) - Math.PI / 2;
  const minAngle = (now / 12000) * (Math.PI * 2) - Math.PI / 2;
  g.strokeStyle = "#0f172a";
  g.lineWidth = 1.2;
  g.beginPath();
  g.moveTo(cx, cy);
  g.lineTo(cx + Math.cos(minAngle) * 3.5, cy + Math.sin(minAngle) * 3.5);
  g.moveTo(cx, cy);
  g.lineTo(cx + Math.cos(secAngle) * 4.8, cy + Math.sin(secAngle) * 4.8);
  g.stroke();

  // Semnul roșu luminos "LIVE" sub ceas
  const pulse = 0.78 + 0.22 * Math.sin(now / 320);
  g.fillStyle = `rgba(220, 38, 38, ${pulse})`;
  g.fillRect(cx - 10, cy + 10, 20, 8);
  g.strokeStyle = "#fca5a5";
  g.lineWidth = 1;
  g.strokeRect(cx - 10, cy + 10, 20, 8);

  // Pixel-letters L I V E
  g.fillStyle = "#ffffff";
  // L
  g.fillRect(cx - 8, cy + 12, 1, 4);
  g.fillRect(cx - 8, cy + 15, 3, 1);
  // I
  g.fillRect(cx - 4, cy + 12, 1, 4);
  // V
  g.fillRect(cx - 1, cy + 12, 1, 3);
  g.fillRect(cx + 1, cy + 12, 1, 3);
  g.fillRect(cx, cy + 15, 1, 1);
  // E
  g.fillRect(cx + 4, cy + 12, 3, 1);
  g.fillRect(cx + 4, cy + 14, 2, 1);
  g.fillRect(cx + 4, cy + 15, 3, 1);
  g.fillRect(cx + 4, cy + 12, 1, 4);
}

// Tablou înrămat în dreapta pe peretele NE
function drawWallPosterNE(g, cStart, cEnd) {
  const p1 = isoToWorld(cStart, 0);
  const p2 = isoToWorld(cEnd, 0);
  g.fillStyle = "#5c3a28";
  g.beginPath();
  g.moveTo(p1.x, p1.y - 42);
  g.lineTo(p2.x, p2.y - 42);
  g.lineTo(p2.x, p2.y - 22);
  g.lineTo(p1.x, p1.y - 22);
  g.closePath();
  g.fill();

  g.fillStyle = "#be185d";
  g.fillRect(p1.x + 2, p1.y - 38, 8, 12);
  g.fillStyle = "#38bdf8";
  g.fillRect(p1.x + 4, p1.y - 34, 4, 6);
}

// ============================================================================
// Obiecte 3D Izometrice pe Grilă (sortate corect după adâncime Z cu personajele)
// ============================================================================
function drawStaticProp(g, prop, now, agentStates) {
  switch (prop.type) {
    case "plant":
      drawPlantProp(g, prop.anchor.col, prop.anchor.row, now);
      break;
    case "bookshelf":
      drawBookshelfProp(g);
      break;
    case "coffee_machine":
      drawCoffeeMachineProp(g, now);
      break;
    case "whiteboard":
      drawWhiteboardProp(g);
      break;
    case "server_rack":
      drawServerRackProp(g, now);
      break;
    case "printer3d":
      drawPrinter3DProp(g, now, agentStates?.ideas?.status === "working");
      break;
    case "sofa":
      drawSofaProp(g);
      break;
    case "coffee_table":
      drawCoffeeTableProp(g);
      break;
    case "central_cube":
      drawCentralCubeProp(g, now);
      break;
  }
}

function drawPlantProp(g, col, row, now) {
  const p = isoCenterToWorld(col, row);
  const sway = Math.round(Math.sin(now / 900 + col + row) * 0.8);

  // Umbră
  g.fillStyle = "rgba(15, 23, 42, 0.22)";
  g.beginPath();
  g.ellipse(p.x, p.y + 2, 8, 4, 0, 0, Math.PI * 2);
  g.fill();

  // Ghiveci teracotă
  g.fillStyle = "#9a5234";
  g.fillRect(p.x - 5, p.y - 7, 10, 8);
  g.fillStyle = "#b86644";
  g.fillRect(p.x - 6, p.y - 9, 12, 3);

  // Frunze bogate pixel-art
  g.fillStyle = "#166534";
  g.fillRect(p.x - 8 + sway, p.y - 17, 16, 8);
  g.fillStyle = "#22c55e";
  g.fillRect(p.x - 6 + sway, p.y - 21, 12, 8);
  g.fillStyle = "#4ade80";
  g.fillRect(p.x - 4 + sway, p.y - 23, 5, 4);
  g.fillRect(p.x + 2 + sway, p.y - 18, 4, 3);
}

function drawBookshelfProp(g) {
  drawIsoPrism(g, 0, 1, 1, 2, 42, {
    top: "#855234",
    left: "#5c3620",
    right: "#734429",
    outline: "#3b2112",
  });

  // Rafturi cu cărți colorate pe fața SE (vizibilă în cameră)
  const base = isoToWorld(1, 2);
  const bookColors = ["#ef4444", "#38bdf8", "#facc15", "#4ade80", "#c084fc", "#fb923c"];
  for (let shelf = 0; shelf < 3; shelf++) {
    const sy = base.y - 11 - shelf * 11;
    for (let b = 0; b < 5; b++) {
      const bx = base.x - 10 + b * 4;
      const by = sy - b * 1.5;
      g.fillStyle = bookColors[(shelf * 5 + b) % bookColors.length];
      g.fillRect(Math.round(bx), Math.round(by - 6), 3, 6);
    }
  }
}

function drawCoffeeMachineProp(g, now) {
  // Blatul barului de cafea (col 11..13, row 0..1)
  drawIsoPrism(g, 11, 0, 2, 1, 16, {
    top: "#a67c52",
    left: "#6b4c30",
    right: "#573d26",
    outline: "#3a2818",
  });

  // Aparatul espresso din inox + roșu retro pe blat
  drawIsoPrism(g, 11.15, 0.15, 0.9, 0.7, 15, {
    top: "#cbd5e1",
    left: "#94a3b8",
    right: "#64748b",
    outline: "#1e293b",
  }, 16);

  const mPos = isoCenterToWorld(11.5, 0.5);
  // Panou frontal + LED verde/portocaliu
  g.fillStyle = "#dc2626";
  g.fillRect(Math.round(mPos.x - 5), Math.round(mPos.y - 27), 9, 4);
  g.fillStyle = Math.floor(now / 500) % 2 === 0 ? "#4ade80" : "#facc15";
  g.fillRect(Math.round(mPos.x + 1), Math.round(mPos.y - 26), 2, 2);

  // Cană de cafea + teanc de pahare albe pe dreapta blatului
  const cPos = isoCenterToWorld(12.35, 0.5);
  g.fillStyle = "#f8fafc";
  g.fillRect(Math.round(cPos.x - 2), Math.round(cPos.y - 22), 4, 6);
  g.fillStyle = "#78350f";
  g.fillRect(Math.round(cPos.x - 6), Math.round(cPos.y - 20), 4, 4);

  // Abur cald animat deasupra espressorului
  const steamOff = Math.floor((now / 280) % 6);
  g.fillStyle = "rgba(248, 250, 252, 0.68)";
  g.fillRect(Math.round(mPos.x - 1), Math.round(mPos.y - 33 - steamOff), 2, 2);
  g.fillRect(Math.round(mPos.x + 2), Math.round(mPos.y - 36 - ((steamOff + 3) % 6)), 2, 2);
}

function drawWhiteboardProp(g) {
  const p1 = isoToWorld(0, 12);
  const p2 = isoToWorld(0, 14);
  // Picioare suport
  g.strokeStyle = "#64748b";
  g.lineWidth = 2;
  g.beginPath();
  g.moveTo(p1.x + 3, p1.y - 4);
  g.lineTo(p1.x + 3, p1.y - 38);
  g.moveTo(p2.x + 3, p2.y - 4);
  g.lineTo(p2.x + 3, p2.y - 38);
  g.stroke();

  // Tabla albă înclinată izometric
  g.fillStyle = "#f8fafc";
  g.strokeStyle = "#475569";
  g.lineWidth = 1.5;
  g.beginPath();
  g.moveTo(p1.x + 3, p1.y - 38);
  g.lineTo(p2.x + 3, p2.y - 38);
  g.lineTo(p2.x + 3, p2.y - 12);
  g.lineTo(p1.x + 3, p1.y - 12);
  g.closePath();
  g.fill();
  g.stroke();

  // Căsuțe flowchart colorate pe whiteboard (ca în imaginea de referință)
  const mx = (p1.x + p2.x) / 2 + 3;
  const my = (p1.y + p2.y) / 2 - 25;
  g.fillStyle = "#38bdf8";
  g.fillRect(mx - 8, my - 5, 6, 4);
  g.fillStyle = "#facc15";
  g.fillRect(mx + 1, my - 3, 6, 4);
  g.fillStyle = "#f43f5e";
  g.fillRect(mx - 4, my + 4, 7, 4);
  g.strokeStyle = "#64748b";
  g.lineWidth = 1;
  g.beginPath();
  g.moveTo(mx - 2, my - 3);
  g.lineTo(mx + 1, my - 1);
  g.lineTo(mx - 1, my + 4);
  g.stroke();
}

function drawServerRackProp(g, now) {
  drawIsoPrism(g, 0, 16, 2, 2, 38, {
    top: "#334155",
    left: "#0f172a",
    right: "#1e293b",
    outline: "#090d16",
  });

  // LED-uri verzi/cyan/chihlimbar care clipesc pe rack-ul de servere
  const front = isoToWorld(2, 17);
  for (let row = 0; row < 5; row++) {
    for (let col = 0; col < 3; col++) {
      const lx = Math.round(front.x - 18 + col * 5);
      const ly = Math.round(front.y - 30 + row * 5 + col * 2);
      const active = (Math.floor(now / 240) + row * 3 + col) % 4 !== 0;
      g.fillStyle = active ? (row === 2 && col === 1 ? "#facc15" : "#22d3ee") : "#1e293b";
      g.fillRect(lx, ly, 2, 2);
    }
  }
}

function drawPrinter3DProp(g, now, isWorking) {
  // Bază imprimantă 3D
  drawIsoPrism(g, 7.05, 3.05, 0.9, 0.9, 12, {
    top: "#334155",
    left: "#1e293b",
    right: "#0f172a",
    outline: "#090d16",
  });

  const p = isoCenterToWorld(7.5, 3.5);
  // Cadru superior + pat luminos cyan
  g.fillStyle = "#38bdf8";
  g.fillRect(Math.round(p.x - 5), Math.round(p.y - 16), 10, 3);

  g.strokeStyle = "#475569";
  g.lineWidth = 2;
  g.strokeRect(Math.round(p.x - 6), Math.round(p.y - 27), 12, 12);

  // Capul de printare se mișcă atunci când Idei Proiect lucrează!
  const headShift = isWorking ? Math.round(Math.sin(now / 150) * 3) : 0;
  g.fillStyle = isWorking ? "#facc15" : "#94a3b8";
  g.fillRect(Math.round(p.x - 2 + headShift), Math.round(p.y - 24), 4, 4);
  if (isWorking) {
    g.fillStyle = "#67e8f9";
    g.fillRect(Math.round(p.x - 2), Math.round(p.y - 19), 4, 3);
  }
}

function drawSofaProp(g) {
  // Spătar canapea lângă peretele NE (row ~ 1.05..1.4)
  drawIsoPrism(g, 14.0, 1.05, 2.9, 0.35, 19, {
    top: "#64748b",
    left: "#334155",
    right: "#1e293b",
    outline: "#0f172a",
  });
  // Șezut canapea orientat spre SW (spre măsuța de cafea)
  drawIsoPrism(g, 14.0, 1.35, 2.9, 0.9, 9, {
    top: "#475569",
    left: "#334155",
    right: "#1e293b",
    outline: "#0f172a",
  });
  // Cotiere stânga/dreapta
  drawIsoPrism(g, 13.85, 1.05, 0.25, 1.2, 14, {
    top: "#64748b",
    left: "#334155",
    right: "#1e293b",
    outline: "#0f172a",
  });
  drawIsoPrism(g, 16.8, 1.05, 0.25, 1.2, 14, {
    top: "#64748b",
    left: "#334155",
    right: "#1e293b",
    outline: "#0f172a",
  });
}

function drawCoffeeTableProp(g) {
  drawIsoPrism(g, 14.8, 3.05, 1.3, 0.85, 9, {
    top: "#9a633c",
    left: "#6b4226",
    right: "#54331d",
    outline: "#382010",
  });
  const p = isoCenterToWorld(15.4, 3.45);
  // Revistă / document alb + ceașcă pe măsuță
  g.fillStyle = "#f8fafc";
  g.fillRect(Math.round(p.x - 5), Math.round(p.y - 12), 6, 4);
  g.fillStyle = "#fde047";
  g.fillRect(Math.round(p.x + 3), Math.round(p.y - 12), 3, 3);
}

function drawCentralCubeProp(g, now) {
  // Soclu luminos
  drawIsoPrism(g, 8, 8, 2, 2, 4, {
    top: "#bae6fd",
    left: "#38bdf8",
    right: "#0284c7",
    outline: "#0369a1",
  });

  // Cubul translucid de sticlă (Hub AI)
  const pTop = isoToWorld(8, 8);
  const pRight = isoToWorld(10, 8);
  const pBottom = isoToWorld(10, 10);
  const pLeft = isoToWorld(8, 10);
  const h = 28;
  const glow = 0.28 + 0.1 * Math.sin(now / 420);

  // Nucleu energetic flotant în interiorul cubului
  const center = isoCenterToWorld(8.5, 8.5);
  const floatY = Math.sin(now / 380) * 2.5;
  g.fillStyle = "rgba(103, 232, 249, 0.78)";
  g.beginPath();
  g.arc(center.x, center.y - 15 + floatY, 6, 0, Math.PI * 2);
  g.fill();

  // Fețe de sticlă
  g.fillStyle = `rgba(125, 211, 252, ${glow})`;
  g.strokeStyle = "rgba(224, 242, 254, 0.85)";
  g.lineWidth = 1;

  g.beginPath();
  g.moveTo(pLeft.x, pLeft.y - h);
  g.lineTo(pBottom.x, pBottom.y - h);
  g.lineTo(pBottom.x, pBottom.y - 4);
  g.lineTo(pLeft.x, pLeft.y - 4);
  g.closePath();
  g.fill();
  g.stroke();

  g.beginPath();
  g.moveTo(pBottom.x, pBottom.y - h);
  g.lineTo(pRight.x, pRight.y - h);
  g.lineTo(pRight.x, pRight.y - 4);
  g.lineTo(pBottom.x, pBottom.y - 4);
  g.closePath();
  g.fill();
  g.stroke();

  g.fillStyle = `rgba(186, 230, 253, ${glow + 0.08})`;
  g.beginPath();
  g.moveTo(pTop.x, pTop.y - h);
  g.lineTo(pRight.x, pRight.y - h);
  g.lineTo(pBottom.x, pBottom.y - h);
  g.lineTo(pLeft.x, pLeft.y - h);
  g.closePath();
  g.fill();
  g.stroke();
}

// ============================================================================
// Randarea Posturilor de Lucru (Birou + Monitor dinamic în funcție de status!)
// ============================================================================
function drawWorkstationDesk(g, ws, status, now, isSelected) {
  const minCol = Math.min(...ws.deskTiles.map((t) => t.col));
  const maxCol = Math.max(...ws.deskTiles.map((t) => t.col));
  const minRow = Math.min(...ws.deskTiles.map((t) => t.row));
  const maxRow = Math.max(...ws.deskTiles.map((t) => t.row));
  const spanCol = maxCol - minCol + 1;
  const spanRow = maxRow - minRow + 1;

  // Blatul și corpul din lemn de nuc cald al biroului
  drawIsoPrism(g, minCol + 0.06, minRow + 0.06, spanCol - 0.12, spanRow - 0.12, 14, {
    top: isSelected ? "#9f6b47" : "#8b5a3c",
    left: "#694129",
    right: "#54331f",
    outline: isSelected ? "#38bdf8" : "#382012",
  });

  // Centrul suprafeței biroului (deasupra blatului la z=14)
  const midCol = (minCol + maxCol) / 2;
  const midRow = (minRow + maxRow) / 2;
  const dp = isoCenterToWorld(midCol, midRow);
  const topY = dp.y - 14;

  // Glow luminos pe masă când agentul lucrează sau e nervos (error/retry)
  if (status === "working" || status === "angry") {
    g.fillStyle = status === "angry" ? "rgba(239, 68, 68, 0.28)" : "rgba(56, 189, 248, 0.24)";
    g.beginPath();
    g.ellipse(dp.x, topY + 1, 16, 8, 0, 0, Math.PI * 2);
    g.fill();
  }

  // Tastatură pixel-art pe masă
  const kbShiftX = ws.facing === "NW" ? 4 : -4;
  g.fillStyle = "#1e293b";
  g.fillRect(Math.round(dp.x + kbShiftX - 5), Math.round(topY - 1), 9, 4);
  g.fillStyle = "#64748b";
  g.fillRect(Math.round(dp.x + kbShiftX - 4), Math.round(topY), 7, 2);

  // Monitorul (își schimbă complet ecranul când agentul lucrează / are eroare / a terminat!)
  drawDynamicMonitor(g, dp.x - kbShiftX * 0.7, topY - 2, ws, status, now);

  // Obiect specific fiecărui departament pe birou
  if (ws.propType === "lightbulb") {
    // Becul de idei la Brainstorming (strălucește puternic când lucrează!)
    const bx = Math.round(dp.x + 11);
    const by = Math.round(topY - 7);
    g.fillStyle = "#475569";
    g.fillRect(bx - 1, by + 3, 3, 4);
    const lit = status === "working";
    if (lit) {
      g.fillStyle = "rgba(250, 204, 21, 0.36)";
      g.beginPath();
      g.arc(bx, by, 8, 0, Math.PI * 2);
      g.fill();
    }
    g.fillStyle = lit ? "#fde047" : "#a16207";
    g.fillRect(bx - 2, by - 2, 5, 5);
  } else if (ws.propType === "blueprint") {
    // Harta cu pini roșii la Planificare
    g.fillStyle = "#fef3c7";
    g.fillRect(Math.round(dp.x + 3), Math.round(topY - 3), 10, 6);
    g.fillStyle = "#ef4444";
    g.fillRect(Math.round(dp.x + 5), Math.round(topY - 2), 2, 2);
    g.fillRect(Math.round(dp.x + 9), Math.round(topY), 2, 2);
  } else if (ws.propType === "target") {
    // Ținta rotundă lângă Idei Proiect
    const tx = Math.round(dp.x - 13);
    const ty = Math.round(topY - 9);
    g.fillStyle = "#1e293b";
    g.beginPath();
    g.arc(tx, ty, 6, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#f8fafc";
    g.beginPath();
    g.arc(tx, ty, 4, 0, Math.PI * 2);
    g.fill();
    g.fillStyle = "#ef4444";
    g.fillRect(tx - 1, ty - 1, 2, 2);
  } else if (ws.propType === "cactus") {
    // Mini-cactus verde pe biroul de Coding
    g.fillStyle = "#b45309";
    g.fillRect(Math.round(dp.x - 12), Math.round(topY - 3), 4, 3);
    g.fillStyle = "#22c55e";
    g.fillRect(Math.round(dp.x - 11), Math.round(topY - 7), 2, 4);
  }
}

function drawDynamicMonitor(g, mx, my, ws, status, now) {
  const x = Math.round(mx);
  const y = Math.round(my);

  // Picior monitor
  g.fillStyle = "#1e293b";
  g.fillRect(x - 2, y - 3, 4, 4);

  // Carcasă monitor (dublu pentru Brainstorming / Reviewer, widescreen pentru restul)
  const w = ws.id === "brainstorm" || ws.id === "reviewer" ? 22 : 16;
  const h = 12;
  g.fillStyle = "#0f172a";
  g.fillRect(x - w / 2 - 1, y - h - 3, w + 2, h + 2);

  // Conținutul ecranului în funcție de starea agentului!
  let screenBg = "#1e293b"; // idle standby
  if (status === "working") {
    screenBg = "#0c2d48";
  } else if (status === "angry") {
    screenBg = Math.floor(now / 180) % 2 === 0 ? "#7f1d1d" : "#450a0a";
  } else if (status === "done") {
    screenBg = "#064e3b";
  }

  g.fillStyle = screenBg;
  g.fillRect(x - w / 2, y - h - 2, w, h);

  if (status === "working") {
    // Linii de cod / grafice animate care rulează live pe ecran când lucrează!
    const scroll = Math.floor(now / 150);
    for (let line = 0; line < 4; line++) {
      const len = 4 + ((scroll + line * 5) % Math.max(5, w - 6));
      g.fillStyle = line % 2 === 0 ? ws.accent : "#7dd3fc";
      g.fillRect(x - w / 2 + 2, y - h + line * 2.5, len, 1.5);
    }
  } else if (status === "angry") {
    // Semn de exclamare roșu pe monitor la eroare/retry
    g.fillStyle = "#fca5a5";
    g.fillRect(x - 1, y - h, 2, 5);
    g.fillRect(x - 1, y - h + 7, 2, 2);
  } else if (status === "done") {
    // Bifă verde pe ecran când task-ul e gata
    g.fillStyle = "#4ade80";
    g.fillRect(x - 3, y - h + 5, 2, 3);
    g.fillRect(x - 1, y - h + 6, 2, 2);
    g.fillRect(x + 1, y - h + 3, 2, 4);
  } else {
    // Screensaver discret în idle
    const dotX = (Math.floor(now / 500) % (w - 4)) - w / 2 + 2;
    g.fillStyle = "#475569";
    g.fillRect(x + dotX, y - h + 4, 3, 2);
  }
}

// Scaunul ergonomic rotativ (desenat la poziția scaunului postului de lucru)
function drawDeskChair(g, ws) {
  const p = isoCenterToWorld(ws.chairTile.col, ws.chairTile.row);
  // Bază cu roți
  g.fillStyle = "#0f172a";
  g.fillRect(Math.round(p.x - 5), Math.round(p.y + 1), 10, 2);
  g.fillRect(Math.round(p.x - 1), Math.round(p.y - 3), 2, 4);
  // Pernă șezut
  g.fillStyle = "#334155";
  g.fillRect(Math.round(p.x - 6), Math.round(p.y - 6), 12, 4);
}

window.OfficeMap = {
  GRID_COLS,
  GRID_ROWS,
  TILE_W,
  TILE_H,
  WORLD_W,
  WORLD_H,
  WORKSTATIONS,
  OFFICE_SPOTS,
  STATIC_PROPS,
  isoToWorld,
  isoCenterToWorld,
  worldToIso,
  isTileWalkable,
  findPath,
  drawFloorAndWalls,
  drawStaticProp,
  drawWorkstationDesk,
  drawDeskChair,
};
})();
