--!strict
--[[
	Config.lua — Единый источник всех чисел и настроек игры «Гигантское дерево».
	Правило архитектуры: ни одной цены, урона или тайминга в логике — всё живёт здесь.
	Числа баланса проверены симуляцией sim_final.py (~18 минут, 1414 ударов до финала).
]]

local Config = {}

-- Перевод метров (из GLB с Scale Unit = Meter) в студы Roblox (1 студ = 0.28 м)
Config.METERS_TO_STUDS = 1 / 0.28 -- ≈ 3.57142857

-- Экономика и параметры одного гигантского дерева (10 стадий -> финал)
Config.treeHpBase = 120          -- Прочность 1-й стадии
Config.treeHpMult = 2.0          -- Формула: 120 * 2^(stage - 1)
Config.maxStage = 10             -- 10 стадий надруба одного гигантского дерева
Config.invBase = 40              -- Стартовая вместимость инвентаря
Config.invStep = 25              -- Прибавка за каждый уровень инвентаря
Config.travelTime = 8            -- Расчётное время бега к торговцу (сек, для баланса)
Config.woodToMoney = 1           -- 1 древесина = 1 монета (плоская цена 1:1)

-- Античит: допустимый запас частоты ударов (rate * 1.2)
Config.chopRateTolerance = 1.20

-- Дистанции взаимодействия (в метрах, в коде переводятся в студы)
Config.chopRangeMeters = 9.0     -- На каком расстоянии от центра ствола можно рубить
Config.merchantRangeMeters = 6.5 -- На каком расстоянии от прилавка доступна продажа

-- Инструменты (покупаются строго по порядку: 0 = Кулак, 1..6 = покупки)
Config.tools = {
	[0] = { id = "tool_0", name = "Кулак",          price = 0,     dmg = 1,   rate = 1.2, model = nil },
	[1] = { id = "tool_1", name = "Каменный топор", price = 70,    dmg = 3,   rate = 1.3, model = "axe_stone" },
	[2] = { id = "tool_2", name = "Железный топор", price = 210,   dmg = 8,   rate = 1.5, model = "axe_iron" },
	[3] = { id = "tool_3", name = "Рунный топор",   price = 630,   dmg = 20,  rate = 1.7, model = "axe_rune" },
	[4] = { id = "tool_4", name = "Двуручный",      price = 1890,  dmg = 45,  rate = 2.0, model = "axe_double" },
	[5] = { id = "tool_5", name = "Бензопила",      price = 5670,  dmg = 110, rate = 2.4, model = "chainsaw" },
	[6] = { id = "tool_6", name = "Бензопила про",  price = 12000, dmg = 260, rate = 2.8, model = "chainsaw_pro" },
}
Config.maxToolIndex = 6

-- Бобры (пассивная добыча в процентах от прочности текущей стадии, автопродажа)
Config.beaver = {
	price = 400,         -- Цена 1-го бобра: 400, 800, 1600, 3200, 6400
	grow = 2.0,
	pctPerSec = 0.0025,  -- 0.25% прочности текущей стадии в секунду на 1 бобра
	max = 5,
	ringRadiusMeters = 3.6, -- Радиус расстановки бобров вокруг ствола (с учётом корней)
	models = { "beaver_01", "beaver_02", "beaver_03" },
}

-- Тележка (разовая покупка — мгновенная автопродажа древесины)
Config.cart = {
	price = 2500,
}

-- Прокачка персонажа (фоновые апгрейды)
Config.speed = {
	step = 0.06,  -- +6% к скорости ударов за уровень
	cost = 120,
	grow = 1.55,
	max = 15,
}

Config.inv = {
	step = 25,    -- +25 вместимости инвентаря за уровень
	cost = 150,
	grow = 1.6,
	max = 10,
}

-- Параметры 360° круговой рубки (в стиле The Forest: 24 сектора × 6 мелких слоёв до тонкой шпильки)
Config.treeVisual = {
	radialSectors = 24,         -- 24 сектора по 15° (~0.58 м ширины) вокруг всего ствола
	radialLayers = 6,           -- 6 мелких V-слоёв глубины в каждом секторе (144 куска)
	chopYBotMeters = 1.30,      -- Верх пня trunk_stump_base (корни 100% ниже, кора не слетает)
	chopYMidMeters = 1.75,      -- Высота талии шпильки и оси падения
	chopYTopMeters = 2.20,      -- Низ падающего ствола trunk_upper_tall
	splitHeightMeters = 1.75,   -- Совместимость со старым режимом
	vplugMaxSlideMeters = 2.05, -- Совместимость со старым режимом
	maxStageLeanDeg = 3.0,      -- Наклон на стадиях 7..9 (+1° за стадию)
	fallDurationSec = 4.2,      -- Тяжёлое падение 23-метрового гиганта после слома шпильки
	fallAngleDeg = 85.0,
}

-- Тайминги отклика и анимаций (из oschuschenie-igry.md и animacii.md)
Config.feel = {
	cameraShakeDur = 0.06,
	cameraShakeAmp = 0.05,
	trunkSpringDeg = 0.5,
	trunkSpringDur = 0.08,
	chipCountMin = 3,
	chipCountMax = 5,
	chipLifetime = 0.6,
	maxActiveParticles = 20, -- Жёсткий лимит одновременных частиц для 30+ FPS на телефоне
	floatTextDur = 0.5,
	soundVolume = 0.5,       -- Громкость эффектов не выше 0.5
	soundPitchMin = 0.90,    -- Вариация тона ±10%
	soundPitchMax = 1.10,
	gnomeCooldownSec = 20,   -- Реплики гнома не чаще раза в 20 сек
}

-- Координаты ключевых зон сцены в метрах (из sborka-sceny-roblox.md)
-- wizard_sit уже встроен под пень 0.45 м с посохом на земле (y=0), поэтому Y = 0!
Config.sceneMeters = {
	tree = Vector3.new(0, 0, 0),
	camp = Vector3.new(12, 0, 7),
	shop = Vector3.new(-12, 0, 6),
	pondNW = Vector3.new(-11.5, 0, -12.2),
	pondNE = Vector3.new(12.6, 0, -10.6),
	gnomeSeat = Vector3.new(13.8, 0.0, 5.2), -- Точно совпадает с stump_seat (посох стоит на земле!)
	spawn = Vector3.new(0, 1.5, 11),         -- Игрок появляется лицом к дереву
}

-- 3 настроенных пресета времени суток (Рассвет / День / Ночь) — синхронизированы с place-sandbox.html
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

-- Реплики гнома-колдуна по событиям (короткие, с лёгкой ворчливостью)
Config.gnomeLines = {
	start = "Дерево само не упадёт.",
	first_tool = "Уже лучше. Продолжай.",
	stage_1 = "Хм. Неплохо для новичка.",
	stage_3 = "Ты упрямее, чем я думал.",
	first_beaver = "Бобры работают, пока ты отдыхаешь.",
	stage_7 = "Осталось немного. Не сдавайся.",
	finale = "Вот теперь ты лесоруб.",
}

-- Звуки из Roblox Toolbox (подставь свои rbxassetid:// в Studio — если пусто, звук тихо пропускается)
Config.sounds = {
	chop = {
		"", -- Тук вариант 1 (поиск в Toolbox: wood chop)
		"", -- Тук вариант 2
		"", -- Тук вариант 3
	},
	crack = "",   -- Треск при смене стадии 4+ (wood break)
	creak = "",   -- Скрип на 10-й стадии
	fall = "",    -- Громкое падение и удар о землю (impact)
	coin = "",    -- Продажа / покупка (coins)
	sparkle = "", -- Покупка апгрейда / появление бобра (sparkle)
}

-- Вспомогательные формулы (используются и на сервере, и в UI)
function Config.getStageMaxHp(stage: number): number
	local clamped = math.clamp(math.floor(stage), 1, Config.maxStage)
	return math.floor(Config.treeHpBase * (Config.treeHpMult ^ (clamped - 1)) + 0.5)
end

function Config.getBeaverPrice(currentBeavers: number): number
	return math.floor(Config.beaver.price * (Config.beaver.grow ^ currentBeavers) + 0.5)
end

function Config.getSpeedPrice(currentLvl: number): number
	return math.floor(Config.speed.cost * (Config.speed.grow ^ currentLvl) + 0.5)
end

function Config.getInvPrice(currentLvl: number): number
	return math.floor(Config.inv.cost * (Config.inv.grow ^ currentLvl) + 0.5)
end

function Config.getInvCapacity(invLvl: number): number
	return Config.invBase + invLvl * Config.inv.step
end

function Config.getEffectiveRate(toolIndex: number, speedLvl: number): number
	local tool = Config.tools[toolIndex] or Config.tools[0]
	return tool.rate * (1 + speedLvl * Config.speed.step)
end

function Config.getToolDamage(toolIndex: number): number
	local tool = Config.tools[toolIndex] or Config.tools[0]
	return tool.dmg
end

return Config
