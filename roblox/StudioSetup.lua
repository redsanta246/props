--[[
================================================================================
StudioSetup.lua — Автосборщик всей сцены в Roblox Studio за 1 клик!
================================================================================
КАК ПОЛЬЗОВАТЬСЯ НА ПК (займёт 3 минуты):
1. Открой файл roblox/GiantTree.rbxlx в Roblox Studio.
2. Импортируй нужные .glb файлы из папки props/ (File -> Import 3D, ОБЯЗАТЕЛЬНО
   выставь Scale Unit = Meter!). Импортируй прямо в Workspace.
3. Открой View -> Command Bar внизу Roblox Studio.
4. Скопируй ВЕСЬ этот скрипт целиком, вставь в Command Bar и нажми Enter.
5. Скрипт сам:
   • разложит шаблоны дерева, персонажей, эльфийской деревни и леса по ReplicatedStorage/Assets/;
   • соберёт главное гигантское дерево (круговая рубка 360° из 144 кусков + шпилька
     + ствол 23 м + 4 кроны + обхватной балкон + 2 фонаря на кронштейнах в FallingAssembly);
   • расставит лагерь, магазин (с 3 пьедесталами), 2 эльфийские арки-ворота на тропах
     и ровно посадит гнома на пень с посохом на земле;
   • построит 3-кольцевой Бесконечный Лес Великанов с эльфийской деревней на деревьях
     (Кольцо 1: 10 великанов, 7 террас, 4 домика, 3 беседки, 2 винтовые лестницы, 6 подвесных
     мостов без единого зазора; Кольцо 2: 20 дальних великанов; Кольцо 3: 12 стен горизонта 360°);
   • настроит тёплую закатную дымку Atmosphere, чтобы лес уходил в бесконечность!
6. Нажми Play (F5) — игра полностью собрана и работает!
================================================================================
]]

local CollectionService = game:GetService("CollectionService")
local Lighting = game:GetService("Lighting")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Workspace = game:GetService("Workspace")

local M2S = 1 / 0.28 -- 1 метр = 3.57142857 студов (Scale Unit = Meter)
local TIME_OF_DAY = "dawn" -- Варианты для теста в Studio: "dawn" (Рассвет), "day" (День), "night" (Ночь)

-- Точные значения локального minY (в метрах) для моделей, чья точка крепления — не низ (Y=0 = настил/кронштейн)
local RAW_ORIGIN_MIN_Y = {
	elf_wrap_balcony = -1.74,
	elf_rope_bridge = -0.83,
	elf_lantern_bracket = -0.52,
}

local function ensureFolder(parent, name)
	local f = parent:FindFirstChild(name)
	if f and f:IsA("Folder") then
		return f
	end
	f = Instance.new("Folder")
	f.Name = name
	f.Parent = parent
	return f
end

local assets = ensureFolder(ReplicatedStorage, "Assets")
local treesFolder = ensureFolder(assets, "Trees")
local charsFolder = ensureFolder(assets, "Characters")
local propsFolder = ensureFolder(assets, "Props")
local heroFolder = ensureFolder(Workspace, "Hero")
CollectionService:AddTag(heroFolder, "Hero")

local forestFolder = Workspace:FindFirstChild("EndlessForest")
if forestFolder then
	forestFolder:Destroy()
end
forestFolder = Instance.new("Folder")
forestFolder.Name = "EndlessForest"
forestFolder.Parent = Workspace
CollectionService:AddTag(forestFolder, "Hero")

-- Ищет импортированную модель по имени (без учёта регистра и суффикса .glb) в Workspace и ReplicatedStorage
local function findImported(stem)
	local lowerStem = string.lower(stem)
	local function matches(inst)
		if not (inst:IsA("Model") or inst:IsA("BasePart")) then
			return false
		end
		local n = string.lower(inst.Name):gsub("%.glb$", "")
		return n == lowerStem
	end

	for _, container in ipairs({ Workspace, treesFolder, charsFolder, propsFolder, ReplicatedStorage }) do
		for _, ch in ipairs(container:GetChildren()) do
			if matches(ch) then
				return ch
			end
		end
	end
	return nil
end

local function anchorAll(inst, canCollide)
	local function apply(p)
		p.Anchored = true
		if canCollide ~= nil then
			p.CanCollide = canCollide
		end
	end
	if inst:IsA("BasePart") then
		apply(inst)
	end
	for _, d in ipairs(inst:GetDescendants()) do
		if d:IsA("BasePart") then
			apply(d)
		end
	end
end

-- Растягивает клон вдоль локальной оси Z (для точной стыковки подвесных мостов elf_rope_bridge между террасами)
local function stretchModelZ(mdl, factorZ)
	if not factorZ or math.abs(factorZ - 1) <= 0.005 then
		return
	end
	local piv = mdl:GetPivot()
	for _, d in ipairs(mdl:GetDescendants()) do
		if d:IsA("BasePart") then
			local rel = piv:ToObjectSpace(d.CFrame)
			local pos = rel.Position
			local rot = rel - rel.Position
			d.Size = Vector3.new(d.Size.X, d.Size.Y, d.Size.Z * factorZ)
			d.CFrame = piv * CFrame.new(pos.X, pos.Y, pos.Z * factorZ) * rot
		end
	end
end

-- Ставит клон модели с точным выравниванием по земле (minY), верху (pinTop) или рабочему уровню (rawOriginMinY)
local function placeHero(template, name, posMeters, yawDeg, scaleFactor, parent, opts)
	opts = opts or {}
	local raw = template:Clone()
	local mdl
	if raw:IsA("Model") then
		mdl = raw
	else
		mdl = Instance.new("Model")
		raw.Parent = mdl
		mdl.PrimaryPart = raw
	end
	mdl.Name = name
	local sc = scaleFactor or 1
	if math.abs(sc - 1) > 0.001 then
		mdl:ScaleTo(mdl:GetScale() * sc)
	end
	if opts.scaleZ then
		stretchModelZ(mdl, opts.scaleZ / sc)
	end
	anchorAll(mdl, opts.canCollide ~= false)

	local targetPos = posMeters * M2S
	local cf = CFrame.new(targetPos) * CFrame.Angles(0, math.rad(yawDeg or 0), 0)
	mdl:PivotTo(cf)

	local bboxCF, bboxSize = mdl:GetBoundingBox()
	if opts.rawMinY then
		-- Выравниваем нижнюю точку ровно на targetY + rawMinY * sc (чтобы локальный Y=0 настила/кронштейна попал в targetY!)
		local botY = bboxCF.Position.Y - bboxSize.Y * 0.5
		local wantBotY = targetPos.Y + (opts.rawMinY * sc * M2S)
		mdl:PivotTo(mdl:GetPivot() + Vector3.new(0, wantBotY - botY, 0))
	elseif opts.pinTop then
		local topY = bboxCF.Position.Y + bboxSize.Y * 0.5
		mdl:PivotTo(mdl:GetPivot() + Vector3.new(0, targetPos.Y - topY, 0))
	else
		local botY = bboxCF.Position.Y - bboxSize.Y * 0.5
		mdl:PivotTo(mdl:GetPivot() + Vector3.new(0, targetPos.Y - botY, 0))
	end

	mdl.Parent = parent
	CollectionService:AddTag(mdl, "Hero")
	return mdl
end

local placedLog = {}
local missingLog = {}

-- 1. Переносим шаблоны дерева, персонажей, бесконечного леса и природы в ReplicatedStorage/Assets/
local treeTemplates = {
	"trunk_stump_base", "trunk_chop_ring", "trunk_upper_tall",
	"trunk_base", "trunk_base_vplug", "trunk_base_socket", "trunk_wedge_plug",
	"trunk_lower", "trunk_upper", "trunk_mid", "trunk_top", "canopy_cluster",
	"chip_debris", "debris_chips",
	"giant_bg_tree_01", "giant_bg_tree_02", "forest_backdrop_wall",
	"trunk_base_cut01", "trunk_base_cut02", "trunk_base_cut03", "trunk_base_cut04", "trunk_base_cut05",
	"trunk_base_cut06", "trunk_base_cut07", "trunk_base_cut08", "trunk_base_cut09", "trunk_base_cut10",
}
for _, tname in ipairs(treeTemplates) do
	local found = findImported(tname)
	if found and found.Parent ~= treesFolder then
		found.Name = tname
		found.Parent = treesFolder
	end
end

local charTemplates = { "beaver_01", "beaver_02", "beaver_03", "wizard_sit", "wizard_stand" }
for _, cname in ipairs(charTemplates) do
	local found = findImported(cname)
	if found and found.Parent ~= charsFolder then
		found.Name = cname
		found.Parent = charsFolder
	end
end

-- Переносим импортированную природу, эльфийские постройки и инструменты в ReplicatedStorage/Assets/Props
local naturePrefixes = {
	"boulder_", "rock_", "cliff_", "fallen_log", "hollow_log", "stump_hollow", "tree_young",
	"anthill_", "cave_burrow", "glow_flora", "glow_crystal", "forest_pond", "mossy_stone_bench",
	"berry_bush", "reeds_", "stepping_stones",
	"mushroom_", "fern", "bush", "grass_tuft", "flower_patch", "vine", "dead_branch",
	"leaves_pile", "sapling", "axe_", "chainsaw",
	"chopping_block", "chop_deck", "log_cart",
	"elf_wrap_balcony", "elf_house_tree", "elf_watchtower_pod",
	"elf_rope_bridge", "elf_lantern_bracket", "elf_spiral_stair", "elf_arch_gate",
	"elf_lamp_post", "elf_signpost", "firefly_jar_post", "elf_shrine_acorn",
}
for _, ch in ipairs(Workspace:GetChildren()) do
	if ch:IsA("Model") or ch:IsA("BasePart") then
		local low = string.lower(ch.Name):gsub("%.glb$", "")
		for _, pref in ipairs(naturePrefixes) do
			if string.sub(low, 1, #pref) == pref then
				ch.Name = low
				ch.Parent = propsFolder
				break
			end
		end
	end
end

-- 2. Собираем Workspace/TreeRoot (главное гигантское дерево 23 м + круговая рубка 360° + балкон и фонари в FallingAssembly)
local hasRadialTrunk = treesFolder:FindFirstChild("trunk_chop_ring")
	or treesFolder:FindFirstChild("trunk_stump_base")
local hasAnyTrunk = hasRadialTrunk
	or treesFolder:FindFirstChild("trunk_base_vplug")
	or treesFolder:FindFirstChild("trunk_base")
	or treesFolder:FindFirstChild("trunk_base_cut01")

if hasAnyTrunk then
	local oldRoot = Workspace:FindFirstChild("TreeRoot")
	if oldRoot then
		oldRoot:Destroy()
	end
	local treeRoot = Instance.new("Model")
	treeRoot.Name = "TreeRoot"
	treeRoot.Parent = Workspace
	CollectionService:AddTag(treeRoot, "Hero")

	local splitStuds = 1.75 * M2S
	local falling = Instance.new("Model")
	falling.Name = "FallingAssembly"
	falling.Parent = treeRoot

	local fallPivot = Instance.new("Part")
	fallPivot.Name = "FallPivot"
	fallPivot.Size = Vector3.new(1, 1, 1)
	fallPivot.CFrame = CFrame.new(0, splitStuds, 0)
	fallPivot.Transparency = 1
	fallPivot.CanCollide = false
	fallPivot.Anchored = true
	fallPivot.Parent = falling
	falling.PrimaryPart = fallPivot

	if hasRadialTrunk then
		local tplStump = treesFolder:FindFirstChild("trunk_stump_base")
		if tplStump then
			placeHero(tplStump, "trunk_stump_base", Vector3.new(0, 0, 0), 0, 1, treeRoot)
			table.insert(placedLog, "trunk_stump_base (0..1.30 м)")
		else
			table.insert(missingLog, "trunk_stump_base")
		end

		local tplRing = treesFolder:FindFirstChild("trunk_chop_ring")
		if tplRing then
			placeHero(tplRing, "trunk_chop_ring", Vector3.new(0, 1.30, 0), 0, 1, treeRoot)
			table.insert(placedLog, "trunk_chop_ring (24×6 + шпилька)")
		else
			table.insert(missingLog, "trunk_chop_ring")
		end

		local tplUpperTall = treesFolder:FindFirstChild("trunk_upper_tall")
		if tplUpperTall then
			placeHero(tplUpperTall, "trunk_upper_tall", Vector3.new(0, 2.20, 0), 0, 1, falling)
			table.insert(placedLog, "trunk_upper_tall (2.20..8 м)")
		else
			table.insert(missingLog, "trunk_upper_tall")
		end
	else
		local tplUpper = treesFolder:FindFirstChild("trunk_upper")
		if tplUpper then
			local up = placeHero(tplUpper, "trunk_upper", Vector3.new(0, 1.80, 0), 0, 1, falling)
			for _, d in ipairs(up:GetDescendants()) do
				if d:IsA("BasePart") then
					d.Transparency = 1
					d.CanCollide = false
				end
			end
			table.insert(placedLog, "trunk_upper (в FallingAssembly)")
		end

		for _, bname in ipairs({ "trunk_base_vplug", "trunk_base", "trunk_lower" }) do
			local tpl = treesFolder:FindFirstChild(bname)
			if tpl then
				placeHero(tpl, bname, Vector3.new(0, 0, 0), 0, 1, treeRoot)
				table.insert(placedLog, bname)
			end
		end
	end

	local tplMid = treesFolder:FindFirstChild("trunk_mid")
	if tplMid then
		placeHero(tplMid, "trunk_mid", Vector3.new(0, 8.0, 0), 0, 1, falling)
		table.insert(placedLog, "trunk_mid (Y=8 м)")
	else
		table.insert(missingLog, "trunk_mid")
	end

	local tplTop = treesFolder:FindFirstChild("trunk_top")
	if tplTop then
		placeHero(tplTop, "trunk_top", Vector3.new(0, 16.0, 0), 0, 1, falling)
		table.insert(placedLog, "trunk_top (Y=16 м)")
	else
		table.insert(missingLog, "trunk_top")
	end

	local tplCanopy = treesFolder:FindFirstChild("canopy_cluster")
	if tplCanopy then
		local canopySpecs = {
			{ pos = Vector3.new(2.5, 19.0, 1.5),  yaw = 0,   sc = 1.00 },
			{ pos = Vector3.new(-2.8, 20.0, 0.5), yaw = 40,  sc = 0.95 },
			{ pos = Vector3.new(0.5, 21.5, -2.5), yaw = 110, sc = 1.05 },
			{ pos = Vector3.new(-0.5, 22.0, 2.0), yaw = 200, sc = 0.90 },
		}
		for i, c in ipairs(canopySpecs) do
			placeHero(tplCanopy, "canopy_cluster_" .. i, c.pos, c.yaw, c.sc, falling, { canCollide = false })
		end
		table.insert(placedLog, "canopy_cluster ×4")
	else
		table.insert(missingLog, "canopy_cluster")
	end

	-- 2 фонаря на кронштейнах (Y=9.8) падают вместе со стволом (эльфийские балконы — на окружающих великанах Кольца 1!)
	local tplBrk = findImported("elf_lantern_bracket")
	if tplBrk then
		placeHero(tplBrk, "HeroLantern_Camp", Vector3.new(1.40, 9.8, 1.40), 45, 1.15, falling, {
			rawMinY = RAW_ORIGIN_MIN_Y.elf_lantern_bracket,
			canCollide = false,
		})
		placeHero(tplBrk, "HeroLantern_Shop", Vector3.new(-1.40, 9.8, 1.40), -45, 1.15, falling, {
			rawMinY = RAW_ORIGIN_MIN_Y.elf_lantern_bracket,
			canCollide = false,
		})
		table.insert(placedLog, "HeroLantern ×2 (вбиты в ствол)")
	end
else
	table.insert(missingLog, "trunk_chop_ring + trunk_stump_base + trunk_upper_tall")
end

-- 3. Расставляем Лагерь, Магазин, Просеку валки и 2 эльфийские арки-ворота на земле (Y = 0)
local heroLayout = {
	-- Круговой помост лесоруба с 3 безопасными сходнями, 6 фонарями и открытыми северными воротами валки!
	{ stem = "chop_deck_ring",  name = "ChopDeckRing", pos = Vector3.new(0, 0, 0), yaw = 0, scale = 1.0 },
	-- === СЕВЕРНАЯ ПРОСЕКА ВАЛКИ (-Z): 3 ложа валки, 2 лебёдки-якоря, 6 защитных барьеров ===
	{ stem = "timber_skid_cradle",   name = "SkidCradle_1",    pos = Vector3.new( 0.0, 0, -11.5), yaw =   0, scale = 1.05 },
	{ stem = "timber_skid_cradle",   name = "SkidCradle_2",    pos = Vector3.new( 0.0, 0, -17.2), yaw =   0, scale = 1.05 },
	{ stem = "timber_skid_cradle",   name = "SkidCradle_3",    pos = Vector3.new( 0.0, 0, -22.8), yaw =   0, scale = 1.05 },
	{ stem = "felling_winch_anchor", name = "FellingWinch_W",  pos = Vector3.new(-9.2, 0, -24.2), yaw =  21, scale = 1.08 },
	{ stem = "felling_winch_anchor", name = "FellingWinch_E",  pos = Vector3.new( 9.2, 0, -24.2), yaw = -21, scale = 1.08 },
	{ stem = "felling_barrier_sign", name = "FellingBar_W1",   pos = Vector3.new(-7.4, 0, -10.0), yaw = -90, scale = 1.00 },
	{ stem = "felling_barrier_sign", name = "FellingBar_W2",   pos = Vector3.new(-7.4, 0, -15.6), yaw = -90, scale = 1.00 },
	{ stem = "felling_barrier_sign", name = "FellingBar_W3",   pos = Vector3.new(-7.4, 0, -21.2), yaw = -90, scale = 1.00 },
	{ stem = "felling_barrier_sign", name = "FellingBar_E1",   pos = Vector3.new( 7.4, 0, -10.0), yaw =  90, scale = 1.00 },
	{ stem = "felling_barrier_sign", name = "FellingBar_E2",   pos = Vector3.new( 7.4, 0, -15.6), yaw =  90, scale = 1.00 },
	{ stem = "felling_barrier_sign", name = "FellingBar_E3",   pos = Vector3.new( 7.4, 0, -21.2), yaw =  90, scale = 1.00 },
	-- Лагерь лесоруба (+12, 0, +7)
	{ stem = "tent",            pos = Vector3.new(12.0, 0, 9.5),    yaw = 20 },
	{ stem = "campfire",        pos = Vector3.new(12.0, 0, 5.5),    yaw = 0 },
	{ stem = "stump_seat",      pos = Vector3.new(13.8, 0, 5.2),    yaw = 35 },
	{ stem = "workbench",       pos = Vector3.new(9.0, 0, 7.0),     yaw = -90 },
	{ stem = "woodpile",        pos = Vector3.new(15.0, 0, 7.6),    yaw = 90 },
	-- Магазин (-12, 0, +6)
	{ stem = "merchant_stand",  pos = Vector3.new(-12.0, 0, 6.0),   yaw = 90 },
	{ stem = "tool_stand",      pos = Vector3.new(-14.5, 0, 7.8),   yaw = 115 },
	{ stem = "sign_board",      pos = Vector3.new(-9.6, 0, 8.6),    yaw = 70 },
	{ stem = "log_pile_sale",   pos = Vector3.new(-15.0, 0, 4.2),   yaw = 0 },
	{ stem = "coin_pile",       pos = Vector3.new(-11.4, 0, 4.9),   yaw = 0 },
	-- Один рунный пьедестал улучшений у магазина (без дублей!)
	{ stem = "upgrade_pedestal", name = "UpgradePedestal", pos = Vector3.new(-9.8, 0, 3.6), yaw = 18 },
	-- 2 эльфийские арки-ворота: Южный вход (+21.5) и Дальний северный портал просеки (-36.5, за зоной кроны!)
	{ stem = "elf_arch_gate", name = "NorthArchGate", pos = Vector3.new(0, 0, -36.5), yaw = 0, scale = 1.25 },
	{ stem = "elf_arch_gate", name = "SouthArchGate", pos = Vector3.new(0, 0,  21.5), yaw = 0, scale = 1.05 },
	-- Фонарные столбы вдоль безопасных троп и у дальнего портала просеки
	{ stem = "elf_lamp_post", name = "LampPost_1", pos = Vector3.new( 6.4, 0,   6.8), yaw = -125, scale = 1.0 },
	{ stem = "elf_lamp_post", name = "LampPost_2", pos = Vector3.new(-6.4, 0,   6.6), yaw =  125, scale = 1.0 },
	{ stem = "elf_lamp_post", name = "LampPost_3", pos = Vector3.new( 9.2, 0,  10.2), yaw =  -55, scale = 0.95 },
	{ stem = "elf_lamp_post", name = "LampPost_4", pos = Vector3.new(-9.2, 0,   9.6), yaw =   60, scale = 0.95 },
	{ stem = "elf_lamp_post", name = "LampPost_5", pos = Vector3.new( 4.6, 0, -33.5), yaw = -110, scale = 1.05 },
	{ stem = "elf_lamp_post", name = "LampPost_6", pos = Vector3.new(-4.6, 0, -33.5), yaw =  110, scale = 1.05 },
	{ stem = "elf_lamp_post", name = "LampPost_7", pos = Vector3.new(-3.2, 0,  18.0), yaw =   75, scale = 1.0 },
	-- Указатель у спавна, столбики со светлячками и мшистые скамьи
	{ stem = "elf_signpost",      name = "SpawnSignpost",  pos = Vector3.new(  3.2, 0,   9.8), yaw =  -25, scale = 1.0 },
	{ stem = "firefly_jar_post",  name = "FireflyJar_1",   pos = Vector3.new( -9.6, 0, -13.2), yaw =   80, scale = 1.0 },
	{ stem = "firefly_jar_post",  name = "FireflyJar_2",   pos = Vector3.new(  9.6, 0, -13.2), yaw =  -80, scale = 1.0 },
	{ stem = "firefly_jar_post",  name = "FireflyJar_3",   pos = Vector3.new( 15.0, 0,   2.0), yaw = -115, scale = 1.0 },
	{ stem = "firefly_jar_post",  name = "FireflyJar_4",   pos = Vector3.new(-15.0, 0,  -1.4), yaw =  110, scale = 1.0 },
	{ stem = "mossy_stone_bench", name = "ForestBench_1",  pos = Vector3.new(  7.0, 0,  11.4), yaw =  -32, scale = 1.0 },
	{ stem = "mossy_stone_bench", name = "ForestBench_2",  pos = Vector3.new( -7.2, 0,  11.2), yaw =   34, scale = 1.0 },
	{ stem = "mossy_stone_bench", name = "PondBench_NE",   pos = Vector3.new( 11.6, 0,  -8.6), yaw = -142, scale = 0.95 },
	-- 2 лесных прудика с кувшинками (безопасно по флангам просеки!) и 4 кластера кристаллов
	{ stem = "forest_pond_lily",     name = "ForestPond_NW", pos = Vector3.new(-14.2, 0, -12.4), yaw =  28, scale = 1.15 },
	{ stem = "forest_pond_lily",     name = "ForestPond_NE", pos = Vector3.new( 14.4, 0, -11.2), yaw = -35, scale = 1.08 },
	{ stem = "glow_crystal_cluster", name = "Crystals_NW",   pos = Vector3.new(-17.0, 0, -14.0), yaw =  42, scale = 1.10 },
	{ stem = "glow_crystal_cluster", name = "Crystals_NE",   pos = Vector3.new( 17.0, 0, -12.4), yaw = -48, scale = 1.05 },
	{ stem = "glow_crystal_cluster", name = "Crystals_SW",   pos = Vector3.new(-16.8, 0,  12.2), yaw =  65, scale = 0.95 },
	{ stem = "glow_crystal_cluster", name = "Crystals_SE",   pos = Vector3.new( 16.8, 0,  13.2), yaw = -65, scale = 0.95 },
	-- Ровные каменные дорожки-ступеньки строго по центру 3 безопасных троп (Юг, Лагерь, Магазин)
	{ stem = "stepping_stones_01", name = "Stones_Camp", pos = Vector3.new( 8.2, 0,  4.75), yaw =  60, scale = 0.90 },
	{ stem = "stepping_stones_01", name = "Stones_Shop", pos = Vector3.new(-8.2, 0,  4.10), yaw = -63, scale = 0.90 },
	{ stem = "stepping_stones_01", name = "Stones_S1",   pos = Vector3.new( 0.0, 0,  10.8), yaw =   0, scale = 1.00 },
	{ stem = "stepping_stones_01", name = "Stones_S2",   pos = Vector3.new( 0.0, 0,  15.8), yaw = 180, scale = 1.00 },
	-- Сюжетные детали мира (безопасно вне зоны падения!)
	{ stem = "elf_shrine_acorn",     name = "AcornShrine",      pos = Vector3.new(-10.4, 0,  -5.8), yaw =  54, scale = 1.05 },
	{ stem = "log_cart_loaded",      name = "ShopLogCart",      pos = Vector3.new(-13.2, 0,  10.6), yaw = 145, scale = 1.00 },
	{ stem = "chopping_block_axe",   name = "CampChopBlock",    pos = Vector3.new( 11.2, 0,   2.8), yaw = -35, scale = 1.00 },
	{ stem = "hollow_log_mushrooms", name = "HollowLog_NW",     pos = Vector3.new(-11.4, 0, -17.8), yaw =  26, scale = 1.00 },
	{ stem = "hollow_log_mushrooms", name = "HollowLog_NE",     pos = Vector3.new( 11.6, 0, -17.6), yaw = -34, scale = 0.95 },
}

local movedOriginals = {}
for _, spec in ipairs(heroLayout) do
	local tpl = findImported(spec.stem)
	if tpl then
		local objName = spec.name or spec.stem
		local prev = heroFolder:FindFirstChild(objName)
		if prev then
			prev:Destroy()
		end
		local inst = placeHero(tpl, objName, spec.pos, spec.yaw, spec.scale or 1, heroFolder)
		-- Для помоста лесоруба отключаем грубый convex-hull самого MeshPart и ставим гладкую невидимую коллизию!
		if spec.stem == "chop_deck_ring" and inst then
			for _, d in ipairs(inst:GetDescendants()) do
				if d:IsA("BasePart") then
					d.CanCollide = false
				end
			end
		end
		movedOriginals[tpl] = spec.stem
		table.insert(placedLog, objName)
	else
		table.insert(missingLog, spec.stem)
	end
end

-- 3b. Гладкая физическая коллизия кругового помоста + 3 безопасных пандуса + 6 ночных PointLight + канаты лебёдок!
do
	local oldDeckCol = heroFolder:FindFirstChild("ChopDeckPhysicsAndLights")
	if oldDeckCol then oldDeckCol:Destroy() end
	local deckFolder = Instance.new("Folder")
	deckFolder.Name = "ChopDeckPhysicsAndLights"
	deckFolder.Parent = heroFolder

	local m2s = M2S
	local deckY = 0.98 * m2s
	local rMid = 3.64 * m2s
	local segW = 1.98 * m2s
	local segLen = 1.62 * m2s
	for k = 0, 15 do
		local ang = math.rad(k * 22.5)
		local p = Instance.new("Part")
		p.Name = "DeckWalk_" .. tostring(k)
		p.Size = Vector3.new(segLen, 0.16 * m2s, segW)
		p.CFrame = CFrame.new(math.sin(ang) * rMid, deckY - 0.08 * m2s, math.cos(ang) * rMid) * CFrame.Angles(0, ang, 0)
		p.Transparency = 1
		p.Anchored = true
		p.CanCollide = true
		p.Parent = deckFolder
	end

	-- 3 пологих пандуса (23°) точно по безопасным тропам: Юг (0°), Лагерь (+60°), Магазин (-63°). Север (180°) — просека валки!
	for idx, rdeg in ipairs({ 0, 60, -63 }) do
		local rad = math.rad(rdeg)
		local rCenter = 5.70 * m2s
		local rampRun = 2.30 * m2s
		local w = Instance.new("WedgePart")
		w.Name = "DeckRamp_" .. tostring(idx)
		w.Size = Vector3.new(1.85 * m2s, deckY, rampRun)
		-- У Roblox WedgePart тонкий спуск на -Z, а высокая стенка на +Z -> поворачиваем +Z к стволу (к помосту)!
		local pos = Vector3.new(math.sin(rad) * rCenter, deckY * 0.5, math.cos(rad) * rCenter)
		w.CFrame = CFrame.lookAt(pos, Vector3.new(0, deckY * 0.5, 0)) * CFrame.Angles(0, math.pi, 0)
		w.Transparency = 1
		w.Anchored = true
		w.CanCollide = true
		w.Parent = deckFolder
	end

	-- 6 тёплых ночных светильников над помостом (северные на ±134° оставляют чистый коридор для падающего ствола!)
	for idx, ldeg in ipairs({ 30, 96, 134, -134, -96, -31 }) do
		local rad = math.rad(ldeg)
		local bulb = Instance.new("Part")
		bulb.Name = "DeckLanternLight_" .. tostring(idx)
		bulb.Size = Vector3.new(0.4, 0.4, 0.4)
		bulb.Position = Vector3.new(math.sin(rad) * (3.65 * m2s), 2.60 * m2s, math.cos(rad) * (3.65 * m2s))
		bulb.Transparency = 1
		bulb.Anchored = true
		bulb.CanCollide = false
		bulb.Parent = deckFolder

		local light = Instance.new("PointLight")
		light.Color = Color3.fromRGB(255, 200, 114)
		light.Brightness = 2.1
		light.Range = 36
		light.Shadows = false
		light.Parent = bulb
	end

	-- 2 натянутых пеньковых каната оттяжки от верхнего пояса гиганта до лебёдок (±9.05, 1.12, -23.95)
	for rIdx, side in ipairs({ -1, 1 }) do
		local pA = Vector3.new(side * 1.35, 12.6, -1.10) * m2s
		local pB = Vector3.new(side * 9.05, 1.12, -23.95) * m2s
		local dist = (pB - pA).Magnitude
		local rope = Instance.new("Part")
		rope.Name = "FellingGuideRope_" .. tostring(rIdx)
		rope.Shape = Enum.PartType.Cylinder
		rope.Size = Vector3.new(dist, 0.12 * m2s, 0.12 * m2s)
		rope.CFrame = CFrame.lookAt((pA + pB) * 0.5, pB) * CFrame.Angles(0, math.pi * 0.5, 0)
		rope.Color = Color3.fromRGB(201, 166, 107)
		rope.Material = Enum.Material.Fabric
		rope.Anchored = true
		rope.CanCollide = false
		rope.Parent = deckFolder
	end

	-- Вытоптанный настил Северной просеки валки (-Z)
	local bed = Instance.new("Part")
	bed.Name = "FellingCorridorBed"
	bed.Size = Vector3.new(11.0 * m2s, 0.08 * m2s, 30.0 * m2s)
	bed.CFrame = CFrame.new(0, 0.02 * m2s, -19.5 * m2s)
	bed.Color = Color3.fromRGB(108, 87, 60)
	bed.Material = Enum.Material.Ground
	bed.Anchored = true
	bed.CanCollide = false
	bed.Parent = deckFolder

	table.insert(placedLog, "ChopDeckPhysicsAndLights (помост + 3 пандуса + 6 фонарей + канаты просеки)")
end

-- Убираем исходники Hero-моделей из корня Workspace в Assets/Props, чтобы не дублировались
for orig, stem in pairs(movedOriginals) do
	if orig.Parent == Workspace then
		orig.Name = stem
		orig.Parent = propsFolder
	end
end

-- Если импортировали настоящий merchant_stand, убираем временную заглушку
if heroFolder:FindFirstChild("merchant_stand") then
	local ph = heroFolder:FindFirstChild("PlaceholderMerchant")
	if ph then
		ph:Destroy()
	end
end

-- 4. Сажаем гнома-колдуна на stump_seat (13.8, 0, 5.2) лицом к дереву
local wizTpl = charsFolder:FindFirstChild("wizard_sit") or charsFolder:FindFirstChild("wizard_stand")
if wizTpl then
	local oldGnome = heroFolder:FindFirstChild("GnomeNPC")
	if oldGnome then
		oldGnome:Destroy()
	end
	local seatPos = Vector3.new(13.8, 0, 5.2)
	local wiz = placeHero(wizTpl, "GnomeNPC", seatPos, 0, 1, heroFolder)
	local posStuds = wiz:GetPivot().Position
	wiz:PivotTo(CFrame.lookAt(posStuds, Vector3.new(0, posStuds.Y, 0)))
	table.insert(placedLog, "GnomeNPC (на stump_seat, посох на земле)")
else
	table.insert(missingLog, "wizard_sit")
end

-- 5. Строим 3-кольцевой Бесконечный Лес Великанов + Эльфийскую деревню на деревьях (Workspace/EndlessForest)
local tplGiant1 = findImported("giant_bg_tree_01")
local tplGiant2 = findImported("giant_bg_tree_02") or tplGiant1
local tplWall = findImported("forest_backdrop_wall")
local tplBalc = findImported("elf_wrap_balcony")
local tplHouse = findImported("elf_house_tree")
local tplTower = findImported("elf_watchtower_pod")
local tplBridge = findImported("elf_rope_bridge")
local tplStair = findImported("elf_spiral_stair")
local tplBracket = findImported("elf_lantern_bracket")

-- Северная пара T0 и T9 раздвинута до ±16.2 м, открывая чистую ПРОСЕКУ ВАЛКИ на Север (-Z)!
local ring1Trees = {
	{ id = "T0", x = -16.2, z = -24.2, g = 2, rTrunk = 1.60, yaw = 18,  balcony = true,  building = "tower", stairYaw = 0,    lantern = true },
	{ id = "T1", x = -24.4, z = -11.4, g = 1, rTrunk = 1.48, yaw = 72,  balcony = true,  building = "house", stairYaw = nil,  lantern = true },
	{ id = "T2", x = -26.6, z =   4.7, g = 2, rTrunk = 1.60, yaw = 135, balcony = true,  building = "house", stairYaw = nil,  lantern = true },
	{ id = "T3", x = -18.7, z =  20.8, g = 1, rTrunk = 1.48, yaw = 205, balcony = false, building = nil,     stairYaw = nil,  lantern = true },
	{ id = "T4", x =  -7.8, z =  26.8, g = 2, rTrunk = 1.60, yaw = 260, balcony = false, building = nil,     stairYaw = nil,  lantern = false },
	{ id = "T5", x =   8.0, z =  26.8, g = 1, rTrunk = 1.48, yaw = 310, balcony = false, building = nil,     stairYaw = nil,  lantern = false },
	{ id = "T6", x =  22.1, z =  17.2, g = 2, rTrunk = 1.60, yaw = 42,  balcony = true,  building = "tower", stairYaw = nil,  lantern = true },
	{ id = "T7", x =  27.0, z =   0.9, g = 1, rTrunk = 1.48, yaw = 108, balcony = true,  building = "house", stairYaw = -90,  lantern = false },
	{ id = "T8", x =  23.6, z = -13.8, g = 2, rTrunk = 1.60, yaw = 164, balcony = true,  building = "house", stairYaw = nil,  lantern = true },
	{ id = "T9", x =  16.2, z = -24.2, g = 1, rTrunk = 1.48, yaw = 230, balcony = true,  building = "tower", stairYaw = nil,  lantern = true },
}

-- Два крыла мостов (западное T2↔T1↔T0 и восточное T9↔T8↔T7↔T6) — НЕ пересекают северную просеку падения!
local ring1Bridges = { { 3, 2 }, { 2, 1 }, { 10, 9 }, { 9, 8 }, { 8, 7 } }

local forestCount = 0
local BALCONY_Y = 11.8
local BALCONY_SCALE = 1.12

if tplGiant1 then
	-- Кольцо 1: 10 великанов + обустроенная эльфийская деревня
	for _, t in ipairs(ring1Trees) do
		local dist = math.sqrt(t.x * t.x + t.z * t.z)
		local ux, uz = -t.x / dist, -t.z / dist
		local inYaw = math.deg(math.atan2(ux, uz))
		local gTpl = (t.g == 2) and tplGiant2 or tplGiant1

		placeHero(gTpl, "Giant_" .. t.id, Vector3.new(t.x, 0, t.z), t.yaw, 1.0, forestFolder)
		forestCount += 1

		if t.balcony and tplBalc then
			placeHero(tplBalc, "Balcony_" .. t.id, Vector3.new(t.x, BALCONY_Y, t.z), inYaw, BALCONY_SCALE, forestFolder, {
				rawMinY = RAW_ORIGIN_MIN_Y.elf_wrap_balcony,
			})
			forestCount += 1
		end

		if t.building == "house" and tplHouse then
			placeHero(tplHouse, "ElfHouse_" .. t.id, Vector3.new(t.x + ux * 2.48, BALCONY_Y, t.z + uz * 2.48), inYaw, 0.78, forestFolder)
			forestCount += 1
		elseif t.building == "tower" and tplTower then
			placeHero(tplTower, "ElfTower_" .. t.id, Vector3.new(t.x + ux * 2.45, BALCONY_Y, t.z + uz * 2.45), inYaw, 0.72, forestFolder)
			forestCount += 1
		end

		if t.stairYaw ~= nil and tplStair then
			placeHero(tplStair, "SpiralStair_" .. t.id, Vector3.new(t.x, 0, t.z), t.stairYaw, BALCONY_Y / 12.0, forestFolder)
			forestCount += 1
		end

		if t.lantern and tplBracket then
			placeHero(tplBracket, "TrunkLantern_" .. t.id, Vector3.new(t.x + ux * t.rTrunk, 4.8, t.z + uz * t.rTrunk), inYaw, 1.05, forestFolder, {
				rawMinY = RAW_ORIGIN_MIN_Y.elf_lantern_bracket,
				canCollide = false,
			})
			forestCount += 1
		end
	end

	-- Подвесные эльфийские мосты между соседними балконами (стыковка без зазоров!)
	if tplBridge then
		local anchorR = 3.35
		for _, pair in ipairs(ring1Bridges) do
			local a = ring1Trees[pair[1]]
			local b = ring1Trees[pair[2]]
			local dx, dz = b.x - a.x, b.z - a.z
			local d = math.sqrt(dx * dx + dz * dz)
			local span = math.max(4.0, d - anchorR * 2)
			placeHero(tplBridge, "Bridge_" .. a.id .. "_" .. b.id, Vector3.new((a.x + b.x) * 0.5, BALCONY_Y, (a.z + b.z) * 0.5), math.deg(math.atan2(dx, dz)), 1.0, forestFolder, {
				scaleZ = span / 14.0,
				rawMinY = RAW_ORIGIN_MIN_Y.elf_rope_bridge,
			})
			forestCount += 1
		end
	end

	-- Кольцо 2: дальние великаны второго эшелона (R = 37.5..47 м, чистая долина за северной просекой!)
	local rng = Random.new(42)
	local nRing2 = 20
	for i = 0, nRing2 - 1 do
		local a2 = (i / nRing2) * math.pi * 2 + 0.31 + (rng:NextNumber() - 0.5) * 0.14
		local r2 = 37.5 + rng:NextNumber() * 9.5
		local x2, z2 = math.sin(a2) * r2, math.cos(a2) * r2
		if not (math.abs(x2) < 12.5 and z2 < -15.0) then
			local gTpl = (i % 2 == 0) and tplGiant2 or tplGiant1
			local sc2 = 1.06 + rng:NextNumber() * 0.24
			placeHero(gTpl, "Ring2Giant_" .. (i + 1), Vector3.new(x2, 0, z2), rng:NextInteger(0, 359), sc2, forestFolder, {
				canCollide = false,
			})
			forestCount += 1
			if (i % 5 == 1) and tplBalc then
				placeHero(tplBalc, "Ring2Balcony_" .. (i + 1), Vector3.new(x2, 13.8 * sc2, z2), rng:NextInteger(0, 359), 1.12 * sc2, forestFolder, {
					rawMinY = RAW_ORIGIN_MIN_Y.elf_wrap_balcony,
					canCollide = false,
				})
				forestCount += 1
			end
		end
	end
else
	table.insert(missingLog, "giant_bg_tree_01 / giant_bg_tree_02")
end

-- Кольцо 3: 12 вогнутых стен леса на горизонте (R = 54 м, полное 360° закрытие горизонта!)
if tplWall then
	local nWalls = 12
	for w = 0, nWalls - 1 do
		local aw = (w / nWalls) * math.pi * 2
		local rw = 54.0
		placeHero(tplWall, "HorizonWall_" .. (w + 1), Vector3.new(math.sin(aw) * rw, 0, math.cos(aw) * rw), math.deg(aw), 1.24, forestFolder, {
			canCollide = false,
		})
		forestCount += 1
	end
else
	table.insert(missingLog, "forest_backdrop_wall")
end

if forestCount > 0 then
	table.insert(placedLog, string.format("EndlessForest + Эльфийская деревня (%d объектов)", forestCount))
end

-- 6. Атмосфера и освещение под выбранное время суток (TIME_OF_DAY = "dawn" | "day" | "night")
local TOD_PRESETS = {
	dawn = {
		clockTime = 6.3, brightness = 2.1, outdoor = Color3.fromRGB(122, 98, 92),
		density = 0.30, offset = 0.14, color = Color3.fromRGB(220, 150, 116), decay = Color3.fromRGB(148, 92, 74), haze = 1.5,
	},
	day = {
		clockTime = 13.5, brightness = 2.6, outdoor = Color3.fromRGB(118, 136, 128),
		density = 0.22, offset = 0.20, color = Color3.fromRGB(168, 208, 228), decay = Color3.fromRGB(110, 156, 186), haze = 0.8,
	},
	night = {
		clockTime = 22.8, brightness = 0.85, outdoor = Color3.fromRGB(36, 56, 92),
		density = 0.34, offset = 0.10, color = Color3.fromRGB(22, 38, 68), decay = Color3.fromRGB(12, 22, 42), haze = 1.8,
	},
}
local preset = TOD_PRESETS[TIME_OF_DAY] or TOD_PRESETS.dawn
Lighting.ClockTime = preset.clockTime
Lighting.Brightness = preset.brightness
Lighting.OutdoorAmbient = preset.outdoor
Lighting.GlobalShadows = true
local atmo = Lighting:FindFirstChildOfClass("Atmosphere")
if not atmo then
	atmo = Instance.new("Atmosphere")
	atmo.Parent = Lighting
end
atmo.Density = preset.density
atmo.Offset = preset.offset
atmo.Color = preset.color
atmo.Decay = preset.decay
atmo.Glare = (TIME_OF_DAY == "night") and 0.05 or 0.15
atmo.Haze = preset.haze

print("====================================================================")
print(string.format("[StudioSetup] Режим освещения: %s | Расставлено групп и объектов: %d", TIME_OF_DAY, #placedLog))
if #placedLog > 0 then
	print("  ✅ " .. table.concat(placedLog, ", "))
end
if #missingLog > 0 then
	print("  ⚠️ Не найдены (доимпортируй .glb при желании): " .. table.concat(missingLog, ", "))
end
print("[StudioSetup] Готово! Нажимай Play (F5) и проверяй бесконечный лес и деревню.")
print("====================================================================")
