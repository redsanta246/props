/* Песочница анимаций v2 — тестируем ощущение игры в браузере.
   Всё внутри одного файла: three.js, модели, код. Интернет не нужен. */
(function () {
'use strict';

var ASSETS = window.__ASSETS || {};

// ---------- настройки ----------
var S = {
  shake: 1.0,
  tilt: 6.0,
  fallTime: 2.5,
  leanTime: 0.6,
  bobPeriod: 1.2,
  rate: 2.0,
  chipSize: 1.0,
  chipCount: 4,
  hitDamage: 0.006,
  slowmo: false
};
window.__S = S;
  window.__scene = scene;
  window.__treeGroup = treeGroup;
  window.__upperGroup = upperGroup;
  window.__dbg = function () {
    var out = { stump: [], fall: [], tr: treeGroup.children.length, up: upperGroup.children.length };
    Object.keys(basePairs).forEach(function (k) {
      out.stump.push(k + ':' + basePairs[k].stump.visible);
      out.fall.push(k + ':' + basePairs[k].fall.visible);
    });
    var bb = new THREE.Box3();
    out.stumpBox = stumpSeat ? (function(){ bb.setFromObject(stumpSeat); return [bb.min.y.toFixed(2), bb.max.y.toFixed(2), (bb.max.x-bb.min.x).toFixed(2)]; })() : null;
    out.wizardBox = wizard ? (function(){ bb.setFromObject(wizard); return [bb.min.y.toFixed(2), bb.max.y.toFixed(2)]; })() : null;
    return out;
  };

// ---------- утилиты ----------
function easeInQuad(k) { return k * k; }
function easeOutCubic(k) { return 1 - Math.pow(1 - k, 3); }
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

// ---------- состояние ----------
var BREAK_Y = 1.80;  // реальная высота среза пня trunk_lower (0..1.80 м) и trunk_upper (1.80..8.00 м)
var VPLUG_MAX_SLIDE = 2.05;
var renderer, scene, camera, clock, canvas;
var treeGroup, upperGroup, upperParts = [], trunkVariants = {}, basePairs = {}, cutCaps = [];
var trunkIntact = null, trunkVPlug = null, vplugNode = null, vplugBaseZ = 0;
var trunkLowerMesh = null, trunkUpperMesh = null;
var beaver = null, beaverParts = {}, wizard = null, wizardParts = {}, stumpSeat = null;
var wizardNodEnd = 0;
var chips = [], chipPool = [], dust = [], logs = [];
var damage = 0, stageName = '';
var phase = 'idle';
var phaseStart = 0, fallStart = 0, shakeT = 0, landShake = 0;
var chopTimer = null, chopPoint = new THREE.Vector3(0, 1.35, 2.4);
var chopMode = false, lastHit = 0;
var camTarget = new THREE.Vector3(0, 9, 0);
var camDist = 46, camYaw = 0.38, camPitch = 0.13;
var camGoal = { dist: 46, yaw: 0.38, pitch: 0.13, tx: 0, ty: 9, tz: 0 };
var pointers = {}, pinchStart = 0, pinchDist0 = 0;
var elHud, elStage, elBig, elBubble, elLog, elStatus;

var PHRASES = [
  'Дерево само не упадёт.',
  'Хм. Неплохо для новичка.',
  'Ты упрямее, чем я думал.',
  'Бобры работают, пока ты отдыхаешь.',
  'Осталось немного. Не сдавайся.',
  'Руби ровнее, а то щепки в бороду.',
  'Вот теперь ты лесоруб.'
];
var phraseIdx = 0;

// ---------- инициализация ----------
function init() {
  canvas = document.getElementById('c3d');
  renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(window.innerWidth, window.innerHeight, false);

  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x141a20);
  scene.fog = new THREE.Fog(0x141a20, 70, 190);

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
    setStatus('готово — V-пробка + 5-узловые персонажи + пень 1.8 м');
  }).catch(function (e) {
    if (elLog) elLog.textContent = 'Ошибка загрузки: ' + e.message;
    setStatus('ошибка загрузки');
  });

  animate();
}

function loadAll() {
  var keys = ['trunk_base', 'trunk_base_vplug', 'trunk_lower', 'trunk_upper',
              'trunk_mid', 'trunk_top', 'canopy_cluster', 'chip_debris',
              'wizard_sit', 'beaver_01', 'stump_seat', 'campfire'];
  var names = ['ствол', 'V-пробка', 'пень 1.8 м', 'верх ствола',
               'секция', 'верхушка', 'крона', 'щепка',
               'гном (5 узлов)', 'бобёр (5 узлов)', 'колода', 'костёр'];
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
  // 1) Целый ствол (до первого удара) и 2-узловой V-plug ствол (надруб смотрит в +Z на игрока)
  trunkIntact = trunkVariants['trunk_base'];
  trunkIntact.visible = true;
  treeGroup.add(trunkIntact);

  trunkVPlug = trunkVariants['trunk_base_vplug'];
  trunkVPlug.visible = false;
  trunkVPlug.traverse(function (o) {
    if (o.name === 'trunk_plug') {
      vplugNode = o;
      vplugBaseZ = o.position.z;
    }
  });
  treeGroup.add(trunkVPlug);

  // 2) Реальный разделённый ствол для чистого падения на высоте груди (1.80 м):
  //    trunk_lower остаётся в земле, trunk_upper падает вместе с mid/top/canopy!
  trunkLowerMesh = trunkVariants['trunk_lower'];
  trunkLowerMesh.visible = false;
  treeGroup.add(trunkLowerMesh);

  trunkUpperMesh = trunkVariants['trunk_upper'];
  trunkUpperMesh.position.set(0, 0, 0); // upperGroup уже стоит на Y = BREAK_Y = 1.80 м
  trunkUpperMesh.visible = false;
  upperGroup.add(trunkUpperMesh);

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

  // 3) Персонажи с отдельными анимируемыми узлами (голова, лапы, хвост, посох)
  var stump = trunkVariants['stump_seat'];
  stumpSeat = stump;
  stump.scale.multiplyScalar(0.78);
  stump.position.set(-9.6, 0, 1.2);
  stump.rotation.y = 0.5;
  scene.add(stump);

  wizard = trunkVariants['wizard_sit'];
  wizard.position.set(-9.6, 0.13, 1.2);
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

  // 4) Пул реальных 3D-щепок chip_debris (до 40 шт.)
  var chipTemplate = trunkVariants['chip_debris'];
  for (var i = 0; i < 40; i++) {
    var m = chipTemplate ? chipTemplate.clone(true) : new THREE.Mesh(
      new THREE.BoxGeometry(0.13, 0.09, 0.16),
      new THREE.MeshStandardMaterial({ color: pick(RGBA.cut), roughness: 0.95 })
    );
    m.visible = false;
    scene.add(m);
    chipPool.push(m);
  }
  updateStage();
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

// ---------- удары ----------
function hit(point) {
  if (phase !== 'idle') return;
  var now = performance.now();
  if (now - lastHit < 45) return;
  lastHit = now;

  damage = Math.min(1, damage + S.hitDamage);
  shakeT = Math.min(1, shakeT + 0.55);
  if (point) chopPoint.copy(point);

  for (var i = 0; i < S.chipCount; i++) spawnChip(chopPoint);
  floatNumber('+' + Math.round(1 + damage * 40), chopPoint);
  updateStage();
  updateStageInfo();

  if (damage >= 1) startFall();
}

function spawnChip(p) {
  var m = null;
  for (var i = 0; i < chipPool.length; i++) { if (!chipPool[i].visible) { m = chipPool[i]; break; } }
  if (!m) m = chipPool[0];
  m.visible = true;
  m.position.copy(p).add(new THREE.Vector3(
    (Math.random() - 0.5) * 0.5, (Math.random() - 0.5) * 0.5, (Math.random() - 0.5) * 0.5));
  m.scale.setScalar(S.chipSize * (0.7 + Math.random() * 0.8));
  m.rotation.set(Math.random() * 6, Math.random() * 6, Math.random() * 6);
  m.userData.v = new THREE.Vector3(
    (Math.random() - 0.5) * 5, 1.8 + Math.random() * 4, 2.0 + Math.random() * 3.5);
  m.userData.spin = new THREE.Vector3(
    (Math.random() - 0.5) * 8, (Math.random() - 0.5) * 8, (Math.random() - 0.5) * 8);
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

function updateStage() {
  var fallingMode = (phase === 'fall' || phase === 'landed');
  var showCut = damage > 0.002;
  if (trunkIntact) trunkIntact.visible = (!fallingMode && !showCut);
  if (trunkVPlug) trunkVPlug.visible = (!fallingMode && showCut);
  if (trunkLowerMesh) trunkLowerMesh.visible = fallingMode;
  if (trunkUpperMesh) trunkUpperMesh.visible = fallingMode;

  if (vplugNode) {
    vplugNode.position.z = vplugBaseZ - damage * VPLUG_MAX_SLIDE;
  }
  stageName = fallingMode ? 'trunk_lower+upper' : (showCut ? 'vplug_' + Math.round(damage * 100) + '%' : 'trunk_base');
}

function updateStageInfo() {
  if (!elStage) return;
  var n = damage < 0.02 ? 'целое'
        : 'V-надруб ' + Math.min(10, Math.max(1, Math.ceil(damage * 10))) + '/10';
  var extra = phase === 'idle' ? '' : '  ·  ' + phase;
  elStage.textContent = 'повреждение ' + Math.round(damage * 100) + '%  ·  ' + n + extra;
}

// ---------- падение: фазы ----------
function startFall() {
  if (phase !== 'idle') return;
  phase = 'lean';
  phaseStart = performance.now();
  hideBubble();
  say('Держись!');
  setStatus('фаза: крен (срез ровно на 1.80 м)');
}

function beginFalling() {
  phase = 'fall';
  fallStart = performance.now();
  updateStage(); // мгновенно переключаем на trunk_lower (пень) + trunk_upper (падающий ствол)
  setStatus('фаза: падение с пня 1.80 м');
}

function landTree() {
  phase = 'landed';
  phaseStart = performance.now();
  landShake = 1;
  camGoal.dist = 90;
  camGoal.ty = 9;
  camGoal.tx = 8;
  showBigText('ДЕРЕВО СРУБЛЕНО!');
  setStatus('фаза: удар о землю');
  for (var i = 0; i < 26; i++) spawnDust(new THREE.Vector3(7 + Math.random() * 14, 0.4, (Math.random() - 0.5) * 10));
  for (var j = 0; j < 10; j++) spawnDust(new THREE.Vector3((Math.random() - 0.5) * 3, 0.35, (Math.random() - 0.5) * 3));
  for (var k = 0; k < 4; k++) {
    var geo = new THREE.BoxGeometry(0.9, 0.45, 0.6);
    var mat = new THREE.MeshStandardMaterial({ color: pick(RGBA.bark), roughness: 1 });
    var m = new THREE.Mesh(geo, mat);
    m.position.set(1.5 + Math.random() * 4, 0.22, (Math.random() - 0.5) * 4.5);
    m.rotation.set(Math.random() * 0.3, Math.random() * 6, Math.random() * 0.3);
    scene.add(m);
    logs.push(m);
  }
  say('Вот теперь ты лесоруб.');
}

function spawnDust(pos) {
  var geo = new THREE.SphereGeometry(0.22, 6, 5);
  var mat = new THREE.MeshBasicMaterial({ color: 0xcdbfa4, transparent: true, opacity: 0.32 });
  var m = new THREE.Mesh(geo, mat);
  m.position.copy(pos);
  m.userData.life = 1.4;
  m.userData.v = new THREE.Vector3(
    (Math.random() - 0.5) * 5, 0.8 + Math.random() * 2.2, (Math.random() - 0.5) * 5);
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
    d.material.opacity = Math.max(0, d.userData.life / 1.4) * 0.32;
    if (d.userData.life <= 0) { scene.remove(d); dust.splice(i, 1); }
  }
}

function resetAll() {
  phase = 'idle';
  phaseStart = 0;
  fallStart = 0;
  damage = 0;
  shakeT = 0;
  landShake = 0;
  treeGroup.rotation.set(0, 0, 0);
  upperGroup.rotation.set(0, 0, 0);
  upperGroup.position.set(0, BREAK_Y, 0);
  camGoal.ty = 9;
  camGoal.tx = 0;
  camGoal.dist = 46;
  chips.forEach(function (c) { c.visible = false; });
  chips.length = 0;
  dust.forEach(function (d) { scene.remove(d); });
  dust.length = 0;
  logs.forEach(function (l) { scene.remove(l); });
  logs.length = 0;
  updateStage();
  updateStageInfo();
  hideBigText();
  setStatus('сброшено');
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
  bubbleTimer = setTimeout(hideBubble, 3000);
  placeBubble();
}
function placeBubble() {
  if (!elBubble || !wizard || elBubble.style.display === 'none') return;
  var p = wizard.position.clone();
  p.y += 1.7;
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

  document.getElementById('btnHit').addEventListener('click', function () { hit(chopPoint); });
  document.getElementById('btnHold').addEventListener('click', function () {
    if (chopTimer) return;
    chopTimer = setInterval(function () { hit(chopPoint); }, 1000 / S.rate);
    setTimeout(function () { clearInterval(chopTimer); chopTimer = null; }, 3000);
    setStatus('держим 3 секунды…');
  });
  document.getElementById('btnStage').addEventListener('click', function () {
    damage = Math.min(1, damage + 0.12);
    updateStage(); updateStageInfo();
    if (damage >= 1) startFall();
  });
  document.getElementById('btnFall').addEventListener('click', function () {
    damage = 1; updateStage(); updateStageInfo(); startFall();
  });
  document.getElementById('btnReset').addEventListener('click', resetAll);
  document.getElementById('btnSay').addEventListener('click', function () {
    say(PHRASES[phraseIdx % PHRASES.length]);
    phraseIdx++;
  });
  document.getElementById('btnBeaver').addEventListener('click', function () {
    if (beaver) beaver.userData.animOff = !beaver.userData.animOff;
    setStatus(beaver && beaver.userData.animOff ? 'бобёр стоит' : 'бобёр качается');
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
    if (phase === 'landed') {          // упавшее дерево длиннее — отъезжаем дальше
      setView(8, 9, 0, 92, 0.38, 0.13, true); setStatus('обзор · дерево лежит');
    } else {
      setView(0, 9, 0, 46, 0.38, 0.13, true); setStatus('обзор');
    }
  });
  document.getElementById('camChars').addEventListener('click', function () {
    setView(-9.6, 0.85, 1.2, 4.6, 0.80, 0.30, true); setStatus('персонажи (вид сбоку)');
  });
  document.getElementById('camBeaver').addEventListener('click', function () {
    setView(-8.9, 0.4, -1.6, 2.9, 0.80, 0.18, true); setStatus('бобёр крупно');
  });
}

function showJson() {
  elLog.textContent = JSON.stringify({
    shake: S.shake, tilt: S.tilt, fallTime: S.fallTime,
    leanTime: S.leanTime, bobPeriod: S.bobPeriod,
    rate: S.rate, chipSize: S.chipSize
  });
}

// ---------- камера и мышь ----------
function setView(tx, ty, tz, dist, yaw, pitch, snap) {
  camGoal.tx = tx; camGoal.ty = ty; camGoal.tz = tz;
  camGoal.dist = dist; camGoal.yaw = yaw; camGoal.pitch = pitch;
  if (snap) {                       // кнопки камеры переключают сразу, без полёта
    camTarget.set(tx, ty, tz);
    camDist = dist; camYaw = yaw; camPitch = pitch;
  }
}

function bindPointer() {
  var raycaster = new THREE.Raycaster();
  var ndc = new THREE.Vector2();

  canvas.addEventListener('pointerdown', function (e) {
    pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
    var count = Object.keys(pointers).length;
    if (count === 2) { pinchStart = pinchDist(); pinchDist0 = camDist; chopMode = false; stopChop(); return; }
    if (count > 2) return;

    ndc.x = (e.clientX / window.innerWidth) * 2 - 1;
    ndc.y = -(e.clientY / window.innerHeight) * 2 + 1;
    raycaster.setFromCamera(ndc, camera);
    var hits = raycaster.intersectObjects(treeGroup.children, true);
    if (hits.length && phase === 'idle') {
      chopMode = true;
      chopPoint.copy(hits[0].point);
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
      if (pinchStart > 0) camDist = Math.max(8, Math.min(120, pinchDist0 * (pinchStart / d)));
      camGoal.dist = camDist;
      updateCamera();
      return;
    }
    if (!chopMode) {
      camGoal.yaw += dx * 0.006;
      camGoal.pitch = Math.max(-0.2, Math.min(1.05, camGoal.pitch + dy * 0.004));
      camYaw = camGoal.yaw; camPitch = camGoal.pitch;
      updateCamera();
    }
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
    camGoal.dist = Math.max(8, Math.min(120, camGoal.dist + e.deltaY * 0.03));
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
}

function updateCamera() {
  var x = Math.sin(camYaw) * Math.cos(camPitch) * camDist;
  var z = Math.cos(camYaw) * Math.cos(camPitch) * camDist;
  var y = camTarget.y + Math.sin(camPitch) * camDist;
  camera.position.set(camTarget.x + x, Math.max(1.2, y), camTarget.z + z);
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

  // фазы падения
  var slowK = S.slowmo ? 4 : 1;
  if (phase === 'lean') {
    var kl = clamp01((performance.now() - phaseStart) / (S.leanTime * 1000 * slowK));
    var lean = easeInQuad(kl) * 2.5; // лёгкий крен всего ствола в сторону надруба
    treeGroup.rotation.z = -lean * Math.PI / 180;
    // мелкая дрожь ствола
    upperGroup.position.x = (Math.random() - 0.5) * 0.06 * kl;
    if (kl >= 1) { beginFalling(); }
  } else if (phase === 'fall') {
    var kf = clamp01((performance.now() - fallStart) / (S.fallTime * 1000 * slowK));
    // низ (ствол с корнями) возвращаем в вертикаль — он остаётся стоять
    treeGroup.rotation.z = lerp(treeGroup.rotation.z, 0, Math.min(1, dt * 12));
    var ang = 2.5 + 87.5 * easeInQuad(kf);   // до 90° — ствол ложится, а не висит
    upperGroup.rotation.z = -ang * Math.PI / 180;
    // комель сползает по пню вниз, иначе ствол висит в воздухе на высоте слома
    var kd = easeInQuad(kf);
    upperGroup.position.y = lerp(BREAK_Y, 2.55, kd);
    upperGroup.position.x = lerp(0, 3.6, kd);
    // камера следит за верхушкой
    camGoal.ty = lerp(9, 4, kf);
    if (kf >= 1) { landTree(); }
  } else if (phase === 'landed') {
    var ku = clamp01((performance.now() - phaseStart) / (600 * slowK));
    treeGroup.rotation.z = lerp(treeGroup.rotation.z, 0, Math.min(1, dt * 12));
    upperGroup.rotation.z = -(90 - Math.sin(ku * Math.PI) * 2.0) * Math.PI / 180;
    upperGroup.position.y = lerp(upperGroup.position.y, 2.55, Math.min(1, dt * 6));
    upperGroup.position.x = lerp(upperGroup.position.x, 3.6, Math.min(1, dt * 6));
  } else {
    var tiltDeg = S.tilt * damage;
    shakeT = Math.max(0, shakeT - dt * 4.0);
    var wobble = Math.sin(performance.now() * 0.02) * shakeT * 0.35;
    treeGroup.rotation.z = -(tiltDeg + wobble) * Math.PI / 180;
  }

  if (landShake > 0) landShake = Math.max(0, landShake - dt * 1.6);

  if (beaver && !beaver.userData.animOff) {
    beaverPhase += dt;
    var wBody = beaverPhase * Math.PI * 2 / S.bobPeriod;
    beaver.rotation.x = Math.sin(wBody) * 0.08;
    if (beaverParts.beaver_head) {
      beaverParts.beaver_head.rotation.x = Math.sin(wBody * 2.0) * 0.17; // ±10° вокруг шеи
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

  if (wizard) {
    var nowMs = performance.now();
    var s = 1 + Math.sin(nowMs * 0.0021) * 0.008;
    wizard.scale.set(s, s, s);
    if (wizardParts.wizard_head) {
      var nod = nowMs < wizardNodEnd ? Math.sin(((wizardNodEnd - nowMs) / 400) * Math.PI) * 0.14 : 0;
      wizardParts.wizard_head.rotation.x = nod;
      wizardParts.wizard_head.rotation.y = Math.sin(nowMs * 0.0009) * 0.16;
    }
  }

  updateChips(dt);
  updateDust(dt);
  updateCamera();

  var shakeAmp = (shakeT * 0.18 * S.shake + landShake * 0.55 * S.shake);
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
