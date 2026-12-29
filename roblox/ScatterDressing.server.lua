--[[
================================================================================
ScatterDressing.server.lua — Процедурная расстановка декора для Roblox Studio
================================================================================
Обновлено под проект «Гигантское дерево»:
  1. Пропорциональные квоты по записям + подробный отчёт «запрошено / поставлено»
     (последние записи не обнуляются при упирании в max_instances).
  2. Масштабирование строго через Model:ScaleTo (одиночные MeshPart/BasePart
     оборачиваются в Model, чтобы не ломать габариты).
  3. CastShadow = false для лёгкой растительности (трава, цветы, листья, камыш,
     папоротник, грибы) — стабильные 30+ FPS на телефоне.
  4. Вершинные цвета GLB сохраняются неискажёнными (apply_palette_tint = false).
  5. Точные exclusion_zones из sborka-sceny-roblox.md (метры -> студы).
  6. Автоподхват всех вариаций E2 (rock_small_02..05, grass_tuft_02..05 и т.д.).
================================================================================
]]

local Workspace = game:GetService("Workspace")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CollectionService = game:GetService("CollectionService")
local InsertService = game:GetService("InsertService")

local METERS_TO_STUDS = 1 / 0.28 -- 1 студ = 0.28 м (Scale Unit = Meter)

--------------------------------------------------------------------------------
-- КОНФИГУРАЦИЯ
--------------------------------------------------------------------------------

local CONFIG = {
	-- Точка у основания главного дерева (центр кольца расстановки)
	center = Vector3.new(0, 0, 0),

	-- Кольцо расстановки в студах (~8..55 м от дерева)
	min_radius = 7 * METERS_TO_STUDS,
	radius = 52 * METERS_TO_STUDS,

	-- Минимальное расстояние между центрами соседних объектов (в студах)
	min_distance = 3.2,

	-- Жёсткий предел числа расставленных объектов (защита FPS на мобильных)
	max_instances = 900,

	-- Подкрашивать ли модели цветом из палитры (false сохраняет родные вершинные цвета GLB)
	apply_palette_tint = false,
	hue_shift = 0.03,

	-- Сколько раз пытаться подобрать свободную точку для одного объекта
	max_attempts = 25,

	-- Прижимать объекты к земле лучом сверху вниз
	raycast_ground = true,
	raycast_height = 120,

	-- Имя папки в Workspace, куда складывается декор
	folder_name = "Dressing",

	-- Зоны исключения строго по sborka-sceny-roblox.md (координаты в метрах * METERS_TO_STUDS)
	exclusion_zones = {
		{ name = "MainTreeTrunk",  center = Vector3.new(0, 0, 0) * METERS_TO_STUDS,   radius = 7.5 * METERS_TO_STUDS },
		{ name = "LumberjackCamp", center = Vector3.new(12, 0, 7) * METERS_TO_STUDS,  radius = 6.5 * METERS_TO_STUDS },
		{ name = "MerchantShop",   center = Vector3.new(-12, 0, 6) * METERS_TO_STUDS, radius = 6.5 * METERS_TO_STUDS },
		{ name = "LogBridge",      center = Vector3.new(9, 0, -8) * METERS_TO_STUDS,  radius = 4.5 * METERS_TO_STUDS },
		{ name = "SpawnClearing",  center = Vector3.new(0, 0, 11) * METERS_TO_STUDS,  radius = 4.0 * METERS_TO_STUDS },
	},

	-- Список типов декора: models поддерживает несколько вариаций (выбираются случайно)
	entries = {
		{
			name = "Мшистый валун",
			models = { "Assets/Props/boulder_mossy", "Props/Nature/boulder_mossy" },
			count = 14,
			min_scale = 0.85,
			max_scale = 1.35,
			category = "rock",
		},
		{
			name = "Крупный камень",
			models = { "Assets/Props/rock_large", "Props/Nature/rock_large" },
			count = 20,
			min_scale = 0.8,
			max_scale = 1.3,
			category = "rock",
		},
		{
			name = "Маленький камень",
			models = {
				"Assets/Props/rock_small", "Assets/Props/rock_small_02", "Assets/Props/rock_small_03",
				"Assets/Props/rock_small_04", "Assets/Props/rock_small_05",
				"Props/Nature/rock_small", "Props/Nature/rock_small_02", "Props/Nature/rock_small_03",
				"Props/Nature/rock_small_04", "Props/Nature/rock_small_05",
			},
			count = 45,
			min_scale = 0.7,
			max_scale = 1.25,
			category = "rock",
		},
		{
			name = "Бревно с мхом",
			models = {
				"Assets/Props/fallen_log_mossy_01", "Assets/Props/fallen_log_mossy_02", "Assets/Props/fallen_log_mossy_03",
				"Props/Nature/fallen_log_mossy_01", "Props/Nature/fallen_log_mossy_02", "Props/Nature/fallen_log_mossy_03",
				"Props/Tree/fallen_log",
			},
			count = 10,
			min_scale = 0.85,
			max_scale = 1.2,
			category = "trunk",
		},
		{
			name = "Молодое дерево",
			models = {
				"Assets/Props/tree_young_01", "Assets/Props/tree_young_02", "Assets/Props/tree_young_03",
				"Props/Nature/tree_young_01", "Props/Nature/tree_young_02", "Props/Nature/tree_young_03",
				"Props/Nature/sapling",
			},
			count = 22,
			min_scale = 0.85,
			max_scale = 1.25,
			category = "trunk",
		},
		{
			name = "Куст",
			models = {
				"Assets/Props/bush", "Assets/Props/bush_02", "Assets/Props/bush_03",
				"Assets/Props/berry_bush_01", "Assets/Props/berry_bush_02",
				"Props/Nature/bush", "Props/Nature/bush_02", "Props/Nature/bush_03",
			},
			count = 40,
			min_scale = 0.8,
			max_scale = 1.3,
			category = "foliage",
		},
		{
			name = "Папоротник",
			models = {
				"Assets/Props/fern", "Assets/Props/fern_02", "Assets/Props/fern_03",
				"Props/Nature/fern", "Props/Nature/fern_02", "Props/Nature/fern_03",
			},
			count = 65,
			min_scale = 0.75,
			max_scale = 1.3,
			category = "fern",
		},
		{
			name = "Пучок травы",
			models = {
				"Assets/Props/grass_tuft", "Assets/Props/grass_tuft_02", "Assets/Props/grass_tuft_03",
				"Assets/Props/grass_tuft_04", "Assets/Props/grass_tuft_05",
				"Props/Nature/grass_tuft", "Props/Nature/grass_tuft_02", "Props/Nature/grass_tuft_03",
				"Props/Nature/grass_tuft_04", "Props/Nature/grass_tuft_05",
			},
			count = 160,
			min_scale = 0.7,
			max_scale = 1.35,
			category = "grass",
		},
		{
			name = "Цветы",
			models = {
				"Assets/Props/flower_patch", "Assets/Props/flower_patch_02",
				"Assets/Props/flower_patch_03", "Assets/Props/flower_patch_04",
				"Props/Nature/flower_patch", "Props/Nature/flower_patch_02",
				"Props/Nature/flower_patch_03", "Props/Nature/flower_patch_04",
			},
			count = 65,
			min_scale = 0.8,
			max_scale = 1.25,
			category = "flower",
		},
		{
			name = "Куча листьев",
			models = {
				"Assets/Props/leaves_pile", "Assets/Props/leaves_pile_02",
				"Props/Nature/leaves_pile", "Props/Nature/leaves_pile_02",
			},
			count = 45,
			min_scale = 0.8,
			max_scale = 1.4,
			category = "leaves",
		},
		{
			name = "Камыш",
			models = {
				"Assets/Props/reeds_01", "Assets/Props/reeds_02", "Assets/Props/reeds_03",
				"Props/Nature/reeds_01", "Props/Nature/reeds_02", "Props/Nature/reeds_03",
			},
			count = 35,
			min_scale = 0.8,
			max_scale = 1.25,
			category = "reeds",
		},
		{
			name = "Группа грибов",
			models = {
				"Assets/Props/mushroom_cluster", "Assets/Props/mushroom_cluster_02", "Assets/Props/mushroom_cluster_03",
				"Props/Nature/mushroom_cluster", "Props/Nature/mushroom_cluster_02", "Props/Nature/mushroom_cluster_03",
			},
			count = 35,
			min_scale = 0.75,
			max_scale = 1.25,
			category = "mushroom",
		},
		{
			name = "Светящийся гриб",
			models = {
				"Assets/Props/mushroom_glow", "Assets/Props/glow_flora_01",
				"Props/Nature/mushroom_glow", "Props/Nature/glow_flora_01",
			},
			count = 18,
			min_scale = 0.8,
			max_scale = 1.2,
			category = "mushroom",
		},
	},
}

--------------------------------------------------------------------------------
-- КАТЕГОРИИ КОЛЛИЗИЙ И ТЕНЕЙ (оптимизация под мобильный FPS)
--------------------------------------------------------------------------------

local COLLIDABLE_CATEGORIES = {
	rock = true,
	boulder = true,
	stone = true,
	trunk = true,
	log = true,
	stump = true,
	tree = true,
}

-- У мелкой растительности отключаем CastShadow, чтобы не съедать кадры на телефонах
local NO_SHADOW_CATEGORIES = {
	grass = true,
	flower = true,
	leaves = true,
	reeds = true,
	fern = true,
	mushroom = true,
}

--------------------------------------------------------------------------------
-- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
--------------------------------------------------------------------------------

local function isHero(instance)
	local current = instance
	while current and current ~= game do
		if current.Name == "Hero" or CollectionService:HasTag(current, "Hero") then
			return true
		end
		current = current.Parent
	end
	return false
end

local function getOrCreateWorldSeed()
	local existing = Workspace:GetAttribute("WorldSeed")
	if type(existing) == "number" and existing == existing then
		return math.floor(existing)
	end
	local generated = Random.new():NextInteger(1, 2147483647)
	Workspace:SetAttribute("WorldSeed", generated)
	return generated
end

local function isInExclusionZone(x, z)
	for _, zone in ipairs(CONFIG.exclusion_zones) do
		local dx = x - zone.center.X
		local dz = z - zone.center.Z
		if (dx * dx + dz * dz) <= (zone.radius * zone.radius) then
			return true
		end
	end
	return false
end

local function createSpatialGrid(minDistance)
	local cellSize = math.max(minDistance, 0.1)
	local minDistSq = minDistance * minDistance
	local cells = {}
	local grid = {}

	function grid:isClear(x, z)
		local cx = math.floor(x / cellSize)
		local cz = math.floor(z / cellSize)
		for dx = -1, 1 do
			local row = cells[cx + dx]
			if row then
				for dz = -1, 1 do
					local bucket = row[cz + dz]
					if bucket then
						for _, point in ipairs(bucket) do
							local px = x - point.x
							local pz = z - point.z
							if (px * px + pz * pz) < minDistSq then
								return false
							end
						end
					end
				end
			end
		end
		return true
	end

	function grid:insert(x, z)
		local cx = math.floor(x / cellSize)
		local cz = math.floor(z / cellSize)
		local row = cells[cx]
		if not row then
			row = {}
			cells[cx] = row
		end
		local bucket = row[cz]
		if not bucket then
			bucket = {}
			row[cz] = bucket
		end
		table.insert(bucket, { x = x, z = z })
	end

	return grid
end

local function resolveSingleTemplate(modelRef, templateCache, loadedContainers)
	local cacheKey = tostring(modelRef)
	if templateCache[cacheKey] ~= nil then
		return templateCache[cacheKey] or nil
	end

	local template = nil
	local assetId = nil
	if type(modelRef) == "number" then
		assetId = math.floor(modelRef)
	elseif type(modelRef) == "string" then
		local idStr = string.match(modelRef, "^rbxassetid://(%d+)$") or string.match(modelRef, "^(%d+)$")
		if idStr then
			assetId = tonumber(idStr)
		end
	end

	if assetId then
		local ok, container = pcall(function()
			return InsertService:LoadAsset(assetId)
		end)
		if ok and container then
			table.insert(loadedContainers, container)
			local children = container:GetChildren()
			if #children == 1 and (children[1]:IsA("Model") or children[1]:IsA("BasePart")) then
				template = children[1]
			else
				template = container
			end
		end
	elseif type(modelRef) == "string" then
		local segments = string.split(modelRef, "/")
		local startIndex = if segments[1] == "ReplicatedStorage" then 2 else 1
		local current = ReplicatedStorage
		for i = startIndex, #segments do
			local seg = segments[i]
			if seg ~= "" then
				current = current:FindFirstChild(seg)
				if not current then
					break
				end
			end
		end
		if current and (current:IsA("Model") or current:IsA("BasePart")) then
			template = current
		end
	end

	if template and isHero(template) then
		template = nil
	end

	templateCache[cacheKey] = template or false
	return template
end

-- Собирает все найденные шаблоны вариаций для одной записи entry
local function resolveEntryTemplates(entry, templateCache, loadedContainers)
	local found = {}
	local seen = {}
	local refs = entry.models or (if entry.model then { entry.model } else {})
	for _, ref in ipairs(refs) do
		local tpl = resolveSingleTemplate(ref, templateCache, loadedContainers)
		if tpl and not seen[tpl] then
			seen[tpl] = true
			table.insert(found, tpl)
		end
	end
	return found
end

local function pickColorFromPalette(palette, rng)
	if not CONFIG.apply_palette_tint or not palette or #palette == 0 then
		return nil
	end
	local baseColor = palette[rng:NextInteger(1, #palette)]
	local h, s, v = baseColor:ToHSV()
	local maxShift = CONFIG.hue_shift or 0.03
	local shiftedHue = (h + rng:NextNumber(-maxShift, maxShift)) % 1
	return Color3.fromHSV(shiftedHue, s, v)
end

-- ПРАВКА №2: Масштабируем строго через Model:ScaleTo (одиночные части оборачиваются в Model)
local function cloneAsModelAndScale(template, scale, name)
	local rawClone = template:Clone()
	if not rawClone then
		return nil
	end

	local model
	if rawClone:IsA("Model") then
		model = rawClone
	else
		model = Instance.new("Model")
		rawClone.Parent = model
		if rawClone:IsA("BasePart") then
			model.PrimaryPart = rawClone
		end
	end
	model.Name = name

	local currentScale = model:GetScale()
	local targetScale = math.max(0.05, currentScale * scale)
	model:ScaleTo(targetScale)
	return model
end

local function getLowestY(model)
	local bboxCFrame, bboxSize = model:GetBoundingBox()
	if bboxSize.Y > 0 then
		return bboxCFrame.Position.Y - bboxSize.Y * 0.5
	end
	return model:GetPivot().Position.Y
end

-- ПРАВКА №3: Выставляем Anchored, CanCollide и CastShadow = false для травы/цветов/листьев/камыша
local function configureCloneParts(model, color, canCollide, castShadow)
	for _, descendant in ipairs(model:GetDescendants()) do
		if descendant:IsA("BasePart") and not isHero(descendant) then
			descendant.Anchored = true
			descendant.CanCollide = canCollide
			descendant.CastShadow = castShadow
			if color then
				descendant.Color = color
			end
		end
	end
end

local function prepareScatterFolder()
	local folder = Workspace:FindFirstChild(CONFIG.folder_name)
	if folder then
		if isHero(folder) then
			folder = Instance.new("Folder")
			folder.Name = CONFIG.folder_name .. "_Generated"
			folder.Parent = Workspace
			return folder
		end
		for _, child in ipairs(folder:GetChildren()) do
			if not isHero(child) then
				child:Destroy()
			end
		end
		return folder
	end
	folder = Instance.new("Folder")
	folder.Name = CONFIG.folder_name
	folder.Parent = Workspace
	return folder
end

local function buildGroundRaycastParams(scatterFolder)
	local excluded = { scatterFolder }
	local seen = { [scatterFolder] = true }

	for _, heroInst in ipairs(CollectionService:GetTagged("Hero")) do
		if not seen[heroInst] then
			seen[heroInst] = true
			table.insert(excluded, heroInst)
		end
	end
	for _, nameToSkip in ipairs({ "Hero", "TreeRoot", "Beavers" }) do
		local obj = Workspace:FindFirstChild(nameToSkip)
		if obj and not seen[obj] then
			seen[obj] = true
			table.insert(excluded, obj)
		end
	end

	local params = RaycastParams.new()
	params.FilterType = Enum.RaycastFilterType.Exclude
	params.FilterDescendantsInstances = excluded
	params.IgnoreWater = true
	return params
end

local function sampleGroundY(x, z, raycastParams)
	if not CONFIG.raycast_ground then
		return CONFIG.center.Y
	end
	local origin = Vector3.new(x, CONFIG.center.Y + CONFIG.raycast_height, z)
	local direction = Vector3.new(0, -(CONFIG.raycast_height * 2), 0)
	local result = Workspace:Raycast(origin, direction, raycastParams)
	return if result then result.Position.Y else CONFIG.center.Y
end

--------------------------------------------------------------------------------
-- ОСНОВНАЯ ЛОГИКА РАССТАНОВКИ (С ПРАВКОЙ №1: КВОТЫ + ОТЧЁТ)
--------------------------------------------------------------------------------

local function runScatterDressing()
	local seed = getOrCreateWorldSeed()
	local rng = Random.new(seed)

	local scatterFolder = prepareScatterFolder()
	local raycastParams = buildGroundRaycastParams(scatterFolder)
	local spatialGrid = createSpatialGrid(CONFIG.min_distance)

	local templateCache = {}
	local loadedContainers = {}

	-- 1. Собираем доступные шаблоны и считаем квоты для каждой записи
	local activeEntries = {}
	local totalRequested = 0
	for _, entry in ipairs(CONFIG.entries) do
		local templates = resolveEntryTemplates(entry, templateCache, loadedContainers)
		local req = math.max(math.floor(entry.count or 0), 0)
		table.insert(activeEntries, {
			entry = entry,
			templates = templates,
			requested = req,
			quota = 0,
			placed = 0,
		})
		if #templates > 0 then
			totalRequested += req
		end
	end

	if totalRequested == 0 then
		print("[ScatterDressing] В ReplicatedStorage пока нет импортированных моделей природы — декор пропущен (это нормально до импорта .glb).")
		return
	end

	-- ПРАВКА №1: Пропорциональные квоты, если суммарный запрос превышает max_instances
	local quotaScale = if totalRequested > CONFIG.max_instances then (CONFIG.max_instances / totalRequested) else 1.0
	local assigned = 0
	for _, item in ipairs(activeEntries) do
		if #item.templates > 0 and item.requested > 0 then
			local q = math.max(1, math.floor(item.requested * quotaScale + 0.5))
			if assigned + q > CONFIG.max_instances then
				q = math.max(0, CONFIG.max_instances - assigned)
			end
			item.quota = q
			assigned += q
		end
	end

	local rMin = math.max(CONFIG.min_radius or 3, 0)
	local rMax = math.max(CONFIG.radius or 180, rMin)
	local rMinSq = rMin * rMin
	local rMaxSq = rMax * rMax

	local placedTotal = 0

	for _, item in ipairs(activeEntries) do
		local entry = item.entry
		local templates = item.templates
		if #templates == 0 or item.quota <= 0 then
			continue
		end

		local minScale = entry.min_scale or 1
		local maxScale = entry.max_scale or minScale
		if maxScale < minScale then
			minScale, maxScale = maxScale, minScale
		end

		local catKey = string.lower(tostring(entry.category or ""))
		local canCollide = COLLIDABLE_CATEGORIES[catKey] == true
		local castShadow = not (NO_SHADOW_CATEGORIES[catKey] == true)

		for i = 1, item.quota do
			if placedTotal >= CONFIG.max_instances then
				break
			end

			local chosenX = nil
			local chosenZ = nil
			for _ = 1, CONFIG.max_attempts do
				local r = math.sqrt(rng:NextNumber(rMinSq, rMaxSq))
				local theta = rng:NextNumber(0, math.pi * 2)
				local x = CONFIG.center.X + math.cos(theta) * r
				local z = CONFIG.center.Z + math.sin(theta) * r
				if not isInExclusionZone(x, z) and spatialGrid:isClear(x, z) then
					chosenX = x
					chosenZ = z
					break
				end
			end

			if chosenX and chosenZ then
				local tpl = templates[rng:NextInteger(1, #templates)]
				local baseName = (entry.name and entry.name ~= "Hero") and entry.name or "Decor"
				local scale = rng:NextNumber(minScale, maxScale)
				local model = cloneAsModelAndScale(tpl, scale, string.format("%s_%d", baseName, i))
				if model then
					local yawRad = math.rad(rng:NextNumber(0, 360))
					local groundY = sampleGroundY(chosenX, chosenZ, raycastParams)
					model:PivotTo(CFrame.new(chosenX, groundY, chosenZ) * CFrame.Angles(0, yawRad, 0))

					local lowestY = getLowestY(model)
					local yOffset = groundY - lowestY
					if math.abs(yOffset) > 0.001 then
						model:PivotTo(model:GetPivot() + Vector3.new(0, yOffset, 0))
					end

					local color = pickColorFromPalette(entry.palette, rng)
					configureCloneParts(model, color, canCollide, castShadow)
					model.Parent = scatterFolder
					spatialGrid:insert(chosenX, chosenZ)

					placedTotal += 1
					item.placed += 1
				end
			end
		end
	end

	for _, container in ipairs(loadedContainers) do
		container:Destroy()
	end

	-- Подробный отчёт «запрошено / квота / поставлено» по каждой записи
	local reportLines = {
		string.format("[ScatterDressing] Готово: %d / %d (WorldSeed = %d, лимит = %d):", placedTotal, totalRequested, seed, CONFIG.max_instances),
	}
	for _, item in ipairs(activeEntries) do
		local status = if #item.templates == 0 then "нет моделей" else string.format("%d/%d (квота %d, вар.%d)", item.placed, item.requested, item.quota, #item.templates)
		table.insert(reportLines, string.format("  • %-20s %s", tostring(item.entry.name), status))
	end
	print(table.concat(reportLines, "\n"))
end

runScatterDressing()
