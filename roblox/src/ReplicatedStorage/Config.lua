--!strict
--[[
	Config.lua — Единый источник всех чисел и формул v2 игры «Гигантское дерево».
	Баланс просчитан симулятором tools/sim_balance_v2.py под среднюю сессию 20–30 минут
	(Оптимальный 23.6 мин · Средний 24.7 мин · Спокойный 27.0 мин).

	Главное правило: игрок НЕ видит цифры HP дерева и урона — прогресс читается
	визуально по 144 выемкам (24 сектора × 6 слоёв) вокруг тонкой шпильки и по эволюции инструментов!
]]

local Config = {}

-- Перевод метров (из GLB с Scale Unit = Meter) в студы Roblox (1 студ = 0.28 м)
Config.METERS_TO_STUDS = 1 / 0.28 -- ≈ 3.57142857

-- Античит: допустимый запас частоты ударов
Config.chopRateTolerance = 1.25

-- Дистанции взаимодействия (в метрах, в коде переводятся в студы)
Config.chopRangeMeters = 9.0     -- На каком расстоянии от центра ствола можно рубить
Config.merchantRangeMeters = 6.5 -- На каком расстоянии от прилавка доступна сдача опилок

-- Скрытая прочность дерева: 24 сектора × 6 слоёв глубины + тонкая центральная шпилька = 258 552 HP
-- L0 (5 HP) пробивается за 5 ударов руками / 3 удара топором, а на всех слоях каждые 3–5 ударов
-- появляется видимый надломчик (вдавливание куска + треск + выброс щепок).
Config.tree = {
	sectors = 24,
	layers = 6,
	layerNotchHp = { 5, 28, 160, 680, 2450, 7200 },   -- Скрытое HP одной выемки по слоям 1..6 (L0..L5)
	layerCrackSteps = { 2, 3, 4, 5, 6, 8 },           -- Ступени видимых надломов на кусок (надлом каждые 3–5 ударов!)
	spindleHp = 6000,                                 -- Скрытое HP финальной шпильки
	layerAcornDrop = { 1, 2, 3, 5, 8, 12 },           -- Жёлуди за каждую пробитую выемку слоя
	layerRingBonus = { 6, 12, 20, 35, 55, 80 },       -- Бонус жёлудей за спил полного кольца 360°
}

-- 1. ГОЛЫЕ РУКИ (старт)
Config.hands = {
	dmg = 1.0,
	rate = 1.4,
}

-- 2. ТОПОР (покупается за 45 опилок -> качается на Урон и Скорость -> эволюция в Рунный топор axe_rune!)
Config.axe = {
	unlockCost = 45,
	maxDmgLv = 8,
	maxSpdLv = 6,
	dmgTable = { 2, 3, 4, 6, 9, 13, 18, 25, 34 },                  -- ур. 0..8
	dmgCosts = { 50, 100, 190, 350, 620, 1080, 1800, 2900 },       -- 8 апгрейдов (в опилках)
	spdTable = { 1.45, 1.64, 1.84, 2.04, 2.25, 2.48, 2.72 },       -- уд/с, ур. 0..6
	spdCosts = { 65, 135, 265, 500, 920, 1650 },                   -- 6 апгрейдов (в опилках)
	evoMult = 1.35,                                                -- +35% скрытого урона при полной прокачке
	modelBase = "axe_iron",
	modelEvo = "axe_rune",
}

-- 3. БЕНЗОПИЛА (нерф быстрым перегревом и долгим остыванием -> вынуждает переключаться на Топор!
--               При полной прокачке эволюционирует в Про-бензопилу chainsaw_pro!)
Config.saw = {
	unlockCost = 8500,
	tickRate = 5.0,                                                -- 5 тиков/сек при удержании
	yieldTickMult = 0.36,                                          -- опилок за тик = 0.36 * yield персонажа
	maxDmgLv = 8,
	maxHeatLv = 6,
	maxCoolLv = 6,
	dmgTable = { 11, 14, 18, 23, 30, 39, 50, 64, 82 },             -- скрытый урон/тик, ур. 0..8
	dmgCosts = { 2000, 3100, 4700, 7000, 10400, 15200, 22000, 31000 },
	heatTable = { 44.0, 36.0, 29.5, 24.4, 20.4, 17.2, 14.5 },      -- +нагрев/сек (2.27 с -> 6.90 с до 100%)
	heatCosts = { 1600, 2700, 4400, 7000, 10800, 16500 },
	coolTable = { 7.0, 9.0, 11.4, 14.2, 17.5, 21.2, 25.5 },        -- -остывание/сек (14.3 с -> 3.9 с до 0%)
	coolCosts = { 1600, 2700, 4400, 7000, 10800, 16500 },
	nonOverheatCoolBonus = 1.25,                                   -- на 25% быстрее остывает, если не довёл до 100%
	evoMult = 1.35,                                                -- +35% скрытого урона при полной прокачке
	modelBase = "chainsaw",
	modelEvo = "chainsaw_pro",
}

-- 4. ПЕРСОНАЖ (все 3 ветки за Опилки)
Config.char = {
	maxCarryLv = 10,
	carryTable = { 25, 45, 80, 135, 220, 340, 520, 780, 1150, 1650, 2300 },
	carryCosts = { 35, 75, 155, 310, 600, 1150, 2150, 3900, 6900, 12000 },

	maxMoveLv = 8,
	moveTable = { 16.0, 17.6, 19.2, 20.8, 22.4, 24.0, 25.6, 27.2, 28.8 }, -- Humanoid.WalkSpeed
	moveCosts = { 50, 110, 230, 470, 940, 1850, 3550, 6700 },

	maxYieldLv = 10,
	yieldTable = { 1, 2, 4, 7, 12, 19, 30, 46, 70, 104, 150 },             -- опилок за клик
	yieldCosts = { 40, 90, 195, 410, 840, 1680, 3300, 6300, 11800, 21500 },
}

-- 5. БОБРЫ (максимум 2, ВСЕ покупки и прокачки строго за ЖЁЛУДИ!)
Config.beaver = {
	max = 2,
	firstCost = 15,                                                -- Нанять 1-го бобра (жёлуди)
	secondCost = 150,                                              -- Дорогая прокачка: 2-й бобёр (жёлуди)
	maxSpdLv = 6,
	maxYldLv = 6,
	spdTable = { 0.75, 0.98, 1.24, 1.52, 1.84, 2.20, 2.60 },       -- укусов/сек на бобра
	dmgTable = { 4, 7, 11, 17, 26, 39, 58 },                       -- скрытый урон/укус
	spdCosts = { 12, 22, 36, 56, 84, 122 },                        -- жёлуди
	yldTable = { 4, 9, 18, 32, 56, 94, 155 },                      -- опилок/укус сразу в банк!
	yldCosts = { 10, 18, 30, 48, 74, 110 },                        -- жёлуди
	ringRadiusMeters = 3.6,
	models = { "beaver_01", "beaver_02" },
}

-- Параметры 360° круговой рубки (в стиле The Forest: 24 сектора × 6 мелких слоёв до тонкой шпильки)
Config.treeVisual = {
	radialSectors = 24,
	radialLayers = 6,
	chopYBotMeters = 1.30,
	chopYMidMeters = 1.75,
	chopYTopMeters = 2.20,
	maxStageLeanDeg = 3.0,
	fallDurationSec = 4.2,
	fallAngleDeg = 85.0,
}

-- Тайминги отклика и анимаций
Config.feel = {
	cameraShakeDur = 0.06,
	cameraShakeAmp = 0.05,
	trunkSpringDeg = 0.5,
	trunkSpringDur = 0.08,
	chipCountMin = 3,
	chipCountMax = 5,
	chipLifetime = 0.6,
	maxActiveParticles = 20,
	floatTextDur = 0.75,
	soundVolume = 0.5,
	soundPitchMin = 0.90,
	soundPitchMax = 1.10,
	gnomeCooldownSec = 18,
}

-- Координаты ключевых зон сцены в метрах (wizard_sit уже на высоте пня с посохом на y=0)
Config.sceneMeters = {
	tree = Vector3.new(0, 0, 0),
	camp = Vector3.new(12, 0, 7),
	shop = Vector3.new(-12, 0, 6),
	pondNW = Vector3.new(-11.5, 0, -12.2),
	pondNE = Vector3.new(12.6, 0, -10.6),
	gnomeSeat = Vector3.new(13.8, 0.0, 5.2),
	spawn = Vector3.new(0, 1.5, 11),
}

-- 3 пресета времени суток (Рассвет / День / Ночь) — синхронизированы с place-sandbox.html
Config.atmospheres = {
	dawn = {
		clockTime = 6.3,
		brightness = 2.1,
		outdoorAmbient = Color3.fromRGB(122, 98, 92),
		atmoDensity = 0.30,
		atmoOffset = 0.14,
		atmoColor = Color3.fromRGB(220, 150, 116),
		atmoDecay = Color3.fromRGB(148, 92, 74),
		atmoHaze = 1.5,
		lanternLight = 1.2,
		magicLight = 0.6,
	},
	day = {
		clockTime = 13.5,
		brightness = 2.6,
		outdoorAmbient = Color3.fromRGB(118, 136, 128),
		atmoDensity = 0.22,
		atmoOffset = 0.20,
		atmoColor = Color3.fromRGB(168, 208, 228),
		atmoDecay = Color3.fromRGB(110, 156, 186),
		atmoHaze = 0.8,
		lanternLight = 0.2,
		magicLight = 0.15,
	},
	night = {
		clockTime = 22.8,
		brightness = 0.85,
		outdoorAmbient = Color3.fromRGB(36, 56, 92),
		atmoDensity = 0.34,
		atmoOffset = 0.10,
		atmoColor = Color3.fromRGB(22, 38, 68),
		atmoDecay = Color3.fromRGB(12, 22, 42),
		atmoHaze = 1.8,
		lanternLight = 2.6,
		magicLight = 1.8,
	},
}

-- Реплики гнома-колдуна под v2 механики
Config.gnomeLines = {
	start = "Голыми руками? Ну ладно — накопи опилок на топор.",
	axe_unlock = "Вот это уже дело! Теперь качай топор и рюкзак.",
	axe_evo = "Рунная сталь проснулась! Такой топор и сердцевину возьмёт.",
	saw_unlock = "Ого, бензопила! Только следи за перегревом — пока остывает, бей топором.",
	saw_overheat = "Перегрел! Не жди зря — хватай топор, пока мотор остывает.",
	saw_evo = "Про-бензопила! Вот теперь великан точно не устоит.",
	beaver_1 = "Жёлуди пригодились! Бобёр грызёт ствол и сам таскает опилки в банк.",
	beaver_2 = "Два бобра — целая артель! Щепки во все стороны!",
	ring_1 = "Первое кольцо коры снято по кругу! Красота.",
	ring_3 = "Половина толщи позади. Слышишь, как трещит?",
	ring_5 = "Осталась тонкая шпилька… один рывок!",
	finale = "Вот теперь ты настоящий лесоруб!",
}

-- Звуки из Roblox Toolbox (если пусто — тихо пропускаются)
Config.sounds = {
	chop = { "", "", "" },
	sawTick = "",
	overheat = "",
	crack = "",
	creak = "",
	fall = "",
	coin = "",
	acorn = "",
	sparkle = "",
}

-- === ВСПОМОГАТЕЛЬНЫЕ ФОРМУЛЫ v2 (единые для сервера и клиента) ===

function Config.isAxeEvolved(hasAxe: boolean, dmgLv: number, spdLv: number): boolean
	return hasAxe and dmgLv >= Config.axe.maxDmgLv and spdLv >= Config.axe.maxSpdLv
end

function Config.isSawEvolved(hasSaw: boolean, dmgLv: number, heatLv: number, coolLv: number): boolean
	return hasSaw
		and dmgLv >= Config.saw.maxDmgLv
		and heatLv >= Config.saw.maxHeatLv
		and coolLv >= Config.saw.maxCoolLv
end

function Config.getAxeDamage(hasAxe: boolean, dmgLv: number, spdLv: number): number
	if not hasAxe then
		return Config.hands.dmg
	end
	local idx = math.clamp(math.floor(dmgLv), 0, Config.axe.maxDmgLv) + 1
	local base = Config.axe.dmgTable[idx] or Config.axe.dmgTable[1]
	if Config.isAxeEvolved(hasAxe, dmgLv, spdLv) then
		return base * Config.axe.evoMult
	end
	return base
end

function Config.getAxeRate(hasAxe: boolean, spdLv: number): number
	if not hasAxe then
		return Config.hands.rate
	end
	local idx = math.clamp(math.floor(spdLv), 0, Config.axe.maxSpdLv) + 1
	return Config.axe.spdTable[idx] or Config.axe.spdTable[1]
end

function Config.getSawTickDamage(hasSaw: boolean, dmgLv: number, heatLv: number, coolLv: number): number
	if not hasSaw then
		return 0
	end
	local idx = math.clamp(math.floor(dmgLv), 0, Config.saw.maxDmgLv) + 1
	local base = Config.saw.dmgTable[idx] or Config.saw.dmgTable[1]
	if Config.isSawEvolved(hasSaw, dmgLv, heatLv, coolLv) then
		return base * Config.saw.evoMult
	end
	return base
end

function Config.getSawHeatPerSec(heatLv: number): number
	local idx = math.clamp(math.floor(heatLv), 0, Config.saw.maxHeatLv) + 1
	return Config.saw.heatTable[idx] or Config.saw.heatTable[1]
end

function Config.getSawCoolPerSec(coolLv: number): number
	local idx = math.clamp(math.floor(coolLv), 0, Config.saw.maxCoolLv) + 1
	return Config.saw.coolTable[idx] or Config.saw.coolTable[1]
end

function Config.getActiveToolRate(activeTool: string, hasAxe: boolean, axeSpdLv: number, hasSaw: boolean): number
	if activeTool == "chainsaw" and hasSaw then
		return Config.saw.tickRate
	elseif activeTool == "axe" and hasAxe then
		return Config.getAxeRate(true, axeSpdLv)
	end
	return Config.hands.rate
end

function Config.getCarryCapacity(carryLv: number): number
	local idx = math.clamp(math.floor(carryLv), 0, Config.char.maxCarryLv) + 1
	return Config.char.carryTable[idx] or Config.char.carryTable[1]
end

function Config.getMoveSpeed(moveLv: number): number
	local idx = math.clamp(math.floor(moveLv), 0, Config.char.maxMoveLv) + 1
	return Config.char.moveTable[idx] or Config.char.moveTable[1]
end

function Config.getClickYield(yieldLv: number): number
	local idx = math.clamp(math.floor(yieldLv), 0, Config.char.maxYieldLv) + 1
	return Config.char.yieldTable[idx] or Config.char.yieldTable[1]
end

function Config.getBeaverRate(spdLv: number): number
	local idx = math.clamp(math.floor(spdLv), 0, Config.beaver.maxSpdLv) + 1
	return Config.beaver.spdTable[idx] or Config.beaver.spdTable[1]
end

function Config.getBeaverDamage(spdLv: number): number
	local idx = math.clamp(math.floor(spdLv), 0, Config.beaver.maxSpdLv) + 1
	return Config.beaver.dmgTable[idx] or Config.beaver.dmgTable[1]
end

function Config.getBeaverYield(yldLv: number): number
	local idx = math.clamp(math.floor(yldLv), 0, Config.beaver.maxYldLv) + 1
	return Config.beaver.yldTable[idx] or Config.beaver.yldTable[1]
end

function Config.getNextCost(costTable: { number }, currentLv: number): number?
	return costTable[math.floor(currentLv) + 1]
end

return Config
