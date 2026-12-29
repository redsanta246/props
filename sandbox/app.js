/* Песочница анимаций v3 — круговая рубка 360° (The Forest) + тонкая шпилька + трекинг места удара.
   Всё внутри одного файла: three.js, модели, код. Интернет не нужен. */
(function () {
'use strict';

var ASSETS = window.__ASSETS || {};

// ---------- настройки ----------
var S = {
  shake: 1.0,
  tilt: 4.0,
  fallTime: 4.2,
  leanTime: 1.4,
  bobPeriod: 1.2,
  rate: 2.4,
  chipSize: 1.0,
  chipCount: 4,
  hitDamage: 0.007,
  slowmo: false
};
window.__S = S;

// ---------- утилиты ----------
function easeInQuad(k) { return k * k; }
function clamp01(x) { return Math.max(0, Math.min(1, x)); }
function lerp(a, b, k) { return a + (b - a) * k; }

var RGBA = {
  bark: [0x4A3524, 0x5B4430, 0x3A2A1C],
  cut: [0xC9A978, 0xB99A6A, 0xD8BC90]
};
function pick(arr) { return arr[Math.floor(Math.random() * arr.length)]; }

// ---------- ассеты ----------
function b64ToBytes(b64) {
  var bin = atob(b64);
  var out = new Uint8Array(bin.length);
  for (var i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}
function gunzip(bytes) {
  if (typeof DecompressionStream === 'undefined') {
    return Promise.reject(new Error('браузер не умеет DecompressionStream'));
  }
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
var BREAK_Y = 1.75;      // центр зоны рубки (1.30..2.20 м) и пивот падения
var CHOP_TOP_Y = 2.20;   // нижняя граница trunk_upper_tall
var NUM_SECTORS = 24;    // 24 сектора × 15° (~0.58 м ширины!) по кругу
var NUM_LAYERS = 6;      // 6 мелких слоёв глубины до тонкой шпильки
var TOTAL_CHUNKS = NUM_SECTORS * NUM_LAYERS;

// ---------- состояние ----------
var renderer, scene, camera, clock, canvas;
var treeGroup, upperGroup, upperParts = [], trunkVariants = {};
var trunkStumpBase = null, trunkChopRing = null, trunkUpperTall = null;
var spindleNode = null;
var sectorNodes = [];    // [s][l] -> THREE.Object3D
var sectorCenters = [];  // [s] -> { x, z }
var sectorProgress = []; // [s] -> float 0..NUM_LAYERS
var lastHitDir = new THREE.Vector3(0, 0, 1); // направление стороны последнего удара
var fallDir = new THREE.Vector3(1, 0, 0);    // куда падает ствол
var fallAxis = new THREE.Vector3(0, 0, -1);  // ось вращения (up × fallDir)
var targetMarker = null;

var beaver = null, beaverParts = {}, wizard = null, wizardParts = {}, stumpSeat = null;
var wizardNodEnd = 0;
var chips = [], chipPool = [], dust = [], logs = [];
var damage = 0, removedChunks = 0;
var phase = 'idle';
var phaseStart = 0, fallStart = 0, shakeT = 0, fallShake = 0, landShake = 0;
var chopTimer = null, chopPoint = new THREE.Vector3(0, BREAK_Y, 2.35);
var chopMode = false, lastHit = 0;
var camTarget = new THREE.Vector3(0, 7.5, 0);
var camDist = 38, camYaw = 0.42, camPitch = 0.14;
var camGoal = { dist: 38, yaw: 0.42, pitch: 0.14, tx: 0, ty: 7.5, tz: 0 };
var pointers = {}, pinchStart = 0, pinchDist0 = 0;
var elHud, elStage, elBig, elBubble, elLog, elStatus;

var PHRASES = [
  'Дерево само не упадёт. Руби по кругу!',
  'Хм. Неплохо — кора уже летит.',
  'Обойди ствол с другой стороны!',
  'Бобры грызут свою сторону, пока ты отдыхаешь.',
  'Почти до шпильки дорубил!',
  'Руби ровнее, а то щепки в бороду.',
  'Вот теперь ты настоящий лесоруб.'
];
var phraseIdx = 0;

for (var si = 0; si < NUM_SECTORS; si++) {
  var row = [];
  for (var li = 0; li < NUM_LAYERS; li++) row.push(null);
  sectorNodes.push(row);
  sectorCenters.push({ x: 0, z: 1 });
  sectorProgress.push(0);
}

// ---------- отладочный API (для автотестов и инспекции) ----------
window.__dbg = function () {
  var bb = new THREE.Box3();
  var out = {
    phase: phase,
    damage: Number(damage.toFixed(3)),
    removedChunks: removedChunks,
    totalChunks: TOTAL_CHUNKS,
    shakeT: Number(shakeT.toFixed(4)),
    fallShake: Number(fallShake.toFixed(4)),
    landShake: Number(landShake.toFixed(4)),
    spindleVisible: spindleNode ? spindleNode.visible : null,
    sectorProgress: sectorProgress.map(function (v) { return Number(v.toFixed(2)); }),
    stumpBox: stumpSeat ? (function () {
      bb.setFromObject(stumpSeat);
      return {
        minY: Number(bb.min.y.toFixed(3)), maxY: Number(bb.max.y.toFixed(3)),
        cx: Number(((bb.min.x + bb.max.x) * 0.5).toFixed(3)),
        cz: Number(((bb.min.z + bb.max.z) * 0.5).toFixed(3))
      };
    })() : null,
    wizardBox: wizard ? (function () {
      bb.setFromObject(wizard);
      return {
        minY: Number(bb.min.y.toFixed(3)), maxY: Number(bb.max.y.toFixed(3)),
        cx: Number(((bb.min.x + bb.max.x) * 0.5).toFixed(3)),
        cz: Number(((bb.min.z + bb.max.z) * 0.5).toFixed(3))
      };
    })() : null
  };
  return out;
};
window.__setView = function (tx, ty, tz, dist, yaw, pitch) {
  setView(tx, ty, tz, dist, yaw, pitch, true);
  updateCamera();
};
window.__hitAt = function (x, y, z, times) {
  var n = times || 1;
  var p = new THREE.Vector3(x, y, z);
  for (var i = 0; i < n; i++) {
    lastHit = 0;
    hit(p);
  }
};
window.__carveToSpindle = function () {
  for (var s = 0; s < NUM_SECTORS; s++) sectorProgress[s] = NUM_LAYERS;
  syncRadialVisuals();
  updateStageInfo();
};
window.__triggerFall = function () {
  for (var s = 0; s < NUM_SECTORS; s++) sectorProgress[s] = NUM_LAYERS;
  syncRadialVisuals();
  updateStageInfo();
  startFall();
};

// ---------- инициализация ----------
function init() {
  canvas = document.getElementById('c3d');
  renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x141a20);
  scene.fog = new THREE.Fog(0x141a20, 75, 195);

  camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 600);
  clock = new THREE.Clock();

  scene.add(new THREE.HemisphereLight(0xbcd8ff, 0x44563a, 1.15));
  var sun = new THREE.DirectionalLight(0xfff2d8, 0.85);
  sun.position.set(24, 38, 18);
  scene.add(sun);
  var fill = new THREE.DirectionalLight(0x6a8ab0, 0.35);
  fill.position.set(-20, 14, -16);
  scene.add(fill);

  var ground = new THREE.Mesh(
    new THREE.CircleGeometry(95, 48),
    new THREE.MeshStandardMaterial({ color: 0x4b6b3c, roughness: 1 })
  );
  ground.rotation.x = -Math.PI / 2;
  scene.add(ground);

  var grid = new THREE.GridHelper(120, 60, 0x2c3a2c, 0x243024);
  grid.position.y = 0.02;
  grid.material.transparent = true;
  grid.material.opacity = 0.22;
  scene.add(grid);

  treeGroup = new THREE.Group();
  scene.add(treeGroup);
  upperGroup = new THREE.Group();
  upperGroup.position.set(0, BREAK_Y, 0);
  treeGroup.add(upperGroup);

  // Кольцо-индикатор точки удара на коре
  var ringGeo = new THREE.RingGeometry(0.28, 0.42, 24);
  var ringMat = new THREE.MeshBasicMaterial({
    color: 0x86e0a8, side: THREE.DoubleSide, transparent: true, opacity: 0.78, depthTest: false
  });
  targetMarker = new THREE.Mesh(ringGeo, ringMat);
  targetMarker.visible = false;
  scene.add(targetMarker);

  elHud = document.getElementById('hud');
  elStage = document.getElementById('stageInfo');
  elBig = document.getElementById('bigtext');
  elBubble = document.getElementById('bubble');
  elLog = document.getElementById('log');
  elStatus = document.getElementById('status');

  bindUI();
  bindPointer();
  updateCamera();

  loadAll().then(function () {
    setStatus('готово — руби ствол с любой стороны 360°!');
  }).catch(function (e) {
    if (elLog) elLog.textContent = 'Ошибка загрузки: ' + e.message;
    setStatus('ошибка загрузки');
  });

  animate();
}

function loadAll() {
  var keys = [
    'trunk_stump_base', 'trunk_chop_ring', 'trunk_upper_tall',
    'trunk_mid', 'trunk_top', 'canopy_cluster', 'chip_debris',
    'wizard_sit', 'beaver_01', 'stump_seat', 'campfire'
  ];
  var names = [
    'пень и корни', 'кольцо рубки 360°', 'верх основания',
    'секция ствола', 'верхушка', 'крона', 'щепка',
    'гном (5 узлов)', 'бобёр (5 узлов)', 'колода', 'костёр'
  ];
  var seq = Promise.resolve(), done = 0;
  keys.forEach(function (k, i) {
    seq = seq.then(function () {
      setStatus('загрузка: ' + names[i] + ' (' + (done + 1) + '/' + keys.length + ')');
      return loadGLB(k).then(function (obj) { trunkVariants[k] = obj; done++; });
    });
  });
  return seq.then(buildScene);
}

function buildScene() {
  // 1) Нижний пень с 8 тёмно-корыми корнями (0..1.25 м) — всегда стоит в земле
  trunkStumpBase = trunkVariants['trunk_stump_base'];
  trunkStumpBase.visible = true;
  treeGroup.add(trunkStumpBase);

  // 2) Кольцо круговой рубки 360° (1.25..2.35 м): 48 выбиваемых кусков + тонкая шпилька в центре
  trunkChopRing = trunkVariants['trunk_chop_ring'];
  trunkChopRing.visible = true;
  trunkChopRing.traverse(function (o) {
    if (!o.name) return;
    if (o.name === 'trunk_spindle') {
      spindleNode = o;
      return;
    }
    var m = /^sec_(\d+)_(\d+)$/.exec(o.name);
    if (m) {
      var s = parseInt(m[1], 10);
      var l = parseInt(m[2], 10);
      if (s >= 0 && s < NUM_SECTORS && l >= 0 && l < NUM_LAYERS) {
        sectorNodes[s][l] = o;
        if (l === 0) {
          sectorCenters[s] = { x: o.position.x, z: o.position.z };
        }
      }
    }
  });
  treeGroup.add(trunkChopRing);

  // 3) Падающая верхняя сборка (Y = 2.35..23 м + 4 кроны), вращается вокруг BREAK_Y = 1.80 м
  trunkUpperTall = trunkVariants['trunk_upper_tall'];
  trunkUpperTall.position.set(0, CHOP_TOP_Y - BREAK_Y, 0);
  trunkUpperTall.visible = true;
  upperGroup.add(trunkUpperTall);

  addUpper(trunkVariants['trunk_mid'], 0, 8, 0, 0, 1);
  addUpper(trunkVariants['trunk_top'], 0, 16, 0, 0, 1);

  var canopy = [
    [2.5, 19.0, 1.5, 0, 1.0],
    [-2.8, 20.0, 0.5, 40, 0.95],
    [0.5, 21.5, -2.5, 110, 1.05],
    [-0.5, 22.0, 2.0, 200, 0.9]
  ];
  canopy.forEach(function (p) {
    addUpper(trunkVariants['canopy_cluster'].clone(true), p[0], p[1], p[2], p[3], p[4]);
  });

  // 4) Колода-стул (ровно scale 1.0, высота 0.45 м) и сидящий гном (сиденье 0.44 м, посох на земле Y=0)
  var stump = trunkVariants['stump_seat'];
  stumpSeat = stump;
  stump.position.set(-9.6, 0, 1.2);
  stump.rotation.y = 0.5;
  scene.add(stump);

  wizard = trunkVariants['wizard_sit'];
  wizard.position.set(-9.6, 0, 1.2);
  wizard.rotation.y = faceTo(wizard.position, new THREE.Vector3(0, 0, 0));
  wizard.traverse(function (o) {
    if (o.name && o.name.indexOf('wizard_') === 0) wizardParts[o.name] = o;
  });
  scene.add(wizard);

  beaver = trunkVariants['beaver_01'];
  beaver.position.set(-8.9, 0, -1.6);
  beaver.rotation.y = faceTo(beaver.position, new THREE.Vector3(0, 0, 0));
  beaver.traverse(function (o) {
    if (o.name && o.name.indexOf('beaver_') === 0) beaverParts[o.name] = o;
  });
  scene.add(beaver);

  var fire = trunkVariants['campfire'];
  fire.position.set(-12.5, 0, 5.5);
  scene.add(fire);

  // 5) Пул реальных 3D-щепок chip_debris (до 48 шт.)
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
  updateStageInfo();
}

function addUpper(obj, x, y, z, rotYDeg, scale) {
  obj.position.set(x, y - BREAK_Y, z);
  obj.rotation.y = rotYDeg * Math.PI / 180;
  if (scale !== 1) obj.scale.setScalar(scale);
  upperGroup.add(obj);
  upperParts.push(obj);
}

function faceTo(from, to) {
  return Math.atan2(-(to.x - from.x), -(to.z - from.z));
}

function isObjectTrulyVisible(obj) {
  var cur = obj;
  while (cur) {
    if (!cur.visible) return false;
    cur = cur.parent;
  }
  return true;
}

// ---------- поиск сектора по координатам удара (360°) ----------
function cameraFacingHitPoint() {
  // Точка на стороне ствола, обращённой к текущей камере
  var dx = Math.sin(camYaw);
  var dz = Math.cos(camYaw);
  return new THREE.Vector3(dx * 2.32, BREAK_Y, dz * 2.32);
}

function findBestSectorForPoint(px, pz) {
  var best = -1;
  var bestDist = Infinity;
  for (var s = 0; s < NUM_SECTORS; s++) {
    if (sectorProgress[s] >= NUM_LAYERS - 1e-4) continue;
    var c = sectorCenters[s];
    var dx = px - c.x;
    var dz = pz - c.z;
    var d2 = dx * dx + dz * dz;
    if (d2 < bestDist) {
      bestDist = d2;
      best = s;
    }
  }
  return best;
}

function syncRadialVisuals() {
  var removed = 0;
  var totalProg = 0;
  for (var s = 0; s < NUM_SECTORS; s++) {
    var prog = Math.max(0, Math.min(NUM_LAYERS, sectorProgress[s]));
    sectorProgress[s] = prog;
    totalProg += prog;
    var layersGone = Math.floor(prog + 1e-5);
    removed += layersGone;
    for (var l = 0; l < NUM_LAYERS; l++) {
      var node = sectorNodes[s][l];
      if (node) node.visible = (l >= layersGone);
    }
  }
  removedChunks = removed;
  damage = clamp01(totalProg / TOTAL_CHUNKS);
  if (spindleNode) {
    spindleNode.visible = (phase !== 'fall' && phase !== 'landed');
  }
}

function placeTargetMarker(point) {
  if (!targetMarker) return;
  var dir = new THREE.Vector3(point.x, 0, point.z);
  if (dir.lengthSq() < 0.001) dir.set(0, 0, 1);
  dir.normalize();
  var clampedY = Math.max(1.30, Math.min(2.30, point.y));
  targetMarker.position.set(point.x + dir.x * 0.08, clampedY, point.z + dir.z * 0.08);
  targetMarker.lookAt(targetMarker.position.clone().add(dir));
  targetMarker.visible = true;
}

// ---------- удары ----------
function hit(point) {
  if (phase !== 'idle') return;
  var now = performance.now();
  if (now - lastHit < 45) return;
  lastHit = now;

  var p = point ? point.clone() : cameraFacingHitPoint();
  chopPoint.copy(p);

  var flat = new THREE.Vector3(p.x, 0, p.z);
  if (flat.lengthSq() > 0.001) {
    lastHitDir.copy(flat.normalize());
  }

  var s = findBestSectorForPoint(p.x, p.z);
  if (s < 0) {
    startFall();
    return;
  }

  var prevLayers = Math.floor(sectorProgress[s] + 1e-5);
  var step = Math.max(0.20, S.hitDamage * TOTAL_CHUNKS);
  sectorProgress[s] = Math.min(NUM_LAYERS, sectorProgress[s] + step);
  var newLayers = Math.floor(sectorProgress[s] + 1e-5);

  syncRadialVisuals();
  shakeT = Math.min(1, shakeT + (newLayers > prevLayers ? 0.75 : 0.42));

  // Щепки летят от точки удара наружу по нормали этой стороны ствола
  var outDir = lastHitDir.clone();
  for (var i = 0; i < S.chipCount; i++) spawnChip(p, outDir);

  if (newLayers > prevLayers) {
    // Выбит очередной кусок древесины — крупный выброс щепок и пыли!
    for (var j = 0; j < 7; j++) spawnChip(p, outDir);
    for (var d = 0; d < 3; d++) spawnDust(p);
    var layerLabel = newLayers === 1 ? 'кора!' : (newLayers === NUM_LAYERS ? 'до шпильки!' : 'глубже!');
    floatNumber(layerLabel, p);
    setStatus('сектор ' + (s + 1) + '/' + NUM_SECTORS + ' · слой ' + newLayers + '/' + NUM_LAYERS);
  } else {
    floatNumber('+' + Math.round(1 + damage * 35), p);
  }

  updateStageInfo();

  if (removedChunks >= TOTAL_CHUNKS) {
    startFall();
  }
}

function spawnChip(p, radialDir) {
  var m = null;
  for (var i = 0; i < chipPool.length; i++) { if (!chipPool[i].visible) { m = chipPool[i]; break; } }
  if (!m) m = chipPool[0];
  m.visible = true;
  m.position.copy(p).add(new THREE.Vector3(
    (Math.random() - 0.5) * 0.42, (Math.random() - 0.5) * 0.42, (Math.random() - 0.5) * 0.42));
  m.scale.setScalar(S.chipSize * (0.7 + Math.random() * 0.8));
  m.rotation.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
  var out = radialDir ? radialDir : new THREE.Vector3(0, 0, 1);
  var spd = 2.6 + Math.random() * 3.4;
  m.userData.v = new THREE.Vector3(
    out.x * spd + (Math.random() - 0.5) * 3.2,
    2.0 + Math.random() * 3.8,
    out.z * spd + (Math.random() - 0.5) * 3.2
  );
  m.userData.spin = new THREE.Vector3(
    (Math.random() - 0.5) * 9, (Math.random() - 0.5) * 9, (Math.random() - 0.5) * 9);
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
    if (c.userData.life <= 0 || c.position.y < -1) {
      c.visible = false;
      chips.splice(i, 1);
    }
  }
}

function updateStageInfo() {
  if (!elStage) return;
  var stateText;
  if (phase === 'fall') stateText = 'шпилька сломалась — падает!';
  else if (phase === 'landed') stateText = 'дерево срублено!';
  else if (phase === 'lean') stateText = 'держится на шпильке…';
  else if (removedChunks === 0) stateText = 'целое · тапай по любой стороне';
  else if (removedChunks >= TOTAL_CHUNKS - 4) stateText = 'почти одна шпилька!';
  else stateText = 'круговая рубка ' + Math.round(damage * 100) + '%';
  elStage.textContent = 'вырублено ' + removedChunks + '/' + TOTAL_CHUNKS + '  ·  ' + stateText;
}

// ---------- падение: шпилька -> хруст -> падение от последнего удара ----------
function computeFallDirection() {
  // Падает в сторону, противоположную последнему удару (или в +X если направление нулевое)
  var d = new THREE.Vector3(-lastHitDir.x, 0, -lastHitDir.z);
  if (d.lengthSq() < 0.001) d.set(1, 0, 0);
  d.normalize();
  fallDir.copy(d);
  // Ось вращения = up × fallDir = (0,1,0) × (fx,0,fz) = (fz, 0, -fx)
  fallAxis.set(fallDir.z, 0, -fallDir.x).normalize();
}

function startFall() {
  if (phase !== 'idle') return;
  if (targetMarker) targetMarker.visible = false;
  computeFallDirection();
  phase = 'lean';
  phaseStart = performance.now();
  syncRadialVisuals();
  updateStageInfo();
  hideBubble();
  say('Шпилька трещит — держись!');
  setStatus('фаза: стоит на тонкой шпильке…');
}

function beginFalling() {
  phase = 'fall';
  fallStart = performance.now();
  syncRadialVisuals(); // скрываем сломанную шпильку!
  updateStageInfo();
  // Взрыв щепок и пыли от ломающейся шпильки
  var snapPos = new THREE.Vector3(0, BREAK_Y, 0);
  for (var i = 0; i < 14; i++) {
    var ang = Math.random() * Math.PI * 2;
    spawnChip(snapPos, new THREE.Vector3(Math.cos(ang), 0, Math.sin(ang)));
  }
  for (var j = 0; j < 8; j++) spawnDust(snapPos);
  setStatus('фаза: хруст шпильки — падение!');
}

function landTree() {
  phase = 'landed';
  phaseStart = performance.now();
  landShake = 1;
  camGoal.dist = 80;
  camGoal.ty = 6.5;
  camGoal.tx = fallDir.x * 7;
  camGoal.tz = fallDir.z * 7;
  showBigText('ДЕРЕВО СРУБЛЕНО!');
  updateStageInfo();
  setStatus('фаза: удар о землю');
  for (var i = 0; i < 26; i++) {
    var dist = 5 + Math.random() * 16;
    var side = (Math.random() - 0.5) * 9;
    spawnDust(new THREE.Vector3(
      fallDir.x * dist - fallDir.z * side,
      0.4,
      fallDir.z * dist + fallDir.x * side
    ));
  }
  for (var k = 0; k < 4; k++) {
    var geo = new THREE.BoxGeometry(0.9, 0.45, 0.6);
    var mat = new THREE.MeshStandardMaterial({ color: pick(RGBA.bark), roughness: 1 });
    var m = new THREE.Mesh(geo, mat);
    var d2 = 2.0 + Math.random() * 4.5;
    var s2 = (Math.random() - 0.5) * 4.5;
    m.position.set(fallDir.x * d2 - fallDir.z * s2, 0.22, fallDir.z * d2 + fallDir.x * s2);
    m.rotation.set(Math.random() * 0.3, Math.random() * 6, Math.random() * 0.3);
    scene.add(m);
    logs.push(m);
  }
  say('Вот теперь ты настоящий лесоруб.');
}

function spawnDust(pos) {
  var geo = new THREE.SphereGeometry(0.24, 6, 5);
  var mat = new THREE.MeshBasicMaterial({ color: 0xcdbfa4, transparent: true, opacity: 0.34 });
  var m = new THREE.Mesh(geo, mat);
  m.position.copy(pos);
  m.userData.life = 1.4;
  m.userData.v = new THREE.Vector3(
    (Math.random() - 0.5) * 4.5, 0.8 + Math.random() * 2.2, (Math.random() - 0.5) * 4.5);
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
    d.material.opacity = Math.max(0, d.userData.life / 1.4) * 0.34;
    if (d.userData.life <= 0) { scene.remove(d); dust.splice(i, 1); }
  }
}

function resetAll() {
  phase = 'idle';
  phaseStart = 0;
  fallStart = 0;
  damage = 0;
  removedChunks = 0;
  shakeT = 0;
  fallShake = 0;
  landShake = 0;
  for (var s = 0; s < NUM_SECTORS; s++) sectorProgress[s] = 0;
  treeGroup.quaternion.identity();
  upperGroup.quaternion.identity();
  upperGroup.position.set(0, BREAK_Y, 0);
  if (targetMarker) targetMarker.visible = false;
  camGoal.tx = 0;
  camGoal.ty = 7.5;
  camGoal.tz = 0;
  camGoal.dist = 38;
  chips.forEach(function (c) { c.visible = false; });
  chips.length = 0;
  dust.forEach(function (d) { scene.remove(d); });
  dust.length = 0;
  logs.forEach(function (l) { scene.remove(l); });
  logs.length = 0;
  syncRadialVisuals();
  updateStageInfo();
  hideBigText();
  setStatus('сброшено — руби с любой стороны!');
}

// ---------- всплывающие цифры и реплики ----------
function floatNumber(text, worldPos) {
  var v = worldPos.clone().project(camera);
  var el = document.createElement('div');
  el.className = 'floatnum';
  el.textContent = text;
  el.dataset.t = '0';
  el.style.left = ((v.x * 0.5 + 0.5) * window.innerWidth) + 'px';
  el.style.top = ((-v.y * 0.5 + 0.5) * window.innerHeight) + 'px';
  document.body.appendChild(el);
  setTimeout(function () { el.remove(); }, 700);
}

var bubbleTimer = null;
function say(text) {
  if (!elBubble || !wizard) return;
  wizardNodEnd = performance.now() + 400;
  elBubble.textContent = text;
  elBubble.style.display = 'block';
  if (bubbleTimer) clearTimeout(bubbleTimer);
  bubbleTimer = setTimeout(hideBubble, 3200);
  placeBubble();
}
function placeBubble() {
  if (!elBubble || !wizard || elBubble.style.display === 'none') return;
  var p = wizard.position.clone();
  p.y += 2.05;
  var v = p.project(camera);
  elBubble.style.left = ((v.x * 0.5 + 0.5) * window.innerWidth) + 'px';
  elBubble.style.top = ((-v.y * 0.5 + 0.5) * window.innerHeight) + 'px';
}
function hideBubble() {
  if (elBubble) elBubble.style.display = 'none';
  if (bubbleTimer) clearTimeout(bubbleTimer);
}

function showBigText(t) {
  if (!elBig) return;
  elBig.textContent = t;
  elBig.style.opacity = '1';
  setTimeout(hideBigText, 2400);
}
function hideBigText() { if (elBig) elBig.style.opacity = '0'; }
function setStatus(t) { if (elStatus) elStatus.textContent = t; }

// ---------- интерфейс ----------
function bindUI() {
  ['shake', 'tilt', 'fallTime', 'leanTime', 'bobPeriod', 'rate', 'chipSize'].forEach(function (id) {
    var inp = document.getElementById(id);
    if (!inp) return;
    inp.addEventListener('input', function () {
      S[id] = parseFloat(inp.value);
      var lab = document.getElementById(id + '_v');
      if (lab) lab.textContent = inp.value;
    });
  });

  var inpD = document.getElementById('hitDamage');
  if (inpD) {
    inpD.addEventListener('input', function () {
      S.hitDamage = parseFloat(inpD.value);
      var lab = document.getElementById('hitDamage_v');
      if (lab) lab.textContent = (S.hitDamage * 100).toFixed(1);
    });
  }

  document.getElementById('btnHit').addEventListener('click', function () {
    hit(cameraFacingHitPoint());
  });
  document.getElementById('btnHold').addEventListener('click', function () {
    if (chopTimer) return;
    chopTimer = setInterval(function () { hit(cameraFacingHitPoint()); }, 1000 / S.rate);
    setTimeout(function () { clearInterval(chopTimer); chopTimer = null; }, 3000);
    setStatus('рубим сторону перед камерой 3 с…');
  });
  document.getElementById('btnStage').addEventListener('click', function () {
    if (phase !== 'idle') return;
    // Вырубаем по 18 мелких кусков за нажатие вокруг стороны перед камерой;
    // предпоследнее нажатие оставляет 143/144 — можно покрутить камеру вокруг тонкой шпильки!
    var p = cameraFacingHitPoint();
    lastHitDir.set(p.x, 0, p.z).normalize();
    if (removedChunks >= TOTAL_CHUNKS - 1) {
      for (var s = 0; s < NUM_SECTORS; s++) sectorProgress[s] = NUM_LAYERS;
      syncRadialVisuals();
      updateStageInfo();
      startFall();
      return;
    }
    var budget = Math.min(18, (TOTAL_CHUNKS - 1) - removedChunks);
    for (var k = 0; k < budget; k++) {
      var idx = findBestSectorForPoint(p.x, p.z);
      if (idx < 0) break;
      sectorProgress[idx] = Math.min(NUM_LAYERS, Math.floor(sectorProgress[idx] + 1e-5) + 1);
      if (k % 3 === 0) {
        var c = sectorCenters[idx];
        var out = new THREE.Vector3(c.x, 0, c.z).normalize();
        spawnChip(new THREE.Vector3(c.x, BREAK_Y, c.z), out);
      }
    }
    shakeT = Math.min(1, shakeT + 0.55);
    syncRadialVisuals();
    updateStageInfo();
    if (removedChunks === TOTAL_CHUNKS - 1) {
      setStatus('почти одна шпилька — покрути камеру, ещё удар и упадёт!');
    }
  });
  document.getElementById('btnFall').addEventListener('click', function () {
    if (phase !== 'idle') return;
    var p = cameraFacingHitPoint();
    lastHitDir.set(p.x, 0, p.z).normalize();
    for (var s = 0; s < NUM_SECTORS; s++) sectorProgress[s] = NUM_LAYERS;
    syncRadialVisuals();
    updateStageInfo();
    startFall();
  });
  document.getElementById('btnReset').addEventListener('click', resetAll);
  document.getElementById('btnSay').addEventListener('click', function () {
    say(PHRASES[phraseIdx % PHRASES.length]);
    phraseIdx++;
  });
  document.getElementById('btnBeaver').addEventListener('click', function () {
    if (beaver) beaver.userData.animOff = !beaver.userData.animOff;
    setStatus(beaver && beaver.userData.animOff ? 'бобёр стоит' : 'бобёр грызёт');
  });
  var btnSlow = document.getElementById('btnSlow');
  if (btnSlow) btnSlow.addEventListener('click', function () {
    S.slowmo = !S.slowmo;
    btnSlow.classList.toggle('hi', S.slowmo);
    setStatus(S.slowmo ? 'замедление 0.25×' : 'обычная скорость');
  });
  document.getElementById('btnJson').addEventListener('click', showJson);
  document.getElementById('btnPanel').addEventListener('click', function () {
    document.getElementById('panel').classList.toggle('open');
  });
  document.getElementById('camTree').addEventListener('click', function () {
    if (phase === 'landed') {
      setView(fallDir.x * 7, 6.5, fallDir.z * 7, 80, camYaw, 0.16, true);
      setStatus('обзор · дерево лежит');
    } else {
      setView(0, 1.9, 0, 12.5, camYaw, 0.16, true);
      setStatus('зона рубки 360° (крути и тапай!)');
    }
  });
  document.getElementById('camChars').addEventListener('click', function () {
    setView(-9.6, 0.52, 1.2, 4.3, 1.05, 0.15, true);
    setStatus('гном на пне + посох на земле');
  });
  document.getElementById('camBeaver').addEventListener('click', function () {
    setView(-8.9, 0.24, -1.6, 2.0, 1.05, 0.12, true);
    setStatus('милый бобёр крупно');
  });
}

function showJson() {
  elLog.textContent = JSON.stringify({
    shake: S.shake, tilt: S.tilt, fallTime: S.fallTime,
    leanTime: S.leanTime, bobPeriod: S.bobPeriod,
    rate: S.rate, chipSize: S.chipSize, hitDamage: S.hitDamage
  });
}

// ---------- камера и ввод (тап по стволу = рубка именно этой стороны!) ----------
function setView(tx, ty, tz, dist, yaw, pitch, snap) {
  camGoal.tx = tx; camGoal.ty = ty; camGoal.tz = tz;
  camGoal.dist = dist; camGoal.yaw = yaw; camGoal.pitch = pitch;
  if (snap) {
    camTarget.set(tx, ty, tz);
    camDist = dist; camYaw = yaw; camPitch = pitch;
  }
}

function raycastVisibleTree(raycaster, clientX, clientY) {
  var ndc = new THREE.Vector2(
    (clientX / window.innerWidth) * 2 - 1,
    -(clientY / window.innerHeight) * 2 + 1
  );
  raycaster.setFromCamera(ndc, camera);
  var rawHits = raycaster.intersectObjects(treeGroup.children, true);
  for (var i = 0; i < rawHits.length; i++) {
    if (isObjectTrulyVisible(rawHits[i].object)) {
      return rawHits[i];
    }
  }
  return null;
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
      chopMode = true;
      chopPoint.copy(firstHit.point);
      placeTargetMarker(chopPoint);
      hit(chopPoint);
      startChop();
    } else {
      chopMode = false;
    }
    try { canvas.setPointerCapture(e.pointerId); } catch (err) {}
  });

  canvas.addEventListener('pointermove', function (e) {
    var p = pointers[e.pointerId];
    if (!p) return;
    var dx = e.clientX - p.x, dy = e.clientY - p.y;
    p.x = e.clientX; p.y = e.clientY;
    if (Object.keys(pointers).length === 2) {
      var d = pinchDist();
      if (pinchStart > 0) camDist = Math.max(3.5, Math.min(120, pinchDist0 * (pinchStart / d)));
      camGoal.dist = camDist;
      updateCamera();
      return;
    }
    if (chopMode && phase === 'idle') {
      var movedHit = raycastVisibleTree(raycaster, e.clientX, e.clientY);
      if (movedHit) {
        chopPoint.copy(movedHit.point);
        placeTargetMarker(chopPoint);
      }
      return;
    }
    camGoal.yaw += dx * 0.006;
    camGoal.pitch = Math.max(-0.15, Math.min(1.05, camGoal.pitch + dy * 0.004));
    camYaw = camGoal.yaw; camPitch = camGoal.pitch;
    updateCamera();
  });

  function endPointer(e) {
    delete pointers[e.pointerId];
    if (Object.keys(pointers).length === 0) stopChop();
  }
  canvas.addEventListener('pointerup', endPointer);
  canvas.addEventListener('pointercancel', endPointer);
  canvas.addEventListener('pointerleave', endPointer);
  canvas.addEventListener('wheel', function (e) {
    e.preventDefault();
    camGoal.dist = Math.max(3.5, Math.min(120, camGoal.dist + e.deltaY * 0.025));
    camDist = camGoal.dist;
    updateCamera();
  }, { passive: false });

  function pinchDist() {
    var k = Object.keys(pointers);
    if (k.length < 2) return 0;
    var a = pointers[k[0]], b = pointers[k[1]];
    return Math.hypot(a.x - b.x, a.y - b.y);
  }
}

function startChop() {
  if (chopTimer) return;
  chopTimer = setInterval(function () { hit(chopPoint); }, 1000 / S.rate);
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

// ---------- основной цикл ----------
var beaverPhase = 0;

function animate() {
  requestAnimationFrame(animate);
  var raw = clock.getDelta();
  var dt = S.slowmo ? Math.min(raw, 0.05) * 0.25 : Math.min(raw, 0.05);

  // камера
  var k0 = 1 - Math.pow(0.0015, dt);
  camDist = lerp(camDist, camGoal.dist, k0);
  camYaw = lerp(camYaw, camGoal.yaw, k0);
  camPitch = lerp(camPitch, camGoal.pitch, k0);
  camTarget.x = lerp(camTarget.x, camGoal.tx, k0);
  camTarget.y = lerp(camTarget.y, camGoal.ty, k0);
  camTarget.z = lerp(camTarget.z, camGoal.tz, k0);

  // пульсация маркера на коре
  if (targetMarker && targetMarker.visible) {
    var mp = 1 + 0.16 * Math.sin(performance.now() * 0.012);
    targetMarker.scale.setScalar(mp);
  }

  // Затухание микротряски от ударов работает в ЛЮБОЙ фазе (не залипает после падения!)
  shakeT = Math.max(0, shakeT - dt * 4.5);

  // фазы падения (тяжёлое инерционное падение 23-метрового гиганта!)
  var slowK = S.slowmo ? 4 : 1;
  if (phase === 'lean') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var kl = clamp01((performance.now() - phaseStart) / (S.leanTime * 1000 * slowK));
    var leanRad = easeInQuad(kl) * 4.5 * Math.PI / 180;
    upperGroup.quaternion.setFromAxisAngle(fallAxis, leanRad);
    // мелкая дрожь верха на тонкой шпильке + лёгкий нарастающий гул камеры
    upperGroup.position.set(
      (Math.random() - 0.5) * 0.06 * kl,
      BREAK_Y,
      (Math.random() - 0.5) * 0.06 * kl
    );
    fallShake = 0.14 * kl;
    landShake = 0;
    if (kl >= 1) { beginFalling(); }
  } else if (phase === 'fall') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var kf = clamp01((performance.now() - fallStart) / (S.fallTime * 1000 * slowK));
    // Тяжёлое ускорение гиганта (медленный старт -> стремительный удар!)
    var easeHeavy = Math.pow(kf, 2.35);
    var angRad = (4.5 + 85.5 * easeHeavy) * Math.PI / 180;
    upperGroup.quaternion.setFromAxisAngle(fallAxis, angRad);
    upperGroup.position.set(
      fallDir.x * 3.1 * easeHeavy,
      lerp(BREAK_Y, 2.20, easeHeavy),
      fallDir.z * 3.1 * easeHeavy
    );
    camGoal.ty = lerp(7.5, 4.5, kf);
    // Камера начинает трястись в начале падения и усиливается к моменту удара о землю
    fallShake = 0.16 + 0.36 * Math.pow(kf, 1.7);
    landShake = 0;
    if (kf >= 1) { landTree(); }
  } else if (phase === 'landed') {
    treeGroup.quaternion.slerp(new THREE.Quaternion(), Math.min(1, dt * 14));
    var settleSec = 0.55 * slowK;
    var elapsedLand = (performance.now() - phaseStart) / 1000;
    var ku = clamp01(elapsedLand / settleSec);
    var bounceRad = (90 - Math.sin(ku * Math.PI) * 2.0) * Math.PI / 180;
    upperGroup.quaternion.setFromAxisAngle(fallAxis, bounceRad);
    upperGroup.position.set(
      lerp(upperGroup.position.x, fallDir.x * 3.1, Math.min(1, dt * 6)),
      lerp(upperGroup.position.y, 2.20, Math.min(1, dt * 6)),
      lerp(upperGroup.position.z, fallDir.z * 3.1, Math.min(1, dt * 6))
    );
    // Резкий пик в момент удара и ПОЛНАЯ ОСТАНОВКА тряски, когда дерево окончательно легло!
    fallShake = 0;
    shakeT = 0;
    landShake = ku < 1 ? Math.pow(1 - ku, 2) : 0;
  } else {
    fallShake = 0;
    landShake = 0;
    var wobble = Math.sin(performance.now() * 0.022) * shakeT * 0.42;
    var tiltDeg = S.tilt * Math.pow(damage, 2.4);
    var tiltDir = new THREE.Vector3(-lastHitDir.x, 0, -lastHitDir.z);
    if (tiltDir.lengthSq() < 0.001) tiltDir.set(1, 0, 0);
    tiltDir.normalize();
    var idleAxis = new THREE.Vector3(tiltDir.z, 0, -tiltDir.x).normalize();
    // Во время рубки дрожит весь ствол целиком — шов герметичен!
    treeGroup.quaternion.setFromAxisAngle(idleAxis, (tiltDeg + wobble) * Math.PI / 180);
    upperGroup.quaternion.identity();
    upperGroup.position.set(0, BREAK_Y, 0);
  }

  if (beaver && !beaver.userData.animOff) {
    beaverPhase += dt;
    var wBody = beaverPhase * Math.PI * 2 / S.bobPeriod;
    beaver.rotation.x = Math.sin(wBody) * 0.08;
    if (beaverParts.beaver_head) {
      beaverParts.beaver_head.rotation.x = Math.sin(wBody * 2.0) * 0.17;
    }
    if (beaverParts.beaver_arm_l) {
      beaverParts.beaver_arm_l.rotation.x = Math.sin(wBody * 2.6) * 0.24;
    }
    if (beaverParts.beaver_arm_r) {
      beaverParts.beaver_arm_r.rotation.x = Math.sin(wBody * 2.6 + Math.PI) * 0.24;
    }
    if (beaverParts.beaver_tail) {
      var tc = (beaverPhase % 3.0) / 3.0;
      var slap = tc < 0.14 ? Math.sin((tc / 0.14) * Math.PI) : 0;
      beaverParts.beaver_tail.rotation.x = -slap * 0.14;
    }
  }

  // Гном: посох остаётся намертво на земле Y=0, двигается только голова + лёгкое дыхание тела
  if (wizard) {
    var nowMs = performance.now();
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

  updateChips(dt);
  updateDust(dt);
  updateCamera();

  var shakeAmp = (shakeT * 0.18 + fallShake * 0.42 + landShake * 0.65) * S.shake;
  if (shakeAmp > 0.001) {
    camera.position.x += (Math.random() - 0.5) * shakeAmp;
    camera.position.y += (Math.random() - 0.5) * shakeAmp;
    camera.position.z += (Math.random() - 0.5) * shakeAmp;
  }

  placeBubble();

  if (elHud) elHud.textContent = 'FPS ' + Math.round(1 / Math.max(raw, 0.0001)) + (S.slowmo ? ' · 0.25×' : '');

  var nums = document.getElementsByClassName('floatnum');
  for (var i = 0; i < nums.length; i++) {
    var el = nums[i];
    var t = parseFloat(el.dataset.t || '0') + raw;
    el.dataset.t = t;
    el.style.transform = 'translate(-50%,' + (-70 * t) + 'px)';
    el.style.opacity = String(Math.max(0, 1 - t / 0.65));
  }

  renderer.render(scene, camera);
}

window.addEventListener('resize', function () {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight, false);
});

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}

})();
