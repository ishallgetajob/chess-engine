"use strict";

// Filled glyphs for black (and as the white fill), outlined glyphs drawn on top for white.
// U+FE0E asks for text presentation so the pawn isn't rendered as an emoji.
const FILLED = { K: "♚", Q: "♛", R: "♜", B: "♝", N: "♞", P: "♟" };
const OUTLINE = { K: "♔", Q: "♕", R: "♖", B: "♗", N: "♘", P: "♙" };
const TEXT = "︎";
const FILES = "abcdefgh";
const START_COUNT = { Q: 1, R: 2, B: 2, N: 2, P: 8 };
const VALUE = { Q: 9, R: 5, B: 3, N: 3, P: 1 };

const $ = (id) => document.getElementById(id);
const boardEl = $("board");

let state = null;     // last state from the server
let selected = null;  // square name of the selected piece, e.g. "e2"
let flipped = false;  // true = black at the bottom
let busy = false;     // engine is thinking
let gen = 0;          // bumped on new game / undo so stale engine replies are ignored
let error = null;
let drag = null;

const thinkSelect = $("think");
thinkSelect.value = localStorage.getItem("thinkTime") || "2";

// ------------------------------------------------------------------ server

async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Server error ${res.status}`);
  return data;
}

async function call(fn) {
  try {
    error = null;
    return await fn();
  } catch (err) {
    // A network failure is a TypeError ("Failed to fetch" in Chrome, "Load failed" in Safari).
    error = err instanceof TypeError ? NO_SERVER : err.message;
    if (state) render(); else showError();
    return null;
  }
}

const NO_SERVER = "Can't reach the chess server. In a terminal, run:  cd Chess && python3 server.py  " +
  "and then open http://localhost:8000";

function showError() {
  const el = $("status");
  el.className = "status error";
  el.textContent = error;
}

// ------------------------------------------------------------------ helpers

const squareName = (r, c) => FILES[c] + (8 - r);
function pieceAt(sq) {
  return state.board[8 - Number(sq[1])][FILES.indexOf(sq[0])];
}
function myTurn() {
  return state && !state.result && !busy && state.turn === state.human_color;
}
function targetsFrom(sq) {
  return [...new Set(state.legal_moves.filter((m) => m.startsWith(sq)).map((m) => m.slice(2, 4)))];
}

function pieceEl(code) {
  const span = document.createElement("span");
  span.className = `piece ${code[0]}`;
  const t = code[1];
  if (code[0] === "w") {
    span.textContent = OUTLINE[t] + TEXT;
    span.dataset.fill = FILLED[t] + TEXT;
  } else {
    span.textContent = FILLED[t] + TEXT;
  }
  return span;
}

// ------------------------------------------------------------------ rendering

function render() {
  if (!state) return;
  renderBoard();
  renderPlayers();
  renderStatus();
  renderEngine();
  renderMoves();
  $("fen").value = state.fen;
  $("undo").disabled = busy || state.san.length === 0;
  $("move-now").disabled = !busy;
}

function renderBoard() {
  boardEl.textContent = "";
  const targets = selected ? targetsFrom(selected) : [];
  const last = state.last_move;
  for (let i = 0; i < 8; i++) {
    for (let j = 0; j < 8; j++) {
      const r = flipped ? 7 - i : i;
      const c = flipped ? 7 - j : j;
      const name = squareName(r, c);
      const code = state.board[r][c];
      const el = document.createElement("div");
      el.className = `sq ${(r + c) % 2 ? "dark" : "light"}`;
      el.dataset.sq = name;
      if (last && (last.slice(0, 2) === name || last.slice(2, 4) === name)) el.classList.add("last");
      if (selected === name) el.classList.add("selected");
      if (state.check_square === name) el.classList.add("check");
      if (targets.includes(name)) el.classList.add("target", code ? "capture" : "quiet");
      if (code) {
        const p = pieceEl(code);
        if (myTurn() && code[0] === state.human_color) p.classList.add("movable");
        el.appendChild(p);
      }
      if (j === 0) el.appendChild(coord("rank", 8 - r));
      if (i === 7) el.appendChild(coord("file", FILES[c]));
      boardEl.appendChild(el);
    }
  }
}

function coord(kind, text) {
  const s = document.createElement("span");
  s.className = `coord ${kind}`;
  s.textContent = text;
  return s;
}

function renderPlayers() {
  // Count what's missing from each side to show captured material.
  const count = { w: {}, b: {} };
  for (const row of state.board) for (const p of row) if (p) count[p[0]][p[1]] = (count[p[0]][p[1]] || 0) + 1;
  const lost = (color) => {
    let glyphs = "", value = 0;
    for (const t of "QRBNP") {
      const n = Math.max(0, START_COUNT[t] - (count[color][t] || 0));
      glyphs += (FILLED[t] + TEXT).repeat(n);
      value += n * VALUE[t];
    }
    return { glyphs, value };
  };
  const lostBy = { w: lost("w"), b: lost("b") };

  const fill = (el, color) => {
    const other = color === "w" ? "b" : "w";
    const name = color === state.human_color ? "You" : "Engine";
    const adv = lostBy[other].value - lostBy[color].value;
    el.className = "player" + (!state.result && state.turn === color ? " to-move" : "");
    el.innerHTML = `<span class="dot ${color}"></span><span class="name"></span>` +
      `<span class="captured"></span><span class="adv"></span>`;
    el.querySelector(".name").textContent = name;
    el.querySelector(".captured").textContent = lostBy[other].glyphs;
    el.querySelector(".adv").textContent = adv > 0 ? `+${adv}` : "";
  };
  fill($("player-bottom"), flipped ? "b" : "w");
  fill($("player-top"), flipped ? "w" : "b");
}

function renderStatus() {
  const el = $("status");
  el.className = "status";
  if (error) {
    el.classList.add("error");
    el.textContent = error;
  } else if (state.result) {
    el.classList.add("over");
    const { winner, reason } = state.result;
    if (winner) {
      const you = winner === state.human_color;
      el.textContent = `Checkmate. ${you ? "You win!" : "The engine wins."}`;
    } else {
      el.textContent = `Draw by ${reason}.`;
    }
  } else if (busy) {
    el.innerHTML = `<span class="spinner"></span><span>Engine is thinking…</span>`;
  } else if (state.turn === state.human_color) {
    el.textContent = state.check_square ? "You're in check. Your move." : "Your move";
  } else {
    el.textContent = "Engine to move";
  }
}

function evalText(info) {
  if (!info) return "0.00";
  if (info.mate !== undefined) return info.mate > 0 ? `#${info.mate}` : `#-${-info.mate}`;
  const v = info.cp / 100;
  return (v > 0 ? "+" : "") + v.toFixed(2);
}

function renderEngine() {
  const info = state.engine;
  $("eval-text").textContent = evalText(info);
  if (info) {
    const nodes = info.nodes >= 1000 ? `${(info.nodes / 1000).toFixed(0)}k` : info.nodes;
    $("engine-stats").textContent = `Depth ${info.depth} · ${nodes} nodes · ${info.time.toFixed(1)}s`;
    $("engine-pv").textContent = info.pv.join(" ");
    $("engine-pv").title = info.pv.join(" ");
  } else {
    $("engine-stats").textContent = "No evaluation yet";
    $("engine-pv").textContent = "";
  }

  // White's share of the bar: sigmoid of the score, full bar for a forced mate.
  let share = 50;
  if (info) {
    if (info.mate !== undefined) share = info.mate > 0 ? 100 : 0;
    else share = 50 + 50 * (2 / (1 + Math.exp(-info.cp / 250)) - 1);
  }
  $("eval-fill").style.height = `${share}%`;
  $("evalbar").classList.toggle("flipped", flipped);
}

function renderMoves() {
  const el = $("moves");
  el.textContent = "";
  if (state.san.length === 0) {
    el.innerHTML = `<span class="empty">No moves yet</span>`;
    return;
  }
  for (let i = 0; i < state.san.length; i += 2) {
    const num = document.createElement("span");
    num.className = "num";
    num.textContent = `${i / 2 + 1}.`;
    el.appendChild(num);
    for (const k of [i, i + 1]) {
      const ply = document.createElement("span");
      ply.className = "ply" + (k === state.san.length - 1 ? " current" : "");
      ply.textContent = state.san[k] || "";
      el.appendChild(ply);
    }
  }
  el.scrollTop = el.scrollHeight;
}

// ------------------------------------------------------------------ playing moves

async function tryMove(from, to) {
  const candidates = state.legal_moves.filter((m) => m.slice(0, 4) === from + to);
  if (!candidates.length) return;
  let uci = candidates[0];
  if (uci.length === 5) {
    const piece = await pickPromotion(state.human_color);
    if (!piece) { selected = null; renderBoard(); return; }
    uci = from + to + piece;
  }
  selected = null;
  const g = gen;
  const next = await call(() => api("/api/move", { move: uci }));
  if (!next || g !== gen) return;
  state = next;
  render();
  engineTurn();
}

async function engineTurn() {
  if (!state || state.result || state.turn === state.human_color || busy) return;
  const g = gen;
  busy = true;
  render();
  const next = await call(() => api("/api/engine", { time: Number(thinkSelect.value) }));
  if (g !== gen) return; // a new game or undo happened meanwhile
  busy = false;
  if (next) state = next;
  render();
}

function pickPromotion(color) {
  return new Promise((resolve) => {
    const overlay = $("promo");
    const box = overlay.querySelector(".choices");
    box.textContent = "";
    const done = (value) => { overlay.hidden = true; resolve(value); };
    for (const t of "QRBN") {
      const b = document.createElement("button");
      b.appendChild(pieceEl(color + t));
      b.onclick = () => done(t.toLowerCase());
      box.appendChild(b);
    }
    overlay.onclick = (e) => { if (e.target === overlay) done(null); };
    overlay.hidden = false;
    box.querySelector("button").focus();
  });
}

// ------------------------------------------------------------------ mouse / touch input

boardEl.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 || !myTurn()) return;
  const sqEl = e.target.closest(".sq");
  if (!sqEl) return;
  const name = sqEl.dataset.sq;

  if (selected && name !== selected && targetsFrom(selected).includes(name)) {
    tryMove(selected, name);
    return;
  }
  const code = pieceAt(name);
  if (code && code[0] === state.human_color) {
    const wasSelected = selected === name;
    selected = name;
    renderBoard();
    drag = { from: name, x: e.clientX, y: e.clientY, ghost: null, wasSelected };
    e.preventDefault();
  } else if (selected) {
    selected = null;
    renderBoard();
  }
});

window.addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.ghost) {
    if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return;
    drag.ghost = pieceEl(pieceAt(drag.from));
    drag.ghost.classList.add("ghost");
    document.body.appendChild(drag.ghost);
    boardEl.querySelector(`[data-sq="${drag.from}"] .piece`)?.classList.add("lifted");
  }
  drag.ghost.style.left = `${e.clientX}px`;
  drag.ghost.style.top = `${e.clientY}px`;
});

window.addEventListener("pointerup", (e) => {
  if (!drag) return;
  const d = drag;
  drag = null;
  if (d.ghost) {
    d.ghost.remove();
    const to = document.elementFromPoint(e.clientX, e.clientY)?.closest(".sq")?.dataset.sq;
    if (to && to !== d.from && targetsFrom(d.from).includes(to)) {
      tryMove(d.from, to);
      return;
    }
    renderBoard(); // snap back, keep the piece selected
  } else if (d.wasSelected) {
    selected = null; // second click on the same piece deselects it
    renderBoard();
  }
});

// ------------------------------------------------------------------ buttons

async function newGame(color) {
  gen++;
  if (busy) await call(() => api("/api/stop", {}));
  busy = false;
  selected = null;
  flipped = color === "b";
  const next = await call(() => api("/api/new", { color }));
  if (!next) return;
  state = next;
  render();
  engineTurn();
}

$("new-white").onclick = () => newGame("w");
$("new-black").onclick = () => newGame("b");
$("flip").onclick = () => { flipped = !flipped; render(); };
$("move-now").onclick = () => call(() => api("/api/stop", {}));
$("undo").onclick = async () => {
  if (busy) return;
  gen++;
  selected = null;
  const next = await call(() => api("/api/undo", {}));
  if (!next) return;
  state = next;
  render();
  engineTurn(); // only moves if undo went back to the engine's first move
};
thinkSelect.onchange = () => localStorage.setItem("thinkTime", thinkSelect.value);
$("copy-fen").onclick = async () => {
  await navigator.clipboard?.writeText(state.fen);
  $("copy-fen").textContent = "Copied";
  setTimeout(() => ($("copy-fen").textContent = "Copy FEN"), 1200);
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && selected) { selected = null; renderBoard(); }
  if (e.key === "f" && !e.metaKey && !e.ctrlKey && document.activeElement.tagName !== "INPUT") $("flip").click();
});

// ------------------------------------------------------------------ start

(async () => {
  if (location.protocol === "file:") {
    // Opened by double-clicking index.html: there's no server to talk to.
    error = NO_SERVER;
    showError();
    return;
  }
  const s = await call(() => api("/api/state"));
  if (!s) return;
  state = s;
  flipped = state.human_color === "b";
  render();
  engineTurn();
})();
