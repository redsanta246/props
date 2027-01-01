/* Песочница механик v2 — 24×6 круговая рубка (The Forest) без цифр HP и урона!
   Точные таблицы из sim_balance_v2.py и Config.lua:
   • Руки -> Топор (Урон + Скорость -> эволюция Рунный топор axe_rune!)
   • Бензопила (быстрый перегрев + долгое остывание -> вынуждает свитч на Топор -> эволюция chainsaw_pro!)
   • Персонаж (Рюкзак, Бег, Опилки/клик)
   • 2 Бобра строго за Жёлуди (вылетают из пробитых выемок и полных кругов 360°!) */
(function () {
'use strict';

var ASSETS = window.__ASSETS || {};

// ---------- единая таблица баланса v2 (1-в-1 с Config.lua и sim_balance_v2.py) ----------
var CFG = {
  sectors: 24,
  layers: 6,
  layerNotchHp: [5, 28, 160, 680, 2450, 7200],
  layerCrackSteps: [2, 3, 4, 5, 6, 8],
  spindleHp: 6000,
  layerAcornDrop: [1, 2, 3, 5, 8, 12],
  layerRingBonus: [6, 12, 20, 35, 55, 80],
  hands: { dmg: 1.0, rate: 1.4 },
  axe: {
    unlock: 45,
    dmg: [2, 3, 4, 6, 9, 13, 18, 25, 34],
    dmgCost: [50, 100, 190, 350, 620, 1080, 1800, 2900],
    spd: [1.45, 1.64, 1.84, 2.04, 2.25, 2.48, 2.72],
    spdCost: [65, 135, 265, 500, 920, 1650],
    evoMult: 1.35
  },
  saw: {
    unlock: 8500,
    tickRate: 5.0,
    yieldTickMult: 0.36,
    dmg: [11, 14, 18, 23, 30, 39, 50, 64, 82],
    dmgCost: [2000, 3100, 4700, 7000, 10400, 15200, 22000, 31000],
    heat: [44.0, 36.0, 29.5, 24.4, 20.4, 17.2, 14.5],
    heatCost: [1600, 2700, 4400, 7000, 10800, 16500],
    cool: [7.0, 9.0, 11.4, 14.2, 17.5, 21.2, 25.5],
    coolCost: [1600, 2700, 4400, 7000, 10800, 16500],
    nonOverheatBonus: 1.25,
    evoMult: 1.35
  },
  char: {
    carry: [25, 45, 80, 135, 220, 340, 520, 780, 1150, 1650, 2300],
    carryCost: [35, 75, 155, 310, 600, 1150, 2150, 3900, 6900, 12000],
    move: [16.0, 17.6, 19.2, 20.8, 22.4, 24.0, 25.6, 27.2, 28.8],
    moveCost: [50, 110, 230, 470, 940, 1850, 3550, 6700],
    yield: [1, 2, 4, 7, 12, 19, 30, 46, 70, 104, 150],
    yieldCost: [40, 90, 195, 410, 840, 1680, 3300, 6300, 11800, 21500]
  },
  beaver: {
    max: 2,
    firstCost: 15,
    secondCost: 150,
    rate: [0.75, 0.98, 1.24, 1.52, 1.84, 2.20, 2.60],
    dmg: [4, 7, 11, 17, 26, 39, 58],
    spdCost: [12, 22, 36, 56, 84, 122],
    yld: [4, 9, 18, 32, 56, 94, 155],
    yldCost: [10, 18, 30, 48, 74, 110]
  }
};

// ---------- игровое состояние v2 ----------
var G = {
  sawdustBag: 0,
  sawdustBank: 0,
  acorns: 0,
  hasAxe: false,
  axeDmgLv: 0,
  axeSpdLv: 0,
  hasSaw: false,
  sawDmgLv: 0,
  sawHeatLv: 0,
  sawCoolLv: 0,
  carryLv: 0,
  moveLv: 0,
  yieldLv: 0,
  beavers: 0,
  beaverSpdLv: 0,
  beaverYldLv: 0,
  activeTool: 'hands', // 'hands' | 'axe' | 'chainsaw'
  heat: 0,
  overheated: false,
  lastSawAt: 0,
  testMult: 1,         // 1x = реальный темп 20-30 мин; 25x = быстрый тест всех слоёв и эволюций
  sectorLayers: [],
  sectorHp: [],
  spindleHp: CFG.spindleHp,
  ringsCleared: 0,
  notchesBroken: 0,
  beaverAccum: 0
};
window.__G = G;

function isAxeEvo() { return G.hasAxe && G.axeDmgLv >= CFG.axe.dmgCost.length && G.axeSpdLv >= CFG.axe.spdCost.length; }
function isSawEvo() { return G.hasSaw && G.sawDmgLv >= CFG.saw.dmgCost.length && G.sawHeatLv >= CFG.saw.heatCost.length && G.sawCoolLv >= CFG.saw.coolCost.length; }
function getAxeDmg() { return !G.hasAxe ? CFG.hands.dmg : CFG.axe.dmg[G.axeDmgLv] * (isAxeEvo() ? CFG.axe.evoMult : 1); }
function getAxeRate() { return !G.hasAxe ? CFG.hands.rate : CFG.axe.spd[G.axeSpdLv]; }
function getSawDmg() { return !G.hasSaw ? 0 : CFG.saw.dmg[G.sawDmgLv] * (isSawEvo() ? CFG.saw.evoMult : 1); }
function getActiveRate() { return (G.activeTool === 'chainsaw' && G.hasSaw) ? CFG.saw.tickRate : getAxeRate(); }
function getCarryCap() { return CFG.char.carry[G.carryLv]; }
function getClickYield() { return CFG.char.yield[G.yieldLv]; }

function fmt(n) {
  n = Math.floor(n);
  if (n >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
  if (n >= 1e4) return (n / 1e3).toFixed(1).replace(/\.0$/, '') + 'K';
  return String(n);
}

// ---------- визуальные настройки ----------
var S = { shake: 1.0, tilt: 4.0, fallTime: 4.2, leanTime: 1.4, bobPeriod: 1.2, chipSize: 1.0, chipCount: 4, slowmo: false };
window.__S = S;

function easeInQuad(k) { return k * k; }
function clamp01(x) { return Math.max(0, Math.min(1, x)); }
function lerp(a, b, k) { return a + (b - a) * k; }
function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }
var RGBA = { bark: [0x4A3524, 0x5B4430, 0x3A2A1C], cut: [0xC9A978, 0xB99A6A, 0xD8BC90] };

// ---------- ассеты ----------
function b64ToBytes(b64) {
  var bin = atob(b64);
  var out = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function gunzip(bytes) {
  var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).arrayBuffer();
}
function loadGLB(key) {
  if (!ASSETS[key]) return Promise.reject(new Error('нет ассета: ' + key));
  return gunzip(b64ToBytes(ASSETS[key])).then(function (buf) {
    return new Promise(function (res, rej) {
      new THREE.GLTFLoader().parse(buf, '', function (g) { res(g.scene); }, rej);
    });
  });
}

// ---------- константы 360° рубки ----------
var BREAK_Y = 1.75;
var CHOP_TOP_Y = 2.20;
var NUM_SECTORS = CFG.sectors;
var NUM_LAYERS = CFG.layers;
var TOTAL_CHUNKS = NUM_SECTORS * NUM_LAYERS;

// ---------- 3D сцена и состояние ----------
var renderer, scene, camera, clock, canvas;
var hemiLight, sunLight, fillLight, deckLights = [], nightMode = false, firstPersonMode = false;
var treeGroup, upperGroup, trunkVariants = {};
var trunkStumpBase = null, trunkChopRing = null, trunkUpperTall = null, spindleNode = null;
var sectorNodes = [], sectorBasePos = [], sectorCenters = [], crackScars = [], notchLips = [];
var lastHitDir = new THREE.Vector3(0, 0, 1);
var fallDir = new THREE.Vector3(1, 0, 0);
var fallAxis = new THREE.Vector3(0, 0, -1);
var targetMarker = null;

// 3D инструмент и импакт-эффекты
var toolPivot = null;
var toolMeshes = {};
var toolSwingT = 0;
var hitStopUntil = 0;
var impactRings = [];
var flyingChunks = [];
var flashTimers = []; // [{ mat, origHex, end }]

// Процедурный WebAudio звук удара/треска дерева (без внешних файлов, 0 ошибок в headless)
var audioCtx = null;
var sfxMuted = false;
function ensureAudio() {
  if (sfxMuted) return null;
  if (!audioCtx) {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    try { audioCtx = new AC(); } catch (e) { return null; }
  }
  if (audioCtx.state === 'suspended') {
    try { audioCtx.resume(); } catch (e) {}
  }
  return audioCtx;
}
function playSfx(kind) {
  var ctx = ensureAudio();
  if (!ctx) return;
  try {
    var now = ctx.currentTime;
    var jitter = 0.88 + Math.random() * 0.24;
    if (kind === 'hit' || kind === 'saw') {
      var osc = ctx.createOscillator();
      var g = ctx.createGain();
      osc.type = kind === 'saw' ? 'sawtooth' : 'triangle';
      osc.frequency.setValueAtTime((kind === 'saw' ? 115 : 175) * jitter, now);
      osc.frequency.exponentialRampToValueAtTime(52, now + (kind === 'saw' ? 0.05 : 0.075));
      g.gain.setValueAtTime(kind === 'saw' ? 0.08 : 0.22, now);
      g.gain.exponentialRampToValueAtTime(0.001, now + (kind === 'saw' ? 0.055 : 0.085));
      osc.connect(g); g.connect(ctx.destination);
      osc.start(now); osc.stop(now + 0.09);
    } else if (kind === 'crack' || kind === 'pop') {
      var dur = kind === 'pop' ? 0.14 : 0.085;
      var buf = ctx.createBuffer(1, Math.floor(ctx.sampleRate * dur), ctx.sampleRate);
      var ch = buf.getChannelData(0);
      for (var i = 0; i < ch.length; i++) {
        var env = Math.pow(1 - i / ch.length, 1.8);
        ch[i] = (Math.random() * 2 - 1) * env;
      }
      var src = ctx.createBufferSource();
      src.buffer = buf;
      var flt = ctx.createBiquadFilter();
      flt.type = 'bandpass';
      flt.frequency.setValueAtTime((kind === 'pop' ? 880 : 1320) * jitter, now);
      flt.Q.value = 1.6;
      var gn = ctx.createGain();
      gn.gain.setValueAtTime(kind === 'pop' ? 0.34 : 0.24, now);
      src.connect(flt); flt.connect(gn); gn.connect(ctx.destination);
      src.start(now);
      if (kind === 'pop') {
        var bell = ctx.createOscillator();
        var bg = ctx.createGain();
        bell.type = 'sine';
        bell.frequency.setValueAtTime(660 * jitter, now + 0.04);
        bell.frequency.exponentialRampToValueAtTime(990 * jitter, now + 0.14);
        bg.gain.setValueAtTime(0.11, now + 0.04);
        bg.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
        bell.connect(bg); bg.connect(ctx.destination);
        bell.start(now + 0.04); bell.stop(now + 0.21);
      }
    } else if (kind === 'coin') {
      var c1 = ctx.createOscillator();
      var cg = ctx.createGain();
      c1.type = 'sine';
      c1.frequency.setValueAtTime(740, now);
      c1.frequency.setValueAtTime(988, now + 0.06);
      cg.gain.setValueAtTime(0.13, now);
      cg.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
      c1.connect(cg); cg.connect(ctx.destination);
      c1.start(now); c1.stop(now + 0.19);
    } else if (kind === 'overheat') {
      var o2 = ctx.createOscillator();
      var g2 = ctx.createGain();
      o2.type = 'sawtooth';
      o2.frequency.setValueAtTime(340, now);
      o2.frequency.exponentialRampToValueAtTime(110, now + 0.28);
      g2.gain.setValueAtTime(0.16, now);
      g2.gain.exponentialRampToValueAtTime(0.001, now + 0.3);
      o2.connect(g2); g2.connect(ctx.destination);
      o2.start(now); o2.stop(now + 0.31);
    }
  } catch (e) {}
}
function buzz(pattern) {
  try { if (navigator.vibrate) navigator.vibrate(pattern); } catch (e) {}
}

// 2 бобра и гном
var beaverNodes = [null, null];
var beaverPartMaps = [{}, {}];
var wizard = null, wizardParts = {}, stumpSeat = null, wizardNodEnd = 0;

var chips = [], chipPool = [], dust = [], logs = [];
var phase = 'idle';
var phaseStart = 0, fallStart = 0, shakeT = 0, fallShake = 0, landShake = 0;
var chopTimer = null, chopPoint = new THREE.Vector3(0, BREAK_Y, 2.35);
var chopMode = false, lastHit = 0;
var camTarget = new THREE.Vector3(0, 3.2, 0);
var camDist = 17, camYaw = 0.42, camPitch = 0.16;
var camGoal = { dist: 17, yaw: 0.42, pitch: 0.16, tx: 0, ty: 3.2, tz: 0 };
var pointers = {}, pinchStart = 0, pinchDist0 = 0;

// DOM
var elHud, elStatus, elBank, elBag, elAcorns, elHeatWrap, elHeatFill, elHeatLabel, elSellToast;
var elBig, elBubble, elLog, elShopDrawer, elShopList, elBtnAxe, elBtnSaw, elBtnShop, elBtnSpeed;
var activeTab = 'axe';

var PHRASES = [
  'Голыми руками? Накопи 45 опилок на топор!',
  'Выемки дают жёлуди — за них наймёшь бобра!',
  'Докачай топор — он станет Рунным!',
  'Бензопила греется: пока остывает — бей топором!',
  'Второй бобёр стоит 150 жёлудей — но оно того стоит!'
];
var phraseIdx = 0;

function resetTreeArrays() {
  G.sectorLayers = [];
  G.sectorHp = [];
  for (var s = 0; s < NUM_SECTORS; s++) {
    G.sectorLayers.push(0);
    G.sectorHp.push(CFG.layerNotchHp[0]);
  }
  G.spindleHp = CFG.spindleHp;
  G.ringsCleared = 0;
  G.notchesBroken = 0;
}
resetTreeArrays();

for (var si = 0; si < NUM_SECTORS; si++) {
  var row = [], bRow = [];
  for (var li = 0; li < NUM_LAYERS; li++) { row.push(null); bRow.push(null); }
  sectorNodes.push(row);
  sectorBasePos.push(bRow);
  sectorCenters.push({ x: 0, z: 1 });
  crackScars.push(null);
  notchLips.push(null);
}

// ---------- отладочный API ----------
window.__dbg = function () {
  return {
    phase: phase,
    notchesBroken: G.notchesBroken,
    ringsCleared: G.ringsCleared,
    sawdustBag: G.sawdustBag,
    sawdustBank: G.sawdustBank,
    acorns: G.acorns,
    activeTool: G.activeTool,
    axeEvolved: isAxeEvo(),
    sawEvolved: isSawEvo(),
    heat: Math.round(G.heat),
    overheated: G.overheated,
    beavers: G.beavers,
    testMult: G.testMult,
    spindleVisible: spindleNode ? spindleNode.visible : null
  };
};
window.__setView = function (tx, ty, tz, dist, yaw, pitch) { setView(tx, ty, tz, dist, yaw, pitch, true); updateCamera(); };
window.__testPreset = function (preset) {
  if (preset === 'axe_evo') {
    G.hasAxe = true; G.axeDmgLv = 8; G.axeSpdLv = 6; G.activeTool = 'axe';
    G.sawdustBank = 1200; G.sawdustBag = 18; G.acorns = 24;
    G.beavers = 1; syncBeavers(); updateActiveToolMesh(); updateHud(); renderShop();
  } else if (preset === 'saw_overheat') {
    G.hasAxe = true; G.axeDmgLv = 8; G.axeSpdLv = 6;
    G.hasSaw = true; G.sawDmgLv = 2; G.sawHeatLv = 0; G.sawCoolLv = 0;
    G.activeTool = 'chainsaw'; G.heat = 100; G.overheated = true; G.lastSawAt = performance.now();
    G.sawdustBank = 4200; G.acorns = 68; G.beavers = 1;
    syncBeavers(); updateActiveToolMesh(); updateHud(); renderShop();
    say('Перегрел! Хватай Рунный топор, пока мотор остывает!');
  } else if (preset === 'pro_beavers') {
    G.hasAxe = true; G.axeDmgLv = 8; G.axeSpdLv = 6;
    G.hasSaw = true; G.sawDmgLv = 8; G.sawHeatLv = 6; G.sawCoolLv = 6;
    G.activeTool = 'chainsaw'; G.heat = 38; G.overheated = false;
    G.beavers = 2; G.beaverSpdLv = 5; G.beaverYldLv = 5;
    G.sawdustBank = 38500; G.acorns = 245;
    for (var s = 0; s < NUM_SECTORS; s++) { G.sectorLayers[s] = s % 2 === 0 ? 4 : 3; G.sectorHp[s] = 500; }
    G.notchesBroken = 84; G.ringsCleared = 3;
    syncRadialVisuals(); syncBeavers(); updateActiveToolMesh(); updateHud(); renderShop();
  }
};

// ---------- инициализация ----------
function init() {
  canvas = document.getElementById('c3d');
  renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x162026);
  scene.fog = new THREE.Fog(0x162026, 70, 190);

  camera = new THREE.PerspectiveCamera(54, window.innerWidth / window.innerHeight, 0.1, 600);
  clock = new THREE.Clock();

  hemiLight = new THREE.HemisphereLight(0xc8e0ff, 0x44583c, 1.2);
  scene.add(hemiLight);
  sunLight = new THREE.DirectionalLight(0xfff2d8, 0.9);
  sunLight.position.set(24, 38, 18);
  scene.add(sunLight);
  fillLight = new THREE.DirectionalLight(0x6a8ab0, 0.35);
  fillLight.position.set(-20, 14, -16);
  scene.add(fillLight);

  // 2 тёплых фонарных пула (спереди и сзади ствола) — покрывают 360° помоста и выруба при 60 FPS!
  [0, 180].forEach(function (deg) {
    var rad = deg * Math.PI / 180;
    var ld = new THREE.PointLight(0xffc66e, 0.14, 18, 1.35);
    ld.position.set(Math.sin(rad) * 3.9, 2.65, Math.cos(rad) * 3.9);
    scene.add(ld);
    deckLights.push(ld);
  });

  var ground = new THREE.Mesh(
    new THREE.CircleGeometry(95, 48),
    new THREE.MeshStandardMaterial({ color: 0x4b6b3c, roughness: 1 })
  );
  ground.rotation.x = -Math.PI / 2;
  scene.add(ground);

  var grid = new THREE.GridHelper(120, 60, 0x2c3a2c, 0x243024);
  grid.position.y = 0.02;
  grid.material.transparent = true;
  grid.material.opacity = 0.2;
  scene.add(grid);

  treeGroup = new THREE.Group();
  scene.add(treeGroup);
  upperGroup = new THREE.Group();
  upperGroup.position.set(0, BREAK_Y, 0);
  treeGroup.add(upperGroup);

  toolPivot = new THREE.Group();
  toolPivot.visible = false;
  scene.add(toolPivot);

  var ringGeo = new THREE.RingGeometry(0.28, 0.42, 24);
  var ringMat = new THREE.MeshBasicMaterial({ color: 0x86e0a8, side: THREE.DoubleSide, transparent: true, opacity: 0.78, depthTest: false });
  targetMarker = new THREE.Mesh(ringGeo, ringMat);
  targetMarker.visible = false;
  scene.add(targetMarker);

  elHud = document.getElementById('hud');
  elStatus = document.getElementById('status');
  elBank = document.getElementById('pillBank');
  elBag = document.getElementById('pillBag');
  elAcorns = document.getElementById('pillAcorns');
  elHeatWrap = document.getElementById('heatWrap');
  elHeatFill = document.getElementById('heatFill');
  elHeatLabel = document.getElementById('heatLabel');
  elSellToast = document.getElementById('sellToast');
  elBig = document.getElementById('bigtext');
  elBubble = document.getElementById('bubble');
  elLog = document.getElementById('log');
  elShopDrawer = document.getElementById('shopDrawer');
  elShopList = document.getElementById('shopList');
  elBtnAxe = document.getElementById('btnToolAxe');
  elBtnSaw = document.getElementById('btnToolSaw');
  elBtnShop = document.getElementById('btnShop');
  elBtnSpeed = document.getElementById('btnSpeedMode');

  bindUI();
  bindPointer();
  updateCamera();
  updateHud();

  loadAll().then(function () {
    setStatus('готово — руби 360° (HP скрыто, смотри по выемкам!)');
    updateHud();
  }).catch(function (e) {
    if (elLog) elLog.textContent = 'Ошибка: ' + e.message;
    setStatus('ошибка загрузки');
  });

  animate();
}

function loadAll() {
  var keys = [
    'trunk_stump_base', 'trunk_chop_ring', 'trunk_upper_tall',
    'trunk_mid', 'trunk_top', 'canopy_cluster', 'chip_debris',
    'wizard_sit', 'beaver_01', 'beaver_02', 'stump_seat', 'campfire',
    'axe_iron', 'axe_rune', 'chainsaw', 'chainsaw_pro'
  ];
  var seq = Promise.resolve(), done = 0;
  keys.forEach(function (k) {
    seq = seq.then(function () {
      setStatus('загрузка ' + (done + 1) + '/' + keys.length + '…');
      return loadGLB(k).then(function (obj) { trunkVariants[k] = obj; done++; });
    });
  });
  return seq.then(buildScene);
}

function buildScene() {
  trunkStumpBase = trunkVariants['trunk_stump_base'];
  treeGroup.add(trunkStumpBase);

  trunkChopRing = trunkVariants['trunk_chop_ring'];
  trunkChopRing.traverse(function (o) {
    if (!o.name) return;
    if (o.name === 'trunk_spindle') { spindleNode = o; return; }
    var m = /^sec_(\d+)_(\d+)$/.exec(o.name);
    if (m) {
      var s = parseInt(m[1], 10), l = parseInt(m[2], 10);
      if (s >= 0 && s < NUM_SECTORS && l >= 0 && l < NUM_LAYERS) {
        sectorNodes[s][l] = o;
        sectorBasePos[s][l] = o.position.clone();
        if (l === 0) sectorCenters[s] = { x: o.position.x, z: o.position.z };
      }
    }
  });
  treeGroup.add(trunkChopRing);

  // 3D-заруб топором в коре до первого откола (острые деревянные щепы-засечки, без коробок и рамок!)
  var splinterWoodMat = new THREE.MeshStandardMaterial({ color: 0xe0ba7d, roughness: 0.85, flatShading: true });
  var splinterShadeMat = new THREE.MeshStandardMaterial({ color: 0xb08652, roughness: 0.90, flatShading: true });
  var splinterBarkMat = new THREE.MeshStandardMaterial({ color: 0x4b3320, roughness: 0.95, flatShading: true });
  var splinterGeo = new THREE.ConeGeometry(0.044, 0.24, 4);
  for (var cs = 0; cs < NUM_SECTORS; cs++) {
    var f = (cs % 2 === 0) ? 1 : -1;
    var scar = new THREE.Group();
    // Веер острых золотистых щепок, выбитых горизонтальным ударом топора по коре
    [
      [-0.16 * f,  0.04, 0.03,  0.35,  0.20 * f,  1.28 * f, 1.05, false],
      [ 0.16 * f,  0.03, 0.03,  0.32, -0.22 * f, -1.24 * f, 1.00, false],
      [-0.08 * f, -0.05, 0.03, -0.38,  0.18 * f,  1.88 * f, 0.95, true],
      [ 0.10 * f, -0.04, 0.03, -0.35, -0.18 * f, -1.85 * f, 0.90, false],
      [ 0.00,      0.01, 0.04,  0.22,  0.08 * f,  1.52 * f, 1.15, false]
    ].forEach(function (sp) {
      var sh = new THREE.Mesh(splinterGeo, sp[7] ? splinterShadeMat : splinterWoodMat);
      sh.position.set(sp[0], sp[1], sp[2]);
      sh.rotation.set(sp[3], sp[4], sp[5]);
      sh.scale.set(0.68, sp[6], 0.36);
      scar.add(sh);
    });
    scar.visible = false;
    treeGroup.add(scar);
    crackScars[cs] = scar;

    // Небольшие органичные щепки-задиры по бокам V-выруба
    var lip = new THREE.Group();
    [
      [-0.19 * f,  0.14, 0.02,  0.30,  0.14 * f,  2.80, 0.65, true],
      [ 0.16 * f, -0.14, 0.02, -0.28, -0.14 * f, -0.30, 0.65, false]
    ].forEach(function (sp) {
      var tooth = new THREE.Mesh(splinterGeo, sp[7] ? splinterBarkMat : splinterWoodMat);
      tooth.position.set(sp[0], sp[1], sp[2]);
      tooth.rotation.set(sp[3], sp[4], sp[5]);
      tooth.scale.set(0.65, sp[6], 0.35);
      lip.add(tooth);
    });
    lip.visible = false;
    treeGroup.add(lip);
    notchLips[cs] = lip;
  }

  trunkUpperTall = trunkVariants['trunk_upper_tall'];
  trunkUpperTall.position.set(0, CHOP_TOP_Y - BREAK_Y, 0);
  upperGroup.add(trunkUpperTall);

  addUpper(trunkVariants['trunk_mid'], 0, 8, 0, 0, 1);
  addUpper(trunkVariants['trunk_top'], 0, 16, 0, 0, 1);
  [[2.5, 19.0, 1.5, 0, 1.0], [-2.8, 20.0, 0.5, 40, 0.95], [0.5, 21.5, -2.5, 110, 1.05], [-0.5, 22.0, 2.0, 200, 0.9]].forEach(function (p) {
    addUpper(trunkVariants['canopy_cluster'].clone(true), p[0], p[1], p[2], p[3], p[4]);
  });

  // 3D инструменты для показа активного инструмента и его эволюции
  ['axe_iron', 'axe_rune', 'chainsaw', 'chainsaw_pro'].forEach(function (tk) {
    var tm = trunkVariants[tk];
    if (!tm) return;
    tm.scale.setScalar(1.45);
    if (tk.indexOf('axe_') === 0) {
      tm.rotation.set(0.35, -Math.PI * 0.5, 0.25);
      tm.position.set(0, -0.35, 0);
    } else {
      tm.rotation.set(0, Math.PI * 0.5, 0);
    }
    tm.visible = false;
    toolPivot.add(tm);
    toolMeshes[tk] = tm;
  });

  // Гном на пне + костёр
  stumpSeat = trunkVariants['stump_seat'];
  stumpSeat.position.set(-9.6, 0, 1.2);
  stumpSeat.rotation.y = 0.5;
  scene.add(stumpSeat);

  wizard = trunkVariants['wizard_sit'];
  wizard.position.set(-9.6, 0, 1.2);
  wizard.rotation.y = faceTo(wizard.position, new THREE.Vector3(0, 0, 0));
  wizard.traverse(function (o) { if (o.name && o.name.indexOf('wizard_') === 0) wizardParts[o.name] = o; });
  scene.add(wizard);

  var fire = trunkVariants['campfire'];
  fire.position.set(-12.5, 0, 5.5);
  scene.add(fire);

  // Круговой деревянный помост лесоруба с 3 безопасными сходнями, 6 фонарями и северными воротами валки!
  if (trunkVariants['chop_deck_ring']) {
    scene.add(trunkVariants['chop_deck_ring']);
  }

  // Северная просека валки (-Z) + 3 бревенчатых ложа-подкладки (гигант всегда падает точно на них!)
  var corrPad = new THREE.Mesh(
    new THREE.PlaneGeometry(10.5, 28.0),
    new THREE.MeshStandardMaterial({ color: 0x5c4a34, roughness: 1 })
  );
  corrPad.rotation.x = -Math.PI / 2;
  corrPad.position.set(0, 0.014, -18.5);
  scene.add(corrPad);
  if (trunkVariants['timber_skid_cradle']) {
    [-11.5, -17.2, -22.8].forEach(function (cz) {
      var cr = trunkVariants['timber_skid_cradle'].clone(true);
      cr.position.set(0, 0, cz);
      cr.scale.setScalar(1.05);
      scene.add(cr);
    });
  }

  // Два бобра (появляются прямо на деревянном помосте у зоны рубки, когда нанимаются за жёлуди!)
  var bAngles = [-20 * Math.PI / 180, 20 * Math.PI / 180];
  ['beaver_01', 'beaver_02'].forEach(function (bk, idx) {
    var b = trunkVariants[bk];
    var r = 3.22;
    b.position.set(Math.sin(bAngles[idx]) * r, 0.98, Math.cos(bAngles[idx]) * r);
    b.rotation.y = faceTo(b.position, new THREE.Vector3(0, 0.98, 0));
    b.visible = false;
    b.traverse(function (o) { if (o.name && o.name.indexOf('beaver_') === 0) beaverPartMaps[idx][o.name] = o; });
    scene.add(b);
    beaverNodes[idx] = b;
  });

  // Пул 3D-щепок
  var chipTemplate = trunkVariants['chip_debris'];
  for (var i = 0; i < 48; i++) {
    var m = chipTemplate ? chipTemplate.clone(true) : new THREE.Mesh(
      new THREE.BoxGeometry(0.13, 0.09, 0.16),
      new THREE.MeshStandardMaterial({ color: pick(RGBA.cut), roughness: 0.95 })
    );
    m.visible = false;
    scene.add(m);
    chipPool.push(m);
  }

  syncRadialVisuals();
  syncBeavers();
  updateActiveToolMesh();
  updateHud();
}

function addUpper(obj, x, y, z, rotYDeg, scale) {
  obj.position.set(x, y - BREAK_Y, z);
  obj.rotation.y = rotYDeg * Math.PI / 180;
  if (scale !== 1) obj.scale.setScalar(scale);
  upperGroup.add(obj);
}
function faceTo(from, to) { return Math.atan2(-(to.x - from.x), -(to.z - from.z)); }
function isObjectTrulyVisible(obj) { var cur = obj; while (cur) { if (!cur.visible) return false; cur = cur.parent; } return true; }

function syncBeavers() {
  for (var i = 0; i < 2; i++) {
    if (beaverNodes[i]) beaverNodes[i].visible = (i < G.beavers);
  }
}

function updateActiveToolMesh() {
  var showKey = null;
  if (G.activeTool === 'chainsaw' && G.hasSaw) showKey = isSawEvo() ? 'chainsaw_pro' : 'chainsaw';
  else if (G.activeTool === 'axe' && G.hasAxe) showKey = isAxeEvo() ? 'axe_rune' : 'axe_iron';
  Object.keys(toolMeshes).forEach(function (k) { toolMeshes[k].visible = (k === showKey); });
  if (toolPivot) toolPivot.visible = (showKey !== null && phase === 'idle');
}

function positionToolNear(point) {
  if (!toolPivot || !toolPivot.visible) return;
  var dir = new THREE.Vector3(point.x, 0, point.z);
  if (dir.lengthSq() < 0.001) dir.set(0, 0, 1);
  dir.normalize();
  var right = new THREE.Vector3(-dir.z, 0, dir.x);
  toolPivot.position.set(
    dir.x * 3.15 + right.x * 0.55,
    BREAK_Y + 0.15,
    dir.z * 3.15 + right.z * 0.55
  );
  toolPivot.lookAt(point.x, BREAK_Y, point.z);
}

// ---------- поиск сектора и скрытый урон v2 ----------
function cameraFacingHitPoint() {
  return new THREE.Vector3(Math.sin(camYaw) * 2.32, BREAK_Y, Math.cos(camYaw) * 2.32);
}

function findBestSectorForPoint(px, pz) {
  var best = -1, bestDist = Infinity;
  for (var s = 0; s < NUM_SECTORS; s++) {
    if (G.sectorLayers[s] >= NUM_LAYERS) continue;
    var c = sectorCenters[s];
    var d2 = (px - c.x) * (px - c.x) + (pz - c.z) * (pz - c.z);
    if (d2 < bestDist) { bestDist = d2; best = s; }
  }
  return best;
}

function spawnImpactRing(pos, radialDir, hex, maxScale) {
  var geo = new THREE.RingGeometry(0.14, 0.24, 18);
  var mat = new THREE.MeshBasicMaterial({ color: hex || 0xffe49a, side: THREE.DoubleSide, transparent: true, opacity: 0.9, depthTest: false });
  var m = new THREE.Mesh(geo, mat);
  var dir = (radialDir && radialDir.lengthSq() > 0.001) ? radialDir.clone().normalize() : new THREE.Vector3(0, 0, 1);
  m.position.copy(pos).addScaledVector(dir, 0.14);
  m.lookAt(m.position.clone().add(dir));
  m.userData.life = 0.20;
  m.userData.maxLife = 0.20;
  m.userData.maxScale = maxScale || 2.8;
  scene.add(m);
  impactRings.push(m);
}

function flashChunk(node) {
  if (!node) return;
  var now = performance.now();
  node.traverse(function (o) {
    if (!o.isMesh || !o.material || !o.material.emissive) return;
    if (!o.userData._matCloned) {
      o.material = o.material.clone();
      o.userData._matCloned = true;
    }
    var orig = o.userData._origEmissive !== undefined ? o.userData._origEmissive : o.material.emissive.getHex();
    o.userData._origEmissive = orig;
    o.material.emissive.setHex(0x6b4a20);
    flashTimers.push({ mat: o.material, origHex: orig, end: now + 75 });
  });
}

function spawnFlyingChunk(node, outDir) {
  if (!node) return;
  var clone = node.clone(true);
  clone.visible = true;
  var wp = new THREE.Vector3();
  node.getWorldPosition(wp);
  clone.position.copy(wp);
  clone.scale.setScalar(0.88);
  var dir = (outDir && outDir.lengthSq() > 0.001) ? outDir.clone().normalize() : new THREE.Vector3(0, 0, 1);
  clone.userData.v = new THREE.Vector3(
    dir.x * (4.2 + Math.random() * 2.4) + (Math.random() - 0.5) * 2.0,
    2.8 + Math.random() * 2.2,
    dir.z * (4.2 + Math.random() * 2.4) + (Math.random() - 0.5) * 2.0
  );
  clone.userData.spin = new THREE.Vector3(
    (Math.random() - 0.5) * 8, (Math.random() - 0.5) * 8, (Math.random() - 0.5) * 8
  );
  clone.userData.life = 1.05;
  scene.add(clone);
  flyingChunks.push(clone);
}

function syncRadialVisuals() {
  for (var s = 0; s < NUM_SECTORS; s++) {
    var lv = G.sectorLayers[s];
    var scar = crackScars[s];
    var showScar = false;
    for (var l = 0; l < NUM_LAYERS; l++) {
      var node = sectorNodes[s][l];
      if (!node) continue;
      var visible = (phase !== 'fall' && phase !== 'landed') ? (l >= lv) : false;
      node.visible = visible;
      var bp = sectorBasePos[s][l];
      if (bp) {
        // Кора и слои остаются строго на своём месте без «вырезанного чёрного квадрата»!
        node.position.copy(bp);
        node.scale.set(1, 1, 1);
        if (visible && l === lv && phase === 'idle') {
          var maxHp = CFG.layerNotchHp[l] || 5;
          var steps = CFG.layerCrackSteps[l] || 2;
          var wear = clamp01(1 - (G.sectorHp[s] / Math.max(maxHp, 1)));
          var crackStep = Math.floor(wear * steps);
          if (crackStep > 0 && scar && l === 0) {
            var frac = crackStep / steps;
            var dirOut = new THREE.Vector3(bp.x, 0, bp.z);
            var rSurf = dirOut.length();
            if (rSurf > 0.0001) dirOut.divideScalar(rSurf);
            var gashR = Math.max(0.45, rSurf + 0.11);
            scar.position.set(dirOut.x * gashR, BREAK_Y, dirOut.z * gashR);
            scar.lookAt(scar.position.x + dirOut.x, BREAK_Y, scar.position.z + dirOut.z);
            scar.scale.set(0.65 + frac * 0.45, 0.60 + frac * 0.55, 0.70 + frac * 0.40);
            scar.visible = true;
            showScar = true;
          }
        }
      }
    }
    if (scar && !showScar) scar.visible = false;
    var lip = notchLips[s];
    if (lip) {
      var bpCur = (lv < NUM_LAYERS) ? sectorBasePos[s][lv] : null;
      if (lv > 0 && lv < NUM_LAYERS && phase === 'idle' && bpCur) {
        var outDir = new THREE.Vector3(bpCur.x, 0, bpCur.z);
        var rCur = outDir.length();
        if (rCur > 0.001) outDir.divideScalar(rCur);
        var lipR = Math.max(0.45, rCur + 0.06);
        lip.position.set(outDir.x * lipR, BREAK_Y, outDir.z * lipR);
        lip.lookAt(lip.position.x + outDir.x, BREAK_Y, lip.position.z + outDir.z);
        // Высота угловых щепок растёт вместе с раскрытием V-выруба!
        var ySpread = 0.85 + lv * 0.28;
        lip.scale.set(0.85, ySpread, 0.85);
        lip.visible = true;
      } else {
        lip.visible = false;
      }
    }
  }
  if (spindleNode) spindleNode.visible = (phase !== 'fall' && phase !== 'landed');
}

function applyHiddenDamage(dmg, worldPos, isBeaver) {
  if (phase !== 'idle' || dmg <= 0) return;
  var rem = dmg * G.testMult;
  var brokeAny = false;
  var crackedAny = false;
  var lastHitNode = null;
  while (rem > 1e-6) {
    var s = findBestSectorForPoint(worldPos.x, worldPos.z);
    if (s < 0) {
      G.spindleHp -= rem;
      rem = 0;
      if (G.spindleHp <= 0) {
        G.spindleHp = 0;
        startFall();
        return;
      }
      break;
    }
    var curLv = G.sectorLayers[s];
    var maxHp = CFG.layerNotchHp[curLv] || 5;
    var steps = CFG.layerCrackSteps[curLv] || 2;
    var prevStep = Math.floor(clamp01(1 - G.sectorHp[s] / Math.max(maxHp, 1)) * steps);
    lastHitNode = sectorNodes[s][curLv];

    var take = Math.min(rem, G.sectorHp[s]);
    G.sectorHp[s] -= take;
    rem -= take;
    if (G.sectorHp[s] <= 1e-6) {
      brokeAny = true;
      var brokenNode = sectorNodes[s][curLv];
      var drop = CFG.layerAcornDrop[curLv] || 1;
      G.acorns += drop;
      G.sectorLayers[s] = curLv + 1;
      G.notchesBroken++;
      G.sectorHp[s] = (G.sectorLayers[s] < NUM_LAYERS) ? CFG.layerNotchHp[G.sectorLayers[s]] : 0;

      var c = sectorCenters[s];
      var popP = new THREE.Vector3(c.x, BREAK_Y + 0.15, c.z);
      var out = new THREE.Vector3(c.x, 0, c.z).normalize();
      // Реальный физический откол: сам вырубленный кусок коры/древесины вылетает и кувыркается!
      if (flyingChunks.length < 14) spawnFlyingChunk(brokenNode, out);
      for (var j = 0; j < 9; j++) spawnChip(popP, out);
      for (var d = 0; d < 3; d++) spawnDust(popP);
      if (!isBeaver) {
        spawnImpactRing(popP, out, 0xffcf66, 3.6);
        playSfx('pop');
        buzz([28, 18, 40]);
        hitStopUntil = performance.now() + 40;
      }
      // Всплывают ТОЛЬКО жёлуди — НИКАКИХ цифр урона!
      floatBadge('+' + drop + ' 🌰', popP, '#ffcf66');

      var minLv = NUM_LAYERS;
      for (var i = 0; i < NUM_SECTORS; i++) if (G.sectorLayers[i] < minLv) minLv = G.sectorLayers[i];
      if (minLv > G.ringsCleared) {
        var bonus = CFG.layerRingBonus[G.ringsCleared] || 10;
        G.acorns += bonus;
        G.ringsCleared = minLv;
        floatBadge('360° +' + bonus + ' 🌰', new THREE.Vector3(0, BREAK_Y + 1.4, 2.2), '#ffe680');
        if (G.ringsCleared === 1) say('Первое кольцо коры снято 360°! Лови бонус жёлудей!');
        else if (G.ringsCleared === 3) say('Половина ствола пройдена! Слышишь треск?');
        else if (G.ringsCleared === 6) say('Осталась тонкая шпилька — дожимай!');
      }
    } else {
      var nextStep = Math.floor(clamp01(1 - G.sectorHp[s] / Math.max(maxHp, 1)) * steps);
      if (nextStep > prevStep) {
        crackedAny = true;
        var c2 = sectorCenters[s];
        var crP = new THREE.Vector3(c2.x, BREAK_Y + 0.05, c2.z);
        var out2 = new THREE.Vector3(c2.x, 0, c2.z).normalize();
        for (var k = 0; k < 6; k++) spawnChip(crP, out2);
        spawnDust(crP);
        if (!isBeaver) {
          spawnImpactRing(crP, out2, 0xf6d488, 2.9);
          playSfx('crack');
          buzz(24);
          hitStopUntil = performance.now() + 28;
        }
      }
    }
  }
  if (!isBeaver && lastHitNode) flashChunk(lastHitNode);
  if (brokeAny || crackedAny) {
    syncRadialVisuals();
    if (!isBeaver) shakeT = Math.min(1.25, shakeT + (brokeAny ? 0.85 : 0.62));
  }
  updateHud();
}

function hit(point) {
  if (phase !== 'idle') return;
  var now = performance.now();
  var minMs = (1000 / getActiveRate()) * 0.85;
  if (now - lastHit < minMs) return;

  var p = point ? point.clone() : cameraFacingHitPoint();
  chopPoint.copy(p);
  var flat = new THREE.Vector3(p.x, 0, p.z);
  if (flat.lengthSq() > 0.001) lastHitDir.copy(flat.normalize());

  if (G.activeTool === 'chainsaw' && G.hasSaw) {
    if (G.overheated) {
      if (now - lastHit > 500) {
        lastHit = now;
        playSfx('overheat');
        floatBadge('🔥 ПЕРЕГРЕВ! Бери Топор!', p, '#ff6e54');
        say('Пила перегрета — переключись на Топор, пока остывает!');
      }
      return;
    }
    lastHit = now;
    G.lastSawAt = now;
    G.heat = Math.min(100, G.heat + CFG.saw.heat[G.sawHeatLv] / CFG.saw.tickRate);
    if (G.heat >= 100) {
      G.overheated = true;
      playSfx('overheat');
      buzz([40, 30, 55]);
      for (var st = 0; st < 5; st++) spawnDust(p, 0xeef2f8);
      floatBadge('💥 ПЕРЕГРЕВ!', p, '#ff5c48');
      say('Перегрел пилу! Хватай Топор — пила остынет сама!');
    }
    var sawGain = Math.max(1, Math.round(getClickYield() * CFG.saw.yieldTickMult * G.testMult));
    G.sawdustBag = Math.min(getCarryCap(), G.sawdustBag + sawGain);
    positionToolNear(p);
    toolSwingT = 1.0;
    playSfx('saw');
    for (var sc = 0; sc < 3; sc++) spawnChip(p, lastHitDir);
    spawnImpactRing(p, lastHitDir, 0xffa648, 1.8);
    shakeT = Math.min(1.1, shakeT + 0.32);
    applyHiddenDamage(getSawDmg(), p, false);
    updateHud();
    return;
  }

  lastHit = now;
  var gain = Math.max(1, Math.round(getClickYield() * G.testMult));
  G.sawdustBag = Math.min(getCarryCap(), G.sawdustBag + gain);
  positionToolNear(p);
  toolSwingT = 1.0;
  playSfx('hit');
  buzz(12);
  for (var i = 0; i < S.chipCount + 1; i++) spawnChip(p, lastHitDir);
  spawnImpactRing(p, lastHitDir, 0xffe49a, 2.2);
  shakeT = Math.min(1.1, shakeT + 0.54);
  applyHiddenDamage(getAxeDmg(), p, false);
  updateHud();
}

function sellBag() {
  if (G.sawdustBag <= 0) return;
  var amt = G.sawdustBag;
  G.sawdustBank += amt;
  G.sawdustBag = 0;
  playSfx('coin');
  floatBadge('+' + fmt(amt) + ' 🪵 в банк!', new THREE.Vector3(0, BREAK_Y + 1.2, 2.2), '#ffe072');
  setStatus('сдано Торговцу: +' + fmt(amt) + ' опилок');
  updateHud();
  renderShop();
}

// ---------- магазин v2 (точные цены из Config.lua) ----------
function hasAffordable() {
  var sb = G.sawdustBank, ac = G.acorns;
  if (!G.hasAxe && sb >= CFG.axe.unlock) return true;
  if (G.hasAxe && ((G.axeDmgLv < CFG.axe.dmgCost.length && sb >= CFG.axe.dmgCost[G.axeDmgLv]) ||
      (G.axeSpdLv < CFG.axe.spdCost.length && sb >= CFG.axe.spdCost[G.axeSpdLv]))) return true;
  if (!G.hasSaw && sb >= CFG.saw.unlock) return true;
  if (G.hasSaw && ((G.sawDmgLv < CFG.saw.dmgCost.length && sb >= CFG.saw.dmgCost[G.sawDmgLv]) ||
      (G.sawHeatLv < CFG.saw.heatCost.length && sb >= CFG.saw.heatCost[G.sawHeatLv]) ||
      (G.sawCoolLv < CFG.saw.coolCost.length && sb >= CFG.saw.coolCost[G.sawCoolLv]))) return true;
  if ((G.carryLv < CFG.char.carryCost.length && sb >= CFG.char.carryCost[G.carryLv]) ||
      (G.moveLv < CFG.char.moveCost.length && sb >= CFG.char.moveCost[G.moveLv]) ||
      (G.yieldLv < CFG.char.yieldCost.length && sb >= CFG.char.yieldCost[G.yieldLv])) return true;
  if (G.beavers === 0 && ac >= CFG.beaver.firstCost) return true;
  if (G.beavers >= 1) {
    if (G.beavers < 2 && ac >= CFG.beaver.secondCost) return true;
    if ((G.beaverSpdLv < CFG.beaver.spdCost.length && ac >= CFG.beaver.spdCost[G.beaverSpdLv]) ||
        (G.beaverYldLv < CFG.beaver.yldCost.length && ac >= CFG.beaver.yldCost[G.beaverYldLv])) return true;
  }
  return false;
}

function tryBuy(id) {
  var wasAxe = isAxeEvo(), wasSaw = isSawEvo();
  if (id === 'axe_unlock' && !G.hasAxe && G.sawdustBank >= CFG.axe.unlock) {
    G.sawdustBank -= CFG.axe.unlock; G.hasAxe = true; G.activeTool = 'axe';
    say('Топор куплен! Качай его — на макс. он станет Рунным!');
  } else if (id === 'axe_dmg' && G.hasAxe && G.axeDmgLv < CFG.axe.dmgCost.length && G.sawdustBank >= CFG.axe.dmgCost[G.axeDmgLv]) {
    G.sawdustBank -= CFG.axe.dmgCost[G.axeDmgLv]; G.axeDmgLv++;
  } else if (id === 'axe_spd' && G.hasAxe && G.axeSpdLv < CFG.axe.spdCost.length && G.sawdustBank >= CFG.axe.spdCost[G.axeSpdLv]) {
    G.sawdustBank -= CFG.axe.spdCost[G.axeSpdLv]; G.axeSpdLv++;
  } else if (id === 'saw_unlock' && !G.hasSaw && G.sawdustBank >= CFG.saw.unlock) {
    G.sawdustBank -= CFG.saw.unlock; G.hasSaw = true; G.activeTool = 'chainsaw';
    say('Бензопила готова! Следи за перегревом и меняй на топор!');
  } else if (id === 'saw_dmg' && G.hasSaw && G.sawDmgLv < CFG.saw.dmgCost.length && G.sawdustBank >= CFG.saw.dmgCost[G.sawDmgLv]) {
    G.sawdustBank -= CFG.saw.dmgCost[G.sawDmgLv]; G.sawDmgLv++;
  } else if (id === 'saw_heat' && G.hasSaw && G.sawHeatLv < CFG.saw.heatCost.length && G.sawdustBank >= CFG.saw.heatCost[G.sawHeatLv]) {
    G.sawdustBank -= CFG.saw.heatCost[G.sawHeatLv]; G.sawHeatLv++;
  } else if (id === 'saw_cool' && G.hasSaw && G.sawCoolLv < CFG.saw.coolCost.length && G.sawdustBank >= CFG.saw.coolCost[G.sawCoolLv]) {
    G.sawdustBank -= CFG.saw.coolCost[G.sawCoolLv]; G.sawCoolLv++;
  } else if (id === 'carry' && G.carryLv < CFG.char.carryCost.length && G.sawdustBank >= CFG.char.carryCost[G.carryLv]) {
    G.sawdustBank -= CFG.char.carryCost[G.carryLv]; G.carryLv++;
  } else if (id === 'move' && G.moveLv < CFG.char.moveCost.length && G.sawdustBank >= CFG.char.moveCost[G.moveLv]) {
    G.sawdustBank -= CFG.char.moveCost[G.moveLv]; G.moveLv++;
  } else if (id === 'yield' && G.yieldLv < CFG.char.yieldCost.length && G.sawdustBank >= CFG.char.yieldCost[G.yieldLv]) {
    G.sawdustBank -= CFG.char.yieldCost[G.yieldLv]; G.yieldLv++;
  } else if (id === 'beaver_1' && G.beavers === 0 && G.acorns >= CFG.beaver.firstCost) {
    G.acorns -= CFG.beaver.firstCost; G.beavers = 1; syncBeavers();
    say('Бобёр #1 нанят! Он грызёт ствол и носит опилки сразу в банк.');
  } else if (id === 'beaver_2' && G.beavers === 1 && G.acorns >= CFG.beaver.secondCost) {
    G.acorns -= CFG.beaver.secondCost; G.beavers = 2; syncBeavers();
    say('Два бобра в деле! Щепки летят с обеих сторон!');
  } else if (id === 'beaver_spd' && G.beavers >= 1 && G.beaverSpdLv < CFG.beaver.spdCost.length && G.acorns >= CFG.beaver.spdCost[G.beaverSpdLv]) {
    G.acorns -= CFG.beaver.spdCost[G.beaverSpdLv]; G.beaverSpdLv++;
  } else if (id === 'beaver_yld' && G.beavers >= 1 && G.beaverYldLv < CFG.beaver.yldCost.length && G.acorns >= CFG.beaver.yldCost[G.beaverYldLv]) {
    G.acorns -= CFG.beaver.yldCost[G.beaverYldLv]; G.beaverYldLv++;
  } else {
    return;
  }

  if (!wasAxe && isAxeEvo()) {
    showBigText('✨ РУННЫЙ ТОПОР!');
    say('Рунная сталь проснулась! Топор визуально улучшился!');
  }
  if (!wasSaw && isSawEvo()) {
    showBigText('🔥 ПРО-БЕНЗОПИЛА!');
    say('Про-бензопила! Вот теперь великан падёт!');
  }
  updateActiveToolMesh();
  updateHud();
  renderShop();
}

function makeCardHtml(id, title, sub, cost, curr, lockedText) {
  var bal = curr === 'acorn' ? G.acorns : G.sawdustBank;
  var ico = curr === 'acorn' ? '🌰' : '🪵';
  var isMax = (cost === null && !lockedText);
  var can = (!isMax && !lockedText && bal >= cost);
  var cls = isMax ? 'card maxed' : (can ? 'card can' : 'card');
  var btnCls = isMax ? 'cardBtn maxBtn' : (lockedText ? 'cardBtn locked' : (can ? (curr === 'acorn' ? 'cardBtn buyAcorn' : 'cardBtn buySaw') : 'cardBtn locked'));
  var btnTxt = isMax ? '✨ МАКС' : (lockedText ? lockedText : (can ? ('Купить<br>' + fmt(cost) + ' ' + ico) : (fmt(cost) + ' ' + ico)));
  return '<div class="' + cls + '"><div class="cardInfo"><div class="cardTitle">' + title + '</div><div class="cardSub">' + sub + '</div></div>' +
    '<button class="' + btnCls + '" data-buy="' + id + '">' + btnTxt + '</button></div>';
}

function renderShop() {
  if (!elShopList) return;
  var html = '';
  if (activeTab === 'axe') {
    if (!G.hasAxe) {
      html += makeCardHtml('axe_unlock', '🪓 Купить Топор', 'Заменит голые руки · откроет прокачку и эволюцию', CFG.axe.unlock, 'saw', null);
    } else {
      html += makeCardHtml('axe_info', isAxeEvo() ? '✨ Рунный эльфийский топор' : '🪓 Эволюция топора',
        isAxeEvo() ? 'Эволюция открыта! Максимальная мощь топора.' : ('Докачай силу (' + G.axeDmgLv + '/8) и скорость (' + G.axeSpdLv + '/6)'),
        null, 'saw', isAxeEvo() ? null : 'Прогресс');
      html += makeCardHtml('axe_dmg', '💪 Сила удара (' + G.axeDmgLv + '/8)', 'Топор глубже вгрызается в толщу ствола',
        G.axeDmgLv < CFG.axe.dmgCost.length ? CFG.axe.dmgCost[G.axeDmgLv] : null, 'saw', null);
      html += makeCardHtml('axe_spd', '⚡ Скорость замаха (' + G.axeSpdLv + '/6)', 'Частота ударов: ' + CFG.axe.spd[G.axeSpdLv].toFixed(2) + '/с',
        G.axeSpdLv < CFG.axe.spdCost.length ? CFG.axe.spdCost[G.axeSpdLv] : null, 'saw', null);
    }
  } else if (activeTab === 'char') {
    html += makeCardHtml('carry', '🎒 Вместимость (' + G.carryLv + '/10)', 'Рюкзак: ' + fmt(getCarryCap()) + ' опилок',
      G.carryLv < CFG.char.carryCost.length ? CFG.char.carryCost[G.carryLv] : null, 'saw', null);
    html += makeCardHtml('move', '👟 Скорость бега (' + G.moveLv + '/8)', 'Бег: ' + CFG.char.move[G.moveLv].toFixed(1) + ' студ/с',
      G.moveLv < CFG.char.moveCost.length ? CFG.char.moveCost[G.moveLv] : null, 'saw', null);
    html += makeCardHtml('yield', '🪵 Опилки за клик (' + G.yieldLv + '/10)', 'Сейчас +' + fmt(getClickYield()) + ' опилок за удар',
      G.yieldLv < CFG.char.yieldCost.length ? CFG.char.yieldCost[G.yieldLv] : null, 'saw', null);
  } else if (activeTab === 'saw') {
    if (!G.hasSaw) {
      html += makeCardHtml('saw_unlock', '⚙️ Купить Бензопилу', 'Пилит быстро, но быстро греется — комбинируй с Топором!', CFG.saw.unlock, 'saw', null);
    } else {
      html += makeCardHtml('saw_info', isSawEvo() ? '🔥 Про-бензопила' : '⚙️ Эволюция пилы',
        isSawEvo() ? 'Эволюция открыта! Финальная мощь.' : 'Докачай все 3 ветки до макс. для Про-бензопилы!',
        null, 'saw', isSawEvo() ? null : 'Прогресс');
      html += makeCardHtml('saw_dmg', '🪚 Мощь цепи (' + G.sawDmgLv + '/8)', 'Быстрее пропиливает плотную сердцевину',
        G.sawDmgLv < CFG.saw.dmgCost.length ? CFG.saw.dmgCost[G.sawDmgLv] : null, 'saw', null);
      html += makeCardHtml('saw_heat', '🛡️ Анти-перегрев (' + G.sawHeatLv + '/6)', 'Работа до перегрева: ~' + (100 / CFG.saw.heat[G.sawHeatLv]).toFixed(1) + ' с',
        G.sawHeatLv < CFG.saw.heatCost.length ? CFG.saw.heatCost[G.sawHeatLv] : null, 'saw', null);
      html += makeCardHtml('saw_cool', '❄️ Охлаждение (' + G.sawCoolLv + '/6)', 'Остывает за ~' + (100 / CFG.saw.cool[G.sawCoolLv]).toFixed(1) + ' с',
        G.sawCoolLv < CFG.saw.coolCost.length ? CFG.saw.coolCost[G.sawCoolLv] : null, 'saw', null);
    }
  } else if (activeTab === 'beaver') {
    if (G.beavers === 0) {
      html += makeCardHtml('beaver_1', '🦫 Нанять Бобра #1', 'Пассивно грызёт ствол и носит опилки сразу в банк', CFG.beaver.firstCost, 'acorn', null);
    } else {
      html += makeCardHtml('beaver_spd', '⚡ Скорость грызни (' + G.beaverSpdLv + '/6)', CFG.beaver.rate[G.beaverSpdLv].toFixed(2) + ' укусов/с · выгрызает выемки',
        G.beaverSpdLv < CFG.beaver.spdCost.length ? CFG.beaver.spdCost[G.beaverSpdLv] : null, 'acorn', null);
      html += makeCardHtml('beaver_yld', '🪵 Принос опилок (' + G.beaverYldLv + '/6)', '+' + fmt(CFG.beaver.yld[G.beaverYldLv]) + ' опилок/укус сразу в банк',
        G.beaverYldLv < CFG.beaver.yldCost.length ? CFG.beaver.yldCost[G.beaverYldLv] : null, 'acorn', null);
      html += makeCardHtml('beaver_2', '🦫🦫 Второй Бобёр (' + G.beavers + '/2)',
        G.beavers < 2 ? 'Дорогая веха: ×2 к пассивному грызению и опилкам!' : 'Оба бобра работают!',
        G.beavers < 2 ? CFG.beaver.secondCost : null, 'acorn', null);
    }
  }
  elShopList.innerHTML = html;
}

function updateHud() {
  if (!elBank) return;
  elBank.textContent = '🪵 ' + fmt(G.sawdustBank);
  var cap = getCarryCap();
  elBag.textContent = '🎒 ' + fmt(G.sawdustBag) + '/' + fmt(cap);
  var full = G.sawdustBag >= cap;
  elBag.classList.toggle('full', full);
  elSellToast.style.display = (full && phase === 'idle') ? 'block' : 'none';
  elAcorns.textContent = '🌰 ' + fmt(G.acorns);

  // Кнопки переключения инструментов
  var axeTxt = !G.hasAxe ? '✊ Руки' : (isAxeEvo() ? '✨ Рунный' : '🪓 Топор');
  elBtnAxe.textContent = axeTxt;
  elBtnAxe.className = (G.activeTool !== 'chainsaw') ? 'hi' : '';

  if (G.hasSaw) {
    elBtnSaw.textContent = isSawEvo() ? '🔥 Про-пила' : '⚙️ Пила';
    elBtnSaw.className = G.overheated ? 'overBtn' : (G.activeTool === 'chainsaw' ? 'sawOn' : '');
  } else {
    elBtnSaw.textContent = '🔒 Пила (' + fmt(CFG.saw.unlock) + ')';
    elBtnSaw.className = '';
  }

  elBtnShop.classList.toggle('shopGlow', hasAffordable());

  // Шкала перегрева бензопилы
  if (G.hasSaw && phase === 'idle') {
    elHeatWrap.style.display = 'block';
    elHeatFill.style.width = Math.round(G.heat) + '%';
    elHeatFill.classList.toggle('over', G.overheated);
    elHeatLabel.textContent = G.overheated
      ? ('💥 ПЕРЕГРЕВ! Остывает ' + Math.round(G.heat) + '% — бери Топор!')
      : ('🔥 Нагрев пилы ' + Math.round(G.heat) + '%');
  } else {
    elHeatWrap.style.display = 'none';
  }
}

// ---------- щепки, пыль, падение ----------
function spawnChip(p, radialDir) {
  var m = null;
  for (var i = 0; i < chipPool.length; i++) { if (!chipPool[i].visible) { m = chipPool[i]; break; } }
  if (!m) m = chipPool[0];
  m.visible = true;
  m.position.copy(p).add(new THREE.Vector3((Math.random() - 0.5) * 0.4, (Math.random() - 0.5) * 0.4, (Math.random() - 0.5) * 0.4));
  m.scale.setScalar(S.chipSize * (0.7 + Math.random() * 0.8));
  m.rotation.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
  var out = radialDir || new THREE.Vector3(0, 0, 1);
  var spd = 2.6 + Math.random() * 3.4;
  m.userData.v = new THREE.Vector3(out.x * spd + (Math.random() - 0.5) * 3.2, 2.0 + Math.random() * 3.8, out.z * spd + (Math.random() - 0.5) * 3.2);
  m.userData.spin = new THREE.Vector3((Math.random() - 0.5) * 9, (Math.random() - 0.5) * 9, (Math.random() - 0.5) * 9);
  m.userData.life = 1.0;
  chips.push(m);
}
function updateChips(dt) {
  for (var i = chips.length - 1; i >= 0; i--) {
    var c = chips[i];
    c.userData.life -= dt * 1.5;
    c.userData.v.y -= 15 * dt;
    c.position.addScaledVector(c.userData.v, dt);
    c.rotation.x += c.userData.spin.x * dt;
    c.rotation.y += c.userData.spin.y * dt;
    c.rotation.z += c.userData.spin.z * dt;
    if (c.userData.life <= 0 || c.position.y < -1) { c.visible = false; chips.splice(i, 1); }
  }
}
function spawnDust(pos, hex) {
  var m = new THREE.Mesh(new THREE.SphereGeometry(0.24, 6, 5), new THREE.MeshBasicMaterial({ color: hex || 0xcdbfa4, transparent: true, opacity: 0.36 }));
  m.position.copy(pos);
  m.userData.life = 1.4;
  m.userData.v = new THREE.Vector3((Math.random() - 0.5) * 4.5, 0.9 + Math.random() * 2.2, (Math.random() - 0.5) * 4.5);
  scene.add(m);
  dust.push(m);
}
function updateDust(dt) {
  for (var i = dust.length - 1; i >= 0; i--) {
    var d = dust[i];
    d.userData.life -= dt;
    d.position.addScaledVector(d.userData.v, dt);
    d.userData.v.multiplyScalar(0.95);
    d.scale.multiplyScalar(1 + dt * 1.6);
    d.material.opacity = Math.max(0, d.userData.life / 1.4) * 0.36;
    if (d.userData.life <= 0) { scene.remove(d); dust.splice(i, 1); }
  }
}

function startFall() {
  if (phase !== 'idle') return;
  if (targetMarker) targetMarker.visible = false;
  if (toolPivot) toolPivot.visible = false;
  // Натянутые канаты лебёдок направляют падение строго на Север (-Z) прямо на бревенчатые ложа!
  fallDir.set(0, 0, -1);
  fallAxis.set(fallDir.z, 0, -fallDir.x).normalize();
  phase = 'lean';
  phaseStart = performance.now();
  syncRadialVisuals();
  say('Шпилька трещит — валится по просеке!');
  setStatus('стоит на тонкой шпильке — наклон к просеке валки…');
}
function beginFalling() {
  phase = 'fall';
  fallStart = performance.now();
  syncRadialVisuals();
  var snapPos = new THREE.Vector3(0, BREAK_Y, 0);
  for (var i = 0; i < 14; i++) { var a = Math.random() * Math.PI * 2; spawnChip(snapPos, new THREE.Vector3(Math.cos(a), 0, Math.sin(a))); }
  for (var j = 0; j < 8; j++) spawnDust(snapPos);
  setStatus('шпилька сломалась — падение!');
}
function landTree() {
  phase = 'landed';
  phaseStart = performance.now();
  landShake = 1;
  camGoal.dist = 65; camGoal.ty = 6.0; camGoal.tx = fallDir.x * 7; camGoal.tz = fallDir.z * 7;
  showBigText('ДЕРЕВО СРУБЛЕНО!');
  setStatus('дерево повалено!');
  for (var i = 0; i < 24; i++) {
    var dist = 5 + Math.random() * 15, side = (Math.random() - 0.5) * 9;
    spawnDust(new THREE.Vector3(fallDir.x * dist - fallDir.z * side, 0.4, fallDir.z * dist + fallDir.x * side));
  }
  say('Вот теперь ты настоящий лесоруб!');
}

function resetAll() {
  phase = 'idle'; phaseStart = 0; fallStart = 0; shakeT = 0; fallShake = 0; landShake = 0;
  G.sawdustBag = 0; G.sawdustBank = 0; G.acorns = 0;
  G.hasAxe = false; G.axeDmgLv = 0; G.axeSpdLv = 0;
  G.hasSaw = false; G.sawDmgLv = 0; G.sawHeatLv = 0; G.sawCoolLv = 0;
  G.carryLv = 0; G.moveLv = 0; G.yieldLv = 0;
  G.beavers = 0; G.beaverSpdLv = 0; G.beaverYldLv = 0;
  G.activeTool = 'hands'; G.heat = 0; G.overheated = false;
  resetTreeArrays();
  treeGroup.quaternion.identity(); upperGroup.quaternion.identity(); upperGroup.position.set(0, BREAK_Y, 0);
  if (targetMarker) targetMarker.visible = false;
  camGoal.tx = 0; camGoal.ty = 3.2; camGoal.tz = 0; camGoal.dist = 17;
  chips.forEach(function (c) { c.visible = false; }); chips.length = 0;
  dust.forEach(function (d) { scene.remove(d); }); dust.length = 0;
  logs.forEach(function (l) { scene.remove(l); }); logs.length = 0;
  flyingChunks.forEach(function (fc) { scene.remove(fc); }); flyingChunks.length = 0;
  impactRings.forEach(function (ir) { scene.remove(ir); }); impactRings.length = 0;
  syncRadialVisuals(); syncBeavers(); updateActiveToolMesh(); updateHud(); renderShop();
  hideBigText();
  setStatus('сброшено — начни с голых рук!');
}

// ---------- всплывающие бейджи (ТОЛЬКО жёлуди, сдача опилок, перегрев — БЕЗ цифр урона!) ----------
function floatBadge(text, worldPos, color) {
  var v = worldPos.clone().project(camera);
  var el = document.createElement('div');
  el.className = 'floatnum';
  el.textContent = text;
  if (color) el.style.color = color;
  el.dataset.t = '0';
  el.style.left = Math.max(40, Math.min(window.innerWidth - 40, (v.x * 0.5 + 0.5) * window.innerWidth)) + 'px';
  el.style.top = Math.max(80, Math.min(window.innerHeight - 160, (-v.y * 0.5 + 0.5) * window.innerHeight)) + 'px';
  document.body.appendChild(el);
  setTimeout(function () { el.remove(); }, 800);
}

var bubbleTimer = null;
function say(text) {
  if (!elBubble || !wizard) return;
  wizardNodEnd = performance.now() + 400;
  elBubble.textContent = '🧙 ' + text;
  elBubble.style.display = 'block';
  if (bubbleTimer) clearTimeout(bubbleTimer);
  bubbleTimer = setTimeout(function () { elBubble.style.display = 'none'; }, 3600);
  placeBubble();
}
function placeBubble() {
  if (!elBubble || !wizard || elBubble.style.display === 'none') return;
  var p = wizard.position.clone(); p.y += 2.05;
  var v = p.project(camera);
  if (v.z > 1 || Math.abs(v.x) > 0.95) {
    elBubble.style.left = '50%';
    elBubble.style.top = (window.innerHeight - 150) + 'px';
  } else {
    elBubble.style.left = ((v.x * 0.5 + 0.5) * window.innerWidth) + 'px';
    elBubble.style.top = ((-v.y * 0.5 + 0.5) * window.innerHeight) + 'px';
  }
}
function showBigText(t) { elBig.textContent = t; elBig.style.opacity = '1'; setTimeout(hideBigText, 2400); }
function hideBigText() { if (elBig) elBig.style.opacity = '0'; }
function setStatus(t) { if (elStatus) elStatus.textContent = t; }

// ---------- интерфейс ----------
function bindUI() {
  ['shake', 'tilt', 'fallTime', 'chipSize'].forEach(function (id) {
    var inp = document.getElementById(id);
    if (!inp) return;
    inp.addEventListener('input', function () {
      S[id] = parseFloat(inp.value);
      var lab = document.getElementById(id + '_v');
      if (lab) lab.textContent = inp.value;
    });
  });

  elBag.addEventListener('click', sellBag);
  elSellToast.addEventListener('click', sellBag);

  elBtnAxe.addEventListener('click', function () {
    G.activeTool = G.hasAxe ? 'axe' : 'hands';
    updateActiveToolMesh(); updateHud();
    setStatus(G.hasAxe ? 'выбран Топор' : 'голые руки (купи Топор в Магазине!)');
  });
  elBtnSaw.addEventListener('click', function () {
    if (!G.hasSaw) {
      elShopDrawer.classList.add('open'); activeTab = 'saw'; syncTabs(); renderShop();
      return;
    }
    G.activeTool = 'chainsaw';
    updateActiveToolMesh(); updateHud();
    setStatus('выбрана Бензопила — следи за перегревом!');
  });
  elBtnShop.addEventListener('click', function () {
    elShopDrawer.classList.toggle('open');
    if (elShopDrawer.classList.contains('open')) renderShop();
  });
  document.getElementById('btnShopClose').addEventListener('click', function () {
    elShopDrawer.classList.remove('open');
  });

  function syncTabs() {
    document.querySelectorAll('.tabs button').forEach(function (b) {
      b.classList.toggle('active', b.getAttribute('data-tab') === activeTab);
    });
  }
  document.querySelectorAll('.tabs button').forEach(function (b) {
    b.addEventListener('click', function () {
      activeTab = b.getAttribute('data-tab');
      syncTabs(); renderShop();
    });
  });
  elShopList.addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-buy]');
    if (btn) tryBuy(btn.getAttribute('data-buy'));
  });

  document.getElementById('btnHit').addEventListener('click', function () { hit(cameraFacingHitPoint()); });
  document.getElementById('btnHold').addEventListener('click', function () {
    if (chopTimer) return;
    chopTimer = setInterval(function () { hit(cameraFacingHitPoint()); }, Math.max(80, 1000 / getActiveRate()));
    setTimeout(function () { clearInterval(chopTimer); chopTimer = null; }, 3000);
    setStatus('рубим 3 сек…');
  });
  elBtnSpeed.addEventListener('click', function () {
    G.testMult = (G.testMult === 1) ? 25 : 1;
    elBtnSpeed.textContent = 'Тест: ' + G.testMult + '×';
    elBtnSpeed.classList.toggle('hi', G.testMult > 1);
    setStatus(G.testMult > 1 ? 'быстрый тест 25× (удобно проверить все слои и эволюции!)' : 'реальный баланс 1× (сессия 20–30 мин)');
  });

  document.getElementById('btnStage').addEventListener('click', function () {
    if (phase !== 'idle') return;
    var p = cameraFacingHitPoint();
    lastHitDir.set(p.x, 0, p.z).normalize();
    for (var k = 0; k < 18; k++) {
      var idx = findBestSectorForPoint(p.x, p.z);
      if (idx < 0) { startFall(); return; }
      var need = G.sectorHp[idx] + 1;
      var savedMult = G.testMult; G.testMult = 1;
      applyHiddenDamage(need, new THREE.Vector3(sectorCenters[idx].x, BREAK_Y, sectorCenters[idx].z), false);
      G.testMult = savedMult;
    }
  });
  document.getElementById('btnFall').addEventListener('click', function () {
    if (phase !== 'idle') return;
    for (var s = 0; s < NUM_SECTORS; s++) { G.sectorLayers[s] = NUM_LAYERS; G.sectorHp[s] = 0; }
    G.notchesBroken = TOTAL_CHUNKS; G.ringsCleared = NUM_LAYERS;
    syncRadialVisuals(); startFall();
  });
  document.getElementById('btnReset').addEventListener('click', resetAll);
  document.getElementById('btnTestBoost').addEventListener('click', function () {
    G.sawdustBank += 15000; G.acorns += 180;
    updateHud(); renderShop();
    setStatus('+15K опилок и +180 жёлудей для быстрого теста!');
  });
  document.getElementById('btnSay').addEventListener('click', function () { say(PHRASES[phraseIdx++ % PHRASES.length]); });
  document.getElementById('btnSlow').addEventListener('click', function () {
    S.slowmo = !S.slowmo;
    document.getElementById('btnSlow').classList.toggle('hi', S.slowmo);
  });
  document.getElementById('btnPanel').addEventListener('click', function () {
    document.getElementById('panel').classList.toggle('open');
  });
  function applyNightMode(on) {
    nightMode = !!on;
    var btnN = document.getElementById('btnNight');
    if (btnN) {
      btnN.textContent = nightMode ? '☀️ День' : '🌙 Ночь';
      btnN.classList.toggle('hi', nightMode);
    }
    if (scene) {
      scene.background.setHex(nightMode ? 0x0b1222 : 0x162026);
      if (scene.fog) scene.fog.color.setHex(nightMode ? 0x0b1222 : 0x162026);
    }
    if (hemiLight) {
      hemiLight.color.setHex(nightMode ? 0x4a66a8 : 0xc8e0ff);
      hemiLight.groundColor.setHex(nightMode ? 0x141d2e : 0x44583c);
      hemiLight.intensity = nightMode ? 0.32 : 1.2;
    }
    if (sunLight) {
      sunLight.color.setHex(nightMode ? 0x7a9ad6 : 0xfff2d8);
      sunLight.intensity = nightMode ? 0.28 : 0.9;
    }
    if (fillLight) fillLight.intensity = nightMode ? 0.14 : 0.35;
    for (var li = 0; li < deckLights.length; li++) {
      deckLights[li].intensity = nightMode ? 1.85 : 0.12;
    }
  }
  window.__setNight = applyNightMode;

  var btnFirst = document.getElementById('camFirst');
  if (btnFirst) {
    btnFirst.addEventListener('click', function () {
      firstPersonMode = !firstPersonMode;
      btnFirst.classList.toggle('hi', firstPersonMode);
      btnFirst.textContent = firstPersonMode ? '🌲 Обзор' : '👁 1-е лицо';
      if (firstPersonMode) {
        // Стоим на помосте (Y=0.98м), глаза на Y=2.35м, смотрим прямо в V-сруб (Y=1.78м) — видны и бобры, и фонари!
        setView(0, 1.85, 0, 5.55, camYaw, 0.14, true);
        setStatus('1-е лицо на помосте (Y=0.98м) — крути палец вокруг ствола и руби!');
      } else {
        setView(0, 2.4, 0, 14.5, camYaw, 0.18, true);
        setStatus('готово — руби 360° (HP скрыто, смотри по выемкам!)');
      }
    });
  }
  var btnNight = document.getElementById('btnNight');
  if (btnNight) {
    btnNight.addEventListener('click', function () { applyNightMode(!nightMode); });
  }
  var btnChars = document.getElementById('camChars');
  if (btnChars) {
    btnChars.addEventListener('click', function () {
      firstPersonMode = false;
      if (btnFirst) { btnFirst.classList.remove('hi'); btnFirst.textContent = '👁 1-е лицо'; }
      setView(-9.6, 0.55, 1.2, 4.3, 1.05, 0.15, true);
    });
  }
  document.getElementById('camBeaver').addEventListener('click', function () {
    firstPersonMode = false;
    if (btnFirst) { btnFirst.classList.remove('hi'); btnFirst.textContent = '👁 1-е лицо'; }
    if (G.beavers === 1) {
      setView(-1.05, 1.42, 3.02, 3.0, -0.35, 0.14, true);
    } else {
      setView(0, 1.52, 2.95, 5.9, 0.04, 0.20, true);
    }
    if (G.beavers === 0) setStatus('Купи Бобра #1 в Магазине за 15 🌰 — он поселится на помосте!');
    else setStatus('милые бобры (' + G.beavers + '/2) грызут прямо с помоста!');
  });
}

// ---------- камера и ввод ----------
function setView(tx, ty, tz, dist, yaw, pitch, snap) {
  camGoal.tx = tx; camGoal.ty = ty; camGoal.tz = tz; camGoal.dist = dist; camGoal.yaw = yaw; camGoal.pitch = pitch;
  if (snap) { camTarget.set(tx, ty, tz); camDist = dist; camYaw = yaw; camPitch = pitch; }
}
function raycastVisibleTree(raycaster, clientX, clientY) {
  var ndc = new THREE.Vector2((clientX / window.innerWidth) * 2 - 1, -(clientY / window.innerHeight) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  var rawHits = raycaster.intersectObjects(treeGroup.children, true);
  for (var i = 0; i < rawHits.length; i++) if (isObjectTrulyVisible(rawHits[i].object)) return rawHits[i];
  return null;
}
function placeTargetMarker(point) {
  if (!targetMarker) return;
  var dir = new THREE.Vector3(point.x, 0, point.z);
  if (dir.lengthSq() < 0.001) dir.set(0, 0, 1);
  dir.normalize();
  targetMarker.position.set(point.x + dir.x * 0.08, Math.max(1.3, Math.min(2.3, point.y)), point.z + dir.z * 0.08);
  targetMarker.lookAt(targetMarker.position.clone().add(dir));
  targetMarker.material.color.setHex(G.activeTool === 'chainsaw' ? (G.overheated ? 0xeb483e : 0xffa648) : 0x86e0a8);
  targetMarker.visible = true;
}

function bindPointer() {
  var raycaster = new THREE.Raycaster();
  canvas.addEventListener('pointerdown', function (e) {
    pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    var count = Object.keys(pointers).length;
    if (count === 2) { pinchStart = pinchDist(); pinchDist0 = camDist; chopMode = false; stopChop(); return; }
    if (count > 2) return;
    var firstHit = raycastVisibleTree(raycaster, e.clientX, e.clientY);
    if (firstHit && phase === 'idle') {
      chopMode = true; chopPoint.copy(firstHit.point); placeTargetMarker(chopPoint);
      hit(chopPoint); startChop();
    } else { chopMode = false; }
    try { canvas.setPointerCapture(e.pointerId); } catch (err) {}
  });
  canvas.addEventListener('pointermove', function (e) {
    var p = pointers[e.pointerId]; if (!p) return;
    var dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
    if (Object.keys(pointers).length === 2) {
      var d = pinchDist();
      if (pinchStart > 0) camDist = Math.max(3.5, Math.min(120, pinchDist0 * (pinchStart / d)));
      camGoal.dist = camDist; updateCamera(); return;
    }
    if (chopMode && phase === 'idle') {
      var movedHit = raycastVisibleTree(raycaster, e.clientX, e.clientY);
      if (movedHit) { chopPoint.copy(movedHit.point); placeTargetMarker(chopPoint); }
      return;
    }
    camGoal.yaw += dx * 0.006;
    camGoal.pitch = Math.max(-0.15, Math.min(1.05, camGoal.pitch + dy * 0.004));
    camYaw = camGoal.yaw; camPitch = camGoal.pitch; updateCamera();
  });
  function endPointer(e) { delete pointers[e.pointerId]; if (Object.keys(pointers).length === 0) stopChop(); }
  canvas.addEventListener('pointerup', endPointer);
  canvas.addEventListener('pointercancel', endPointer);
  canvas.addEventListener('pointerleave', endPointer);
  canvas.addEventListener('wheel', function (e) {
    e.preventDefault(); camGoal.dist = Math.max(3.5, Math.min(120, camGoal.dist + e.deltaY * 0.025));
    camDist = camGoal.dist; updateCamera();
  }, { passive: false });
  function pinchDist() {
    var k = Object.keys(pointers); if (k.length < 2) return 0;
    return Math.hypot(pointers[k[0]].x - pointers[k[1]].x, pointers[k[0]].y - pointers[k[1]].y);
  }
}
function startChop() {
  if (chopTimer) return;
  chopTimer = setInterval(function () { hit(chopPoint); }, Math.max(80, 1000 / getActiveRate()));
}
function stopChop() {
  if (chopTimer) { clearInterval(chopTimer); chopTimer = null; }
  chopMode = false;
  if (targetMarker) targetMarker.visible = false;
}
function updateCamera() {
  var x = Math.sin(camYaw) * Math.cos(camPitch) * camDist;
  var z = Math.cos(camYaw) * Math.cos(camPitch) * camDist;
  var y = camTarget.y + Math.sin(camPitch) * camDist;
  camera.position.set(camTarget.x + x, Math.max(0.7, y), camTarget.z + z);
  camera.lookAt(camTarget);
}

// ---------- основной цикл (остывание пилы + пассивные бобры + анимации) ----------
var beaverPhase = 0;

function animate() {
  requestAnimationFrame(animate);
  var raw = clock.getDelta();
  var dt = S.slowmo ? Math.min(raw, 0.05) * 0.25 : Math.min(raw, 0.05);
  var nowMs = performance.now();

  // 1. Пассивное остывание бензопилы (идёт даже когда в руках Топор!)
  if (G.heat > 0 && (nowMs - G.lastSawAt) > 260) {
    var mult = G.overheated ? 1.0 : CFG.saw.nonOverheatBonus;
    G.heat = Math.max(0, G.heat - CFG.saw.cool[G.sawCoolLv] * mult * dt);
    if (G.heat <= 0 && G.overheated) {
      G.overheated = false;
      setStatus('❄️ Бензопила остыла — можно снова пилить!');
    }
    updateHud();
  }

  // 2. Пассивная работа бобров (0..2): грызут свою сторону + кладут опилки СРАЗУ в банк!
  if (phase === 'idle' && G.beavers > 0) {
    G.beaverAccum += CFG.beaver.rate[G.beaverSpdLv] * dt;
    var bites = Math.floor(G.beaverAccum);
    if (bites >= 1) {
      G.beaverAccum -= bites;
      var bDmg = CFG.beaver.dmg[G.beaverSpdLv] * bites;
      var bYld = CFG.beaver.yld[G.beaverYldLv] * bites * G.testMult;
      for (var bi = 0; bi < G.beavers; bi++) {
        G.sawdustBank += bYld;
        var bn = beaverNodes[bi];
        var bPos = bn ? new THREE.Vector3(bn.position.x * 0.72, BREAK_Y, bn.position.z * 0.72) : new THREE.Vector3(0, BREAK_Y, 2.2);
        spawnChip(bPos, new THREE.Vector3(bPos.x, 0, bPos.z).normalize());
        applyHiddenDamage(bDmg, bPos, true);
      }
      if (elShopDrawer.classList.contains('open')) renderShop();
    }
  }

  // 3. Анимация замаха 3D инструмента (с коротким hit-stop на надломе для ощущения веса!)
  var inHitStop = nowMs < hitStopUntil;
  var animDt = inHitStop ? dt * 0.12 : dt;
  if (toolPivot && toolPivot.visible) {
    toolSwingT = Math.max(0, toolSwingT - animDt * (G.activeTool === 'chainsaw' ? 8.5 : 5.8));
    if (G.activeTool === 'chainsaw') {
      toolPivot.rotation.z = Math.sin(nowMs * 0.065) * (0.04 + toolSwingT * 0.11);
    } else {
      // Резкий удар в ствол + упругий отскок
      var swing = Math.sin(Math.pow(toolSwingT, 0.7) * Math.PI) * 1.05;
      toolPivot.rotation.x = -swing;
    }
  }

  // Восстанавливаем вспышку удара на куске древесины
  for (var fi = flashTimers.length - 1; fi >= 0; fi--) {
    if (nowMs >= flashTimers[fi].end) {
      flashTimers[fi].mat.emissive.setHex(flashTimers[fi].origHex);
      flashTimers.splice(fi, 1);
    }
  }

  // Ударные кольца в точке контакта
  for (var ri = impactRings.length - 1; ri >= 0; ri--) {
    var rMesh = impactRings[ri];
    rMesh.userData.life -= dt;
    var rk = 1 - clamp01(rMesh.userData.life / rMesh.userData.maxLife);
    rMesh.scale.setScalar(1 + rk * (rMesh.userData.maxScale - 1));
    rMesh.material.opacity = (1 - rk) * 0.85;
    if (rMesh.userData.life <= 0) {
      scene.remove(rMesh);
      rMesh.geometry.dispose();
      rMesh.material.dispose();
      impactRings.splice(ri, 1);
    }
  }

  // Вылетающие кувыркающиеся куски отколотой коры/древесины с отскоком от земли
  for (var ci = flyingChunks.length - 1; ci >= 0; ci--) {
    var fc = flyingChunks[ci];
    fc.userData.life -= animDt;
    fc.userData.v.y -= 16.5 * animDt;
    fc.position.addScaledVector(fc.userData.v, animDt);
    if (fc.position.y < 0.22) {
      fc.position.y = 0.22;
      fc.userData.v.y = Math.abs(fc.userData.v.y) * 0.32;
      fc.userData.v.x *= 0.62;
      fc.userData.v.z *= 0.62;
    }
    fc.rotation.x += fc.userData.spin.x * animDt;
    fc.rotation.y += fc.userData.spin.y * animDt;
    fc.rotation.z += fc.userData.spin.z * animDt;
    if (fc.userData.life < 0.32) {
      fc.scale.setScalar(Math.max(0.01, (fc.userData.life / 0.32) * 0.88));
    }
    if (fc.userData.life <= 0) {
      scene.remove(fc);
      flyingChunks.splice(ci, 1);
    }
  }

  // 4. Камера
  var k0 = 1 - Math.pow(0.0015, dt);
  camDist = lerp(camDist, camGoal.dist, k0);
  camYaw = lerp(camYaw, camGoal.yaw, k0);
  camPitch = lerp(camPitch, camGoal.pitch, k0);
  camTarget.x = lerp(camTarget.x, camGoal.tx, k0);
  camTarget.y = lerp(camTarget.y, camGoal.ty, k0);
  camTarget.z = lerp(camTarget.z, camGoal.tz, k0);

  if (targetMarker && targetMarker.visible) {
    targetMarker.scale.setScalar(1 + 0.16 * Math.sin(nowMs * 0.012));
  }
  shakeT = Math.max(0, shakeT - dt * 4.8);

  var slowK = S.slowmo ? 4 : 1;
  if (phase === 'lean') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var kl = clamp01((nowMs - phaseStart) / (S.leanTime * 1000 * slowK));
    upperGroup.quaternion.setFromAxisAngle(fallAxis, easeInQuad(kl) * 4.5 * Math.PI / 180);
    upperGroup.position.set((Math.random() - 0.5) * 0.06 * kl, BREAK_Y, (Math.random() - 0.5) * 0.06 * kl);
    fallShake = 0.14 * kl; landShake = 0;
    if (kl >= 1) beginFalling();
  } else if (phase === 'fall') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var kf = clamp01((nowMs - fallStart) / (S.fallTime * 1000 * slowK));
    var easeHeavy = Math.pow(kf, 2.35);
    upperGroup.quaternion.setFromAxisAngle(fallAxis, (4.5 + 85.5 * easeHeavy) * Math.PI / 180);
    upperGroup.position.set(fallDir.x * 3.1 * easeHeavy, lerp(BREAK_Y, 2.20, easeHeavy), fallDir.z * 3.1 * easeHeavy);
    fallShake = 0.16 + 0.36 * Math.pow(kf, 1.7); landShake = 0;
    if (kf >= 1) landTree();
  } else if (phase === 'landed') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var ku = clamp01(((nowMs - phaseStart) / 1000) / (0.55 * slowK));
    upperGroup.quaternion.setFromAxisAngle(fallAxis, (90 - Math.sin(ku * Math.PI) * 2.0) * Math.PI / 180);
    fallShake = 0; shakeT = 0; landShake = ku < 1 ? Math.pow(1 - ku, 2) : 0;
  } else {
    fallShake = 0; landShake = 0;
    var wobble = Math.sin(nowMs * 0.028) * shakeT * 0.68;
    var tiltDeg = G.ringsCleared >= 4 ? Math.min((G.ringsCleared - 3) * 1.1, S.tilt) : 0;
    var idleAxis = new THREE.Vector3(-1, 0, 0); // Плавный крен строго в сторону Северной просеки (-Z)!
    treeGroup.quaternion.setFromAxisAngle(idleAxis, (tiltDeg + wobble) * Math.PI / 180);
    upperGroup.quaternion.identity();
    upperGroup.position.set(0, BREAK_Y, 0);
  }

  // Анимация обоих бобров
  beaverPhase += dt;
  for (var bIdx = 0; bIdx < 2; bIdx++) {
    var bn2 = beaverNodes[bIdx];
    if (!bn2 || !bn2.visible) continue;
    var pm = beaverPartMaps[bIdx];
    var wBody = (beaverPhase + bIdx * 0.45) * Math.PI * 2 / S.bobPeriod;
    bn2.rotation.x = Math.sin(wBody) * 0.08;
    if (pm.beaver_head) pm.beaver_head.rotation.x = Math.sin(wBody * 2.2) * 0.18;
    if (pm.beaver_arm_l) pm.beaver_arm_l.rotation.x = Math.sin(wBody * 2.8) * 0.25;
    if (pm.beaver_arm_r) pm.beaver_arm_r.rotation.x = Math.sin(wBody * 2.8 + Math.PI) * 0.25;
    if (pm.beaver_tail) {
      var tc = ((beaverPhase + bIdx * 1.1) % 3.0) / 3.0;
      pm.beaver_tail.rotation.x = -(tc < 0.14 ? Math.sin((tc / 0.14) * Math.PI) : 0) * 0.14;
    }
  }

  if (wizard) {
    if (wizardParts.wizard_head) {
      var nod = nowMs < wizardNodEnd ? Math.sin(((wizardNodEnd - nowMs) / 400) * Math.PI) * 0.14 : 0;
      wizardParts.wizard_head.rotation.x = nod;
      wizardParts.wizard_head.rotation.y = Math.sin(nowMs * 0.0009) * 0.16;
    }
    if (wizardParts.wizard_body) {
      var breath = 1 + Math.sin(nowMs * 0.0021) * 0.008;
      wizardParts.wizard_body.scale.set(breath, 1, breath);
    }
  }

  updateChips(animDt);
  updateDust(dt);
  updateCamera();

  var shakeAmp = (shakeT * 0.24 + fallShake * 0.42 + landShake * 0.65) * S.shake;
  if (shakeAmp > 0.001) {
    camera.position.x += (Math.random() - 0.5) * shakeAmp;
    camera.position.y += (Math.random() - 0.5) * shakeAmp;
    camera.position.z += (Math.random() - 0.5) * shakeAmp;
  }

  placeBubble();
  if (elHud) elHud.textContent = 'FPS ' + Math.round(1 / Math.max(raw, 0.0001)) + ' · v2.5';

  var nums = document.getElementsByClassName('floatnum');
  for (var ni = 0; ni < nums.length; ni++) {
    var el = nums[ni];
    var t = parseFloat(el.dataset.t || '0') + raw;
    el.dataset.t = t;
    el.style.transform = 'translate(-50%,' + (-72 * t) + 'px)';
    el.style.opacity = String(Math.max(0, 1 - t / 0.72));
  }

  renderer.render(scene, camera);
}

window.addEventListener('resize', function () {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight, false);
});

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
else init();

})();
