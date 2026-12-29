--[[
================================================================================
ScatterDressing.server.lua — Процедурная расстановка декора для Roblox Studio
================================================================================

Как вставить и запустить в Roblox Studio:
1. В Explorer откройте ServerScriptService -> нажмите "+" -> вставьте Script.
2. Переименуйте скрипт в ScatterDressing и полностью вставьте этот код.
3. Импортируйте .glb модели (File -> Import 3D, Scale Unit = Meter) и разложите
   их в ReplicatedStorage по путям, указанным в CONFIG.entries
   (например: ReplicatedStorage/Props/Nature/grass_tuft),
   либо укажите в поле model числовой AssetId / строку "rbxassetid://123456".
4. Пометьте главные объекты сцены (главное дерево, лагерь, магазин, NPC),
   которые нельзя трогать, именем "Hero" или тегом "Hero" (Tag Editor).
5. Настройте CONFIG.center (основание главного дерева) и CONFIG.exclusion_zones
   под вашу карту.
6. При необходимости зафиксировать раскладку заранее добавьте в Workspace
   числовой атрибут WorldSeed; если его нет, сервер сгенерирует его сам,
   и все клиенты получат одинаковый сид сессии.
================================================================================
]]

local Workspace = game:GetService("Workspace")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local CollectionService = game:GetService("CollectionService")
local InsertService = game:GetService("InsertService")

--------------------------------------------------------------------------------
-- КОНФИГУРАЦИЯ
--------------------------------------------------------------------------------

local CONFIG = {
	-- Точка у основания главного дерева (центр кольца расстановки)
	center = Vector3.new(0, 0, 0),

	-- Кольцо расстановки: от min_radius (3 студа) до radius (60 студов)
	min_radius = 3,
	radius = 60,

	-- Минимальное расстояние между центрами соседних объектов (в студах)
	min_distance = 2.5,

	-- Жёсткий предел числа расставленных объектов: при превышении остановка и warn
	max_instances = 1500,

	-- Максимальный случайный сдвиг оттенка (Hue в HSV, диапазон 0..1)
	hue_shift = 0.03,

	-- Сколько раз пытаться подобрать свободную точку для одного объекта
	max_attempts = 25,

	-- Прижимать объекты к земле лучом сверху вниз (если земли нет — берётся center.Y)
	raycast_ground = true,
	raycast_height = 120,

	-- Имя папки в Workspace, куда складывается сгенерированный декор
	folder_name = "ScatterDressing",

	-- Зоны исключения: лагерь, магазин и ствол главного дерева — сюда НИЧЕГО не ставим
	exclusion_zones = {
		{ name = "MainTreeTrunk", center = Vector3.new(0, 0, 0), radius = 12 },
		{ name = "LumberjackCamp", center = Vector3.new(26, 0, 18), radius = 12 },
		{ name = "MerchantShop", center = Vector3.new(-24, 0, 16), radius = 10 },
	},

	-- Список типов декора (крупные объекты идут первыми, чтобы занять места до травы)
	-- Поле model: путь внутри ReplicatedStorage (например "Props/Nature/rock_large")
	-- или AssetId (число 1234567890 или строка "rbxassetid://1234567890").
	entries = {
		-- Крупные твёрдые объекты (CanCollide = true)
		{
			name = "Мшистый валун",
			model = "Props/Nature/boulder_mossy",
			count = 14,
			min_scale = 0.85,
			max_scale = 1.35,
			palette = {
				Color3.fromRGB(115, 122, 114),
				Color3.fromRGB(102, 112, 100),
				Color3.fromRGB(128, 130, 124),
			},
			category = "rock",
		},
		{
			name = "Крупный камень",
			model = "Props/Nature/rock_large",
			count = 22,
			min_scale = 0.8,
			max_scale = 1.3,
			palette = {
				Color3.fromRGB(130, 132, 136),
				Color3.fromRGB(116, 120, 125),
				Color3.fromRGB(145, 142, 138),
			},
			category = "rock",
		},
		{
			name = "Маленький камень",
			model = "Props/Nature/rock_small",
			count = 40,
			min_scale = 0.7,
			max_scale = 1.25,
			palette = {
				Color3.fromRGB(138, 138, 142),
				Color3.fromRGB(120, 122, 126),
				Color3.fromRGB(152, 148, 140),
			},
			category = "rock",
		},
		{
			name = "Бревно",
			model = "Props/Tree/fallen_log",
			count = 8,
			min_scale = 0.85,
			max_scale = 1.2,
			palette = {
				Color3.fromRGB(116, 82, 54),
				Color3.fromRGB(102, 72, 48),
				Color3.fromRGB(128, 92, 62),
			},
			category = "trunk",
		},
		{
			name = "Пень",
			model = "Props/Tree/tree_stump",
			count = 10,
			min_scale = 0.75,
			max_scale = 1.15,
			palette = {
				Color3.fromRGB(120, 86, 58),
				Color3.fromRGB(106, 76, 50),
				Color3.fromRGB(132, 96, 66),
			},
			category = "trunk",
		},
		{
			name = "Саженец",
			model = "Props/Nature/sapling", -- можно заменить на AssetId, например 1234567890
			count = 18,
			min_scale = 0.8,
			max_scale = 1.25,
			palette = {
				Color3.fromRGB(84, 142, 68),
				Color3.fromRGB(72, 128, 60),
				Color3.fromRGB(98, 152, 74),
			},
			category = "trunk",
		},

		-- Растительность и мелкий декор (CanCollide = false)
		{
			name = "Куст",
			model = "Props/Nature/bush",
			count = 35,
			min_scale = 0.8,
			max_scale = 1.3,
			palette = {
				Color3.fromRGB(68, 134, 62),
				Color3.fromRGB(58, 118, 56),
				Color3.fromRGB(84, 146, 68),
			},
			category = "foliage",
		},
		{
			name = "Папоротник",
			model = "Props/Nature/fern",
			count = 55,
			min_scale = 0.75,
			max_scale = 1.3,
			palette = {
				Color3.fromRGB(64, 140, 66),
				Color3.fromRGB(54, 124, 58),
				Color3.fromRGB(82, 154, 72),
			},
			category = "grass",
		},
		{
			name = "Пучок травы",
			model = "Props/Nature/grass_tuft",
			count = 110,
			min_scale = 0.7,
			max_scale = 1.35,
			palette = {
				Color3.fromRGB(86, 154, 66),
				Color3.fromRGB(72, 138, 58),
				Color3.fromRGB(106, 166, 74),
			},
			category = "grass",
		},
		{
			name = "Цветы",
			model = "Props/Nature/flower_patch",
			count = 50,
			min_scale = 0.8,
			max_scale = 1.25,
			palette = {
				Color3.fromRGB(238, 198, 72),
				Color3.fromRGB(232, 122, 156),
				Color3.fromRGB(142, 178, 242),
				Color3.fromRGB(244, 240, 224),
			},
			category = "flower",
		},
		{
			name = "Куча листьев",
			model = "Props/Nature/leaves_pile",
			count = 40,
			min_scale = 0.8,
			max_scale = 1.4,
			palette = {
				Color3.fromRGB(186, 118, 52),
				Color3.fromRGB(164, 92, 44),
				Color3.fromRGB(204, 146, 60),
			},
			category = "leaves",
		},
		{
			name = "Группа грибов",
			model = "Props/Nature/mushroom_cluster",
			count = 30,
			min_scale = 0.75,
			max_scale = 1.25,
			palette = {
				Color3.fromRGB(196, 82, 64),
				Color3.fromRGB(186, 136, 88),
				Color3.fromRGB(218, 172, 112),
			},
			category = "mushroom",
		},
		{
			name = "Светящийся гриб",
			model = "Props/Nature/mushroom_glow",
			count = 16,
			min_scale = 0.8,
			max_scale = 1.2,
			palette = {
				Color3.fromRGB(92, 232, 198),
				Color3.fromRGB(110, 206, 255),
				Color3.fromRGB(154, 242, 146),
			},
			category = "mushroom",
		},
	},
}

--------------------------------------------------------------------------------
-- КАТЕГОРИИ КОЛЛИЗИЙ
--------------------------------------------------------------------------------

-- CanCollide = true включается только для крупных твёрдых категорий (камни, стволы).
-- Для травы, цветов, листьев, кустов и грибов CanCollide остаётся false.
local COLLIDABLE_CATEGORIES = {
	rock = true,
	boulder = true,
	stone = true,
	trunk = true,
	log = true,
	stump = true,
	tree = true,
}

--------------------------------------------------------------------------------
-- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
--------------------------------------------------------------------------------

-- Проверяет, помечен ли объект (или любой его предок) именем или тегом "Hero".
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

-- Возвращает общий сид сессии из Workspace:GetAttribute("WorldSeed").
-- Если атрибут не задан, генерирует его и записывает в Workspace для всех клиентов.
local function getOrCreateWorldSeed()
	local existing = Workspace:GetAttribute("WorldSeed")
	if type(existing) == "number" and existing == existing then
		return math.floor(existing)
	end

	local generated = Random.new():NextInteger(1, 2147483647)
	Workspace:SetAttribute("WorldSeed", generated)
	return generated
end

-- Проверяет, попадает ли точка (x, z) в любую из запрещённых зон (exclusion_zones).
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

-- Пространственная сетка 2D для быстрой проверки минимального расстояния min_distance.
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

-- Загружает шаблон модели по пути в ReplicatedStorage или по AssetId.
local function resolveTemplate(modelRef, templateCache, loadedContainers)
	local cacheKey = tostring(modelRef)
	if templateCache[cacheKey] ~= nil then
		return templateCache[cacheKey] or nil
	end

	local template = nil

	-- Вариант 1: числовой AssetId или строка "rbxassetid://..." / "123456"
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
		else
			warn(string.format("[ScatterDressing] Не удалось загрузить AssetId %d: %s", assetId, tostring(container)))
		end
	elseif type(modelRef) == "string" then
		-- Вариант 2: путь внутри ReplicatedStorage (например "Props/Nature/grass_tuft")
		local segments = string.split(modelRef, "/")
		local startIndex = 1
		if segments[1] == "ReplicatedStorage" then
			startIndex = 2
		end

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
		else
			warn(string.format("[ScatterDressing] Модель не найдена в ReplicatedStorage: %s", modelRef))
		end
	else
		warn(string.format("[ScatterDressing] Некорректный формат поля model: %s", tostring(modelRef)))
	end

	-- Никогда не используем шаблоны с именем или тегом "Hero"
	if template and isHero(template) then
		warn(string.format("[ScatterDressing] Шаблон '%s' помечен как Hero и пропущен.", cacheKey))
		template = nil
	end

	templateCache[cacheKey] = template or false
	return template
end

-- Выбирает цвет из палитры и добавляет небольшой случайный сдвиг оттенка (Hue).
local function pickColorFromPalette(palette, rng)
	if not palette or #palette == 0 then
		return nil
	end

	local baseColor = palette[rng:NextInteger(1, #palette)]
	local h, s, v = baseColor:ToHSV()
	local maxShift = CONFIG.hue_shift or 0.03
	local shiftedHue = (h + rng:NextNumber(-maxShift, maxShift)) % 1
	return Color3.fromHSV(shiftedHue, s, v)
end

-- Определяет, должна ли категория иметь включённую коллизию.
local function shouldEnableCollision(category)
	local key = string.lower(tostring(category or ""))
	return COLLIDABLE_CATEGORIES[key] == true
end

-- Масштабирует клон (поддерживает и Model, и отдельный BasePart).
local function scaleClone(clone, scale)
	if clone:IsA("Model") then
		clone:ScaleTo(clone:GetScale() * scale)
	elseif clone:IsA("BasePart") then
		clone.Size = clone.Size * scale
		for _, child in ipairs(clone:GetChildren()) do
			if child:IsA("DataModelMesh") then
				child.Scale = child.Scale * scale
			end
		end
	end
end

-- Возвращает самую нижнюю координату Y габаритного бокса клона.
local function getLowestY(clone)
	if clone:IsA("Model") then
		local bboxCFrame, bboxSize = clone:GetBoundingBox()
		if bboxSize.Y > 0 then
			return bboxCFrame.Position.Y - bboxSize.Y * 0.5
		end
		return clone:GetPivot().Position.Y
	elseif clone:IsA("BasePart") then
		return clone.Position.Y - clone.Size.Y * 0.5
	end
	return CONFIG.center.Y
end

-- Применяет Anchored = true, CanCollide и цвет ко всем частям клона, не затрагивая Hero.
local function configureCloneParts(clone, color, canCollide)
	local function applyToPart(part)
		if isHero(part) then
			return
		end
		part.Anchored = true
		part.CanCollide = canCollide
		if color then
			part.Color = color
		end
	end

	if clone:IsA("BasePart") then
		applyToPart(clone)
	end

	for _, descendant in ipairs(clone:GetDescendants()) do
		if descendant:IsA("BasePart") then
			applyToPart(descendant)
		end
	end
end

-- Создаёт или безопасно очищает папку декора в Workspace, не трогая объекты Hero.
local function prepareScatterFolder()
	local folder = Workspace:FindFirstChild(CONFIG.folder_name)
	if folder then
		if isHero(folder) then
			warn(string.format(
				"[ScatterDressing] Объект Workspace.%s помечен как Hero — создаём отдельную папку.",
				CONFIG.folder_name
			))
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

-- Собирает параметры луча для определения высоты земли, исключая сам декор и все Hero-объекты.
local function buildGroundRaycastParams(scatterFolder)
	local excluded = { scatterFolder }
	local seen = { [scatterFolder] = true }

	for _, heroInst in ipairs(CollectionService:GetTagged("Hero")) do
		if not seen[heroInst] then
			seen[heroInst] = true
			table.insert(excluded, heroInst)
		end
	end

	for _, descendant in ipairs(Workspace:GetDescendants()) do
		if descendant.Name == "Hero" and not seen[descendant] then
			seen[descendant] = true
			table.insert(excluded, descendant)
		end
	end

	local params = RaycastParams.new()
	params.FilterType = Enum.RaycastFilterType.Exclude
	params.FilterDescendantsInstances = excluded
	params.IgnoreWater = true
	return params
end

-- Находит координату Y поверхности земли в точке (x, z).
local function sampleGroundY(x, z, raycastParams)
	if not CONFIG.raycast_ground then
		return CONFIG.center.Y
	end

	local origin = Vector3.new(x, CONFIG.center.Y + CONFIG.raycast_height, z)
	local direction = Vector3.new(0, -(CONFIG.raycast_height * 2), 0)
	local result = Workspace:Raycast(origin, direction, raycastParams)
	if result then
		return result.Position.Y
	end

	return CONFIG.center.Y
end

--------------------------------------------------------------------------------
-- ОСНОВНАЯ ЛОГИКА РАССТАНОВКИ
--------------------------------------------------------------------------------

local function runScatterDressing()
	local seed = getOrCreateWorldSeed()
	local rng = Random.new(seed)

	local scatterFolder = prepareScatterFolder()
	local raycastParams = buildGroundRaycastParams(scatterFolder)
	local spatialGrid = createSpatialGrid(CONFIG.min_distance)

	local templateCache = {}
	local loadedContainers = {}

	local rMin = math.max(CONFIG.min_radius or 3, 0)
	local rMax = math.max(CONFIG.radius or 60, rMin)
	local rMinSq = rMin * rMin
	local rMaxSq = rMax * rMax

	local placedCount = 0
	local limitReached = false

	for _, entry in ipairs(CONFIG.entries) do
		if limitReached then
			break
		end

		local template = resolveTemplate(entry.model, templateCache, loadedContainers)
		if not template then
			continue
		end

		local targetCount = math.max(math.floor(entry.count or 0), 0)
		local minScale = entry.min_scale or 1
		local maxScale = entry.max_scale or minScale
		if maxScale < minScale then
			minScale, maxScale = maxScale, minScale
		end

		local canCollide = shouldEnableCollision(entry.category)
		local placedForEntry = 0

		for i = 1, targetCount do
			-- Жёсткий контроль предела max_instances
			if placedCount >= CONFIG.max_instances then
				limitReached = true
				warn(string.format(
					"[ScatterDressing] Достигнут предел max_instances (%d). Расстановка остановлена.",
					CONFIG.max_instances
				))
				break
			end

			-- Подбираем случайную точку в кольце (равномерно по площади от rMin до rMax)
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
				local clone = template:Clone()
				if not clone then
					warn(string.format(
						"[ScatterDressing] Не удалось клонировать '%s' (проверьте Archivable = true).",
						tostring(entry.name or entry.model)
					))
					break
				end

				-- Защита: гарантируем, что сгенерированный клон никогда не получит имя "Hero"
				local baseName = (entry.name and entry.name ~= "Hero") and entry.name or "Decor"
				clone.Name = string.format("%s_%d", baseName, i)

				-- Случайный масштаб в заданных пределах
				local scale = rng:NextNumber(minScale, maxScale)
				scaleClone(clone, scale)

				-- Случайный поворот по оси Y (0..360 градусов) и посадка на землю
				local yawRad = math.rad(rng:NextNumber(0, 360))
				local groundY = sampleGroundY(chosenX, chosenZ, raycastParams)
				clone:PivotTo(CFrame.new(chosenX, groundY, chosenZ) * CFrame.Angles(0, yawRad, 0))

				-- Выравниваем нижнюю границу объекта точно по уровню земли
				local lowestY = getLowestY(clone)
				local yOffset = groundY - lowestY
				if math.abs(yOffset) > 0.001 then
					clone:PivotTo(clone:GetPivot() + Vector3.new(0, yOffset, 0))
				end

				-- Цвет из палитры с небольшим случайным сдвигом оттенка + физика
				local color = pickColorFromPalette(entry.palette, rng)
				configureCloneParts(clone, color, canCollide)

				clone.Parent = scatterFolder
				spatialGrid:insert(chosenX, chosenZ)

				placedCount += 1
				placedForEntry += 1
			end
		end

		if not limitReached and placedForEntry < targetCount then
			warn(string.format(
				"[ScatterDressing] '%s': удалось расставить %d из %d (не хватило свободного места с min_distance = %.1f).",
				tostring(entry.name or entry.model),
				placedForEntry,
				targetCount,
				CONFIG.min_distance
			))
		end
	end

	-- Освобождаем временные контейнеры, загруженные через InsertService
	for _, container in ipairs(loadedContainers) do
		container:Destroy()
	end

	print(string.format(
		"[ScatterDressing] Расстановка завершена: %d объектов (WorldSeed = %d).",
		placedCount,
		seed
	))
end

runScatterDressing()
