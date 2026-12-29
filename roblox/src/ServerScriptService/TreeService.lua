--!strict
--[[
	TreeService.lua — 360° круговая рубка гигантского дерева в стиле The Forest!
	Как работает:
	  • Зона рубки (Y = 1.25..2.35 м) разбита на 12 секторов по 30° × 4 концентрических
	    V-слоя глубины (48 кусков) вокруг тонкой центральной шпильки (trunk_spindle).
	  • Сервер отслеживает точную позицию удара (hitPos) игрока и каждого бобра:
	    углубление появляется ИМЕННО с той стороны ствола, куда бьёшь!
	  • Когда сектор прорублен до шпильки (4/4 слоя), удары плавно перетекают на
	    ближайшие соседние невырубленные сектора (чтобы игрок на телефоне не застрял).
	  • Только когда дерево обрезано по кругу до тоненькой деревянной шпильки (стадия 10 -> 0 HP),
	    шпилька ломается, и гигантское дерево эффектно падает в сторону от последнего удара!
	  • Даже до импорта .glb в Studio (режим заглушки) создаёт полноценное 12×4 радиальное
	    кольцо + тонкую шпильку из Parts — можно тестировать круговую рубку сразу по Play (F5)!
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local Anim = require(ReplicatedStorage:WaitForChild("Shared"):WaitForChild("Anim"))

local TreeService = {}

local saveService: any = nil
local economyService: any = nil
local remotes: Folder = nil :: any
local onGnomeEvent: ((Player, string) -> ())? = nil
local onRestartReset: ((Player) -> ())? = nil

local NUM_SECTORS = Config.treeVisual.radialSectors
local NUM_LAYERS = Config.treeVisual.radialLayers

-- Ссылки на визуальные узлы дерева в Workspace/TreeRoot
local treeRoot: Model = nil :: any
local fallingAssembly: Model? = nil
local spindlePart: BasePart? = nil
-- radialChunks[sectorIdx 1..12][layerIdx 1..4] = BasePart
local radialChunks: { [number]: { [number]: BasePart } } = {}
-- Центры секторов в XZ (берутся напрямую из реальных 3D-позиций наружных кусков!)
local sectorCentersXZ: { [number]: Vector2 } = {}
local lastFallDirXZ = Vector2.new(0, -1)
local isFalling = false
local visualMode = "placeholder_radial"

local function setPartVisible(part: BasePart?, visible: boolean, collide: boolean?)
	if not part then
		return
	end
	part.Transparency = if visible then 0 else 1
	part.CanCollide = if collide == nil then visible else collide
end

-- Привязывает 49-узловой trunk_chop_ring (48 кусков sec_00_0..sec_11_3 + trunk_spindle)
local function indexRadialRing(ringContainer: Instance): boolean
	table.clear(radialChunks)
	table.clear(sectorCentersXZ)
	spindlePart = nil

	local foundChunks = 0
	for _, desc in ipairs(ringContainer:GetDescendants()) do
		if desc:IsA("BasePart") then
			desc.Anchored = true
			if desc.Name == "trunk_spindle" then
				spindlePart = desc
			else
				local sStr, lStr = string.match(desc.Name, "^sec_(%d+)_(%d+)$")
				if sStr and lStr then
					local sIdx = (tonumber(sStr) or 0) + 1 -- 1..12
					local lIdx = (tonumber(lStr) or 0) + 1 -- 1..4
					if sIdx >= 1 and sIdx <= NUM_SECTORS and lIdx >= 1 and lIdx <= NUM_LAYERS then
						radialChunks[sIdx] = radialChunks[sIdx] or {}
						radialChunks[sIdx][lIdx] = desc
						foundChunks += 1
						if lIdx == 1 then
							sectorCentersXZ[sIdx] = Vector2.new(desc.Position.X, desc.Position.Z)
						end
					end
				end
			end
		end
	end

	-- На случай если у какого-то сектора не было layer 1, берём любой доступный слой
	for s = 1, NUM_SECTORS do
		if not sectorCentersXZ[s] and radialChunks[s] then
			for l = 1, NUM_LAYERS do
				local p = radialChunks[s][l]
				if p then
					sectorCentersXZ[s] = Vector2.new(p.Position.X, p.Position.Z)
					break
				end
			end
		end
	end

	return foundChunks >= NUM_SECTORS
end

-- Создаёт полноценную 360° радиальную заглушку (12 секторов × 4 слоя + тонкая шпилька),
-- чтобы игра сразу работала по Play в Studio даже до импорта .glb!
local function buildRadialPlaceholder()
	local m2s = Config.METERS_TO_STUDS
	local yBot = Config.treeVisual.chopYBotMeters * m2s
	local yMid = Config.treeVisual.chopYMidMeters * m2s
	local yTop = Config.treeVisual.chopYTopMeters * m2s
	local chopH = yTop - yBot

	-- 1. Нижний пень (0..1.25 м)
	local stump = Instance.new("Part")
	stump.Name = "PlaceholderStump"
	stump.Shape = Enum.PartType.Cylinder
	stump.Size = Vector3.new(yBot, 4.9 * m2s, 4.9 * m2s)
	stump.CFrame = CFrame.new(0, yBot * 0.5, 0) * CFrame.Angles(0, 0, math.rad(90))
	stump.Color = Color3.fromRGB(92, 62, 38)
	stump.Material = Enum.Material.Wood
	stump.Anchored = true
	stump.Parent = treeRoot

	-- 2. 49-узловое кольцо рубки (12 секторов × 4 слоя + центральная тонкая шпилька)
	local ringFolder = Instance.new("Model")
	ringFolder.Name = "trunk_chop_ring"
	ringFolder.Parent = treeRoot

	local sp = Instance.new("Part")
	sp.Name = "trunk_spindle"
	sp.Shape = Enum.PartType.Cylinder
	sp.Size = Vector3.new(chopH + 0.3, 0.45 * m2s, 0.45 * m2s)
	sp.CFrame = CFrame.new(0, yMid, 0) * CFrame.Angles(0, 0, math.rad(90))
	sp.Color = Color3.fromRGB(205, 168, 114)
	sp.Material = Enum.Material.WoodPlanks
	sp.Anchored = true
	sp.Parent = ringFolder

	local layerRadii = { 2.08, 1.54, 1.02, 0.54 } -- от наружной коры к шпильке (метры)
	local layerDepths = { 0.58, 0.54, 0.50, 0.44 }
	local layerColors = {
		Color3.fromRGB(96, 66, 42),   -- слой 0: кора
		Color3.fromRGB(210, 174, 122), -- слой 1: свежая заболонь
		Color3.fromRGB(186, 146, 94),  -- слой 2: средняя древесина
		Color3.fromRGB(154, 112, 68),  -- слой 3: сердцевина у шпильки
	}

	for s = 0, NUM_SECTORS - 1 do
		local ang = (s / NUM_SECTORS) * math.pi * 2
		for l = 0, NUM_LAYERS - 1 do
			local rM = layerRadii[l + 1]
			local chordW = math.max(0.32, (2 * math.pi * rM / NUM_SECTORS) * 1.04) * m2s
			local depthS = layerDepths[l + 1] * m2s
			local px = math.cos(ang) * rM * m2s
			local pz = math.sin(ang) * rM * m2s

			local part = Instance.new("Part")
			part.Name = string.format("sec_%02d_%d", s, l)
			part.Size = Vector3.new(chordW, chopH, depthS)
			part.CFrame = CFrame.lookAt(Vector3.new(px, yMid, pz), Vector3.new(0, yMid, 0))
			part.Color = layerColors[l + 1]
			part.Material = if l == 0 then Enum.Material.Wood else Enum.Material.WoodPlanks
			part.Anchored = true
			part.Parent = ringFolder
		end
	end

	indexRadialRing(ringFolder)

	-- 3. Падающая верхняя часть (2.35..23 м + 4 кроны) с пивотом ровно на высоте талии шпильки 1.80 м
	local fallModel = Instance.new("Model")
	fallModel.Name = "FallingAssembly"
	fallModel.Parent = treeRoot

	local pivotAnchor = Instance.new("Part")
	pivotAnchor.Name = "FallPivot"
	pivotAnchor.Size = Vector3.new(1, 1, 1)
	pivotAnchor.CFrame = CFrame.new(0, yMid, 0)
	pivotAnchor.Transparency = 1
	pivotAnchor.CanCollide = false
	pivotAnchor.Anchored = true
	pivotAnchor.Parent = fallModel
	fallModel.PrimaryPart = pivotAnchor

	local upperLen = (23.0 - Config.treeVisual.chopYTopMeters) * m2s
	local upperTrunk = Instance.new("Part")
	upperTrunk.Name = "PlaceholderUpperTrunk"
	upperTrunk.Shape = Enum.PartType.Cylinder
	upperTrunk.Size = Vector3.new(upperLen, 4.3 * m2s, 4.3 * m2s)
	upperTrunk.CFrame = CFrame.new(0, yTop + upperLen * 0.5, 0) * CFrame.Angles(0, 0, math.rad(90))
	upperTrunk.Color = Color3.fromRGB(104, 70, 44)
	upperTrunk.Material = Enum.Material.Wood
	upperTrunk.Anchored = true
	upperTrunk.Parent = fallModel

	local canopyOffsets = {
		{ pos = Vector3.new(2.5, 19.0, 1.5),  rad = 5.4, col = Color3.fromRGB(62, 128, 56) },
		{ pos = Vector3.new(-2.8, 20.0, 0.5), rad = 5.1, col = Color3.fromRGB(54, 118, 50) },
		{ pos = Vector3.new(0.5, 21.5, -2.5), rad = 5.6, col = Color3.fromRGB(70, 138, 60) },
		{ pos = Vector3.new(-0.5, 22.0, 2.0), rad = 4.9, col = Color3.fromRGB(58, 124, 54) },
	}
	for idx, c in ipairs(canopyOffsets) do
		local sphere = Instance.new("Part")
		sphere.Name = "Canopy_" .. tostring(idx)
		sphere.Shape = Enum.PartType.Ball
		sphere.Size = Vector3.new(c.rad * 2 * m2s, c.rad * 1.5 * m2s, c.rad * 2 * m2s)
		sphere.Position = c.pos * m2s
		sphere.Color = c.col
		sphere.Material = Enum.Material.Grass
		sphere.Anchored = true
		sphere.CanCollide = false
		sphere.Parent = fallModel
	end

	fallingAssembly = fallModel
	visualMode = "placeholder_radial"
end

-- Находит или собирает визуальную структуру Workspace/TreeRoot
local function bindTreeVisuals()
	local existing = Workspace:FindFirstChild("TreeRoot")
	if existing and existing:IsA("Model") then
		treeRoot = existing
	else
		treeRoot = Instance.new("Model")
		treeRoot.Name = "TreeRoot"
		treeRoot.Parent = Workspace
	end

	-- Вариант 1: StudioSetup уже собрал реальный trunk_chop_ring в Workspace/TreeRoot
	local existingRing = treeRoot:FindFirstChild("trunk_chop_ring")
	if existingRing and indexRadialRing(existingRing) then
		fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
		visualMode = "radial360_glb"
		return
	end

	-- Вариант 2: trunk_chop_ring лежит в ReplicatedStorage/Assets/Trees
	local assets = ReplicatedStorage:FindFirstChild("Assets")
	local treesFolder = assets and assets:FindFirstChild("Trees")
	local ringTpl = treesFolder and treesFolder:FindFirstChild("trunk_chop_ring")
	if ringTpl then
		local ringClone = ringTpl:Clone()
		ringClone.Name = "trunk_chop_ring"
		ringClone.Parent = treeRoot
		if indexRadialRing(ringClone) then
			fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
			visualMode = "radial360_glb"
			return
		end
	end

	-- Вариант 3: Встроенная 360° радиальная заглушка (работает сразу по Play!)
	buildRadialPlaceholder()
end

-- Находит индекс сектора (1..12), физически ближайшего к точке удара hitPos в XZ
local function pickSectorForHitPos(hitPos: Vector3?): number
	if not hitPos then
		return 1
	end
	local hx, hz = hitPos.X, hitPos.Z
	if hx * hx + hz * hz < 0.01 then
		return 1
	end

	local bestIdx = 1
	local bestDistSq = math.huge
	for s = 1, NUM_SECTORS do
		local c = sectorCentersXZ[s]
		if c then
			local dx = hx - c.X
			local dz = hz - c.Y
			local dSq = dx * dx + dz * dz
			if dSq < bestDistSq then
				bestDistSq = dSq
				bestIdx = s
			end
		end
	end
	return bestIdx
end

-- Выбирает ближайший НЕДОРУБЛЕННЫЙ сектор (если целевой уже прорублен до шпильки -> расширяем вырез!)
local function findTargetSector(sectors: { number }, preferred: number): number?
	if (sectors[preferred] or 0) < 0.999 then
		return preferred
	end
	for offset = 1, math.floor(NUM_SECTORS / 2) do
		local cw = ((preferred - 1 + offset) % NUM_SECTORS) + 1
		if (sectors[cw] or 0) < 0.999 then
			return cw
		end
		local ccw = ((preferred - 1 - offset + NUM_SECTORS) % NUM_SECTORS) + 1
		if (sectors[ccw] or 0) < 0.999 then
			return ccw
		end
	end
	return nil
end

-- Применяет видимость всех 48 кусков + центральной шпильки по массиву sectorProgress
function TreeService.syncVisual(stage: number, treeHp: number, finished: boolean, sectors: { number }?)
	if not treeRoot then
		return
	end
	local m2s = Config.METERS_TO_STUDS

	for s = 1, NUM_SECTORS do
		local pVal = if finished then 1.0 else (if sectors then (sectors[s] or 0) else 0)
		local layers = radialChunks[s]
		if layers then
			for l = 1, NUM_LAYERS do
				local threshold = l / NUM_LAYERS -- 0.25, 0.50, 0.75, 1.00
				local carved = finished or (pVal >= threshold - 0.001)
				setPartVisible(layers[l], not carved, not carved)
			end
		end
	end

	-- Шпилька видна до самого момента финального падения (ломается при finished/isFalling)
	setPartVisible(spindlePart, not finished and not isFalling, not finished and not isFalling)

	-- Накопленный лёгкий крен ствола на стадиях 7..9 (+1° за стадию)
	if fallingAssembly and not isFalling and not finished then
		local leanDeg = if stage >= 7 then math.min(stage - 6, Config.treeVisual.maxStageLeanDeg) else 0
		local basePivot = CFrame.new(0, Config.treeVisual.chopYMidMeters * m2s, 0)
		fallingAssembly:PivotTo(basePivot * CFrame.Angles(math.rad(leanDeg), 0, 0))
	end
end

-- Запускает финальное падение после того, как все 12 секторов срублены до шпильки и шпилька сломалась
local function triggerFinaleFall(player: Player, data: any)
	if isFalling then
		return
	end
	isFalling = true
	data.finished = true
	data.treeHp = 0
	for s = 1, NUM_SECTORS do
		data.sectorProgress[s] = 1.0
	end
	data.totalFelled += 1

	local bonusCoins = economyService.sellWood(player, true)
	saveService.markDirty(player)
	economyService.pushState(player)
	TreeService.syncVisual(data.stage, 0, true, data.sectorProgress)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "fell", {
			totalFelled = data.totalFelled,
			bonusCoins = bonusCoins,
			duration = Config.treeVisual.fallDurationSec,
		})
	end
	if onGnomeEvent then
		onGnomeEvent(player, "finale")
	end

	-- Падаем в направлении последнего удара (или от игрока), вращая вокруг талии шпильки
	local fallYaw = math.atan2(lastFallDirXZ.X, lastFallDirXZ.Y)
	task.delay(0.3, function()
		if fallingAssembly then
			local base = fallingAssembly:GetPivot()
			local orientedBase = CFrame.new(base.Position) * CFrame.Angles(0, fallYaw, 0)
			fallingAssembly:PivotTo(orientedBase)
			Anim.fallTree(
				fallingAssembly,
				Config.treeVisual.fallDurationSec - 1.5,
				Config.treeVisual.fallAngleDeg,
				function()
					if feedbackRemote then
						feedbackRemote:FireClient(player, "fell_impact", {})
					end
				end
			)
		end
	end)
end

-- Наносит урон дереву от игрока или бобра с 360° трекингом стороны удара!
function TreeService.applyDamage(
	player: Player,
	damage: number,
	source: "player" | "beaver",
	hitPos: Vector3?
)
	local data = saveService.get(player)
	if not data or data.finished or isFalling or damage <= 0 then
		return
	end

	local stageMaxBefore = Config.getStageMaxHp(data.stage)
	-- Нормированный прогресс (10 стадий = 12 секторов -> каждый сектор = 10/12 стадии)
	local normDelta = (damage / math.max(stageMaxBefore, 1)) * (NUM_SECTORS / Config.maxStage)

	-- 1. Записываем направление удара и углубляем именно тот сектор, куда пришёл удар!
	local sectors = data.sectorProgress
	local hitSector = pickSectorForHitPos(hitPos)
	if hitPos and (hitPos.X * hitPos.X + hitPos.Z * hitPos.Z) > 0.1 then
		-- Дерево валится в сторону от последнего удара (вглубь ствола)
		lastFallDirXZ = Vector2.new(-hitPos.X, -hitPos.Z).Unit
	end

	local poppedPositions: { Vector3 } = {}
	local remainingNorm = normDelta
	while remainingNorm > 1e-6 do
		local tgt = findTargetSector(sectors, hitSector)
		if not tgt then
			break
		end
		local beforeVal = sectors[tgt] or 0
		local beforeLayers = math.floor(beforeVal * NUM_LAYERS + 1e-5)
		local room = 1.0 - beforeVal
		local add = math.min(remainingNorm, room)
		local afterVal = math.min(1.0, beforeVal + add)
		sectors[tgt] = afterVal
		remainingNorm -= add

		local afterLayers = math.floor(afterVal * NUM_LAYERS + 1e-5)
		if afterLayers > beforeLayers and radialChunks[tgt] then
			for l = beforeLayers + 1, math.min(afterLayers, NUM_LAYERS) do
				local chunkPart = radialChunks[tgt][l]
				if chunkPart then
					table.insert(poppedPositions, chunkPart.Position)
				end
			end
		end
	end

	-- 2. Обновляем экономические 10 стадий HP (баланс sim_final.py сохранён 1-в-1!)
	data.treeHp -= damage
	local stageChanged = false
	local felled = false

	while data.treeHp <= 0 do
		if data.stage >= Config.maxStage then
			felled = true
			data.treeHp = 0
			break
		else
			local overflow = -data.treeHp
			data.stage += 1
			stageChanged = true
			data.treeHp = Config.getStageMaxHp(data.stage) - overflow
		end
	end

	saveService.markDirty(player)
	TreeService.syncVisual(data.stage, data.treeHp, data.finished, sectors)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		local maxHp = Config.getStageMaxHp(data.stage)
		feedbackRemote:FireClient(player, "hit", {
			damage = math.floor(damage + 0.5),
			source = source,
			hitPos = hitPos,
			sector = hitSector,
			stage = data.stage,
			stageHpRatio = math.clamp(data.treeHp / math.max(maxHp, 1), 0, 1),
		})
		for _, popPos in ipairs(poppedPositions) do
			feedbackRemote:FireClient(player, "chunk_pop", { pos = popPos })
		end
		if stageChanged then
			feedbackRemote:FireClient(player, "stage", { stage = data.stage })
		end
	end

	if stageChanged and onGnomeEvent then
		if data.stage == 2 then
			onGnomeEvent(player, "stage_1")
		elseif data.stage == 4 then
			onGnomeEvent(player, "stage_3")
		elseif data.stage == 8 then
			onGnomeEvent(player, "stage_7")
		end
	end

	if felled then
		triggerFinaleFall(player, data)
	else
		economyService.pushState(player)
	end
end

-- Полный перезапуск после титров («Начать заново»)
function TreeService.restartForPlayer(player: Player)
	local data = saveService.get(player)
	if not data then
		return
	end

	isFalling = false
	local felledCount = data.totalFelled
	local fresh = saveService.createDefault()
	fresh.totalFelled = felledCount

	for k, v in pairs(fresh) do
		data[k] = v
	end
	saveService.markDirty(player)

	local m2s = Config.METERS_TO_STUDS
	if fallingAssembly then
		fallingAssembly:PivotTo(CFrame.new(0, Config.treeVisual.chopYMidMeters * m2s, 0))
	end
	TreeService.syncVisual(data.stage, data.treeHp, false, data.sectorProgress)

	if onRestartReset then
		onRestartReset(player)
	end
	economyService.pushState(player)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "restarted", {})
	end
	if onGnomeEvent then
		onGnomeEvent(player, "start")
	end
end

function TreeService.init(deps: {
	SaveService: any,
	EconomyService: any,
	Remotes: Folder,
	onGnomeEvent: ((Player, string) -> ())?,
	onRestartReset: ((Player) -> ())?,
})
	saveService = deps.SaveService
	economyService = deps.EconomyService
	remotes = deps.Remotes
	onGnomeEvent = deps.onGnomeEvent
	onRestartReset = deps.onRestartReset

	bindTreeVisuals()
	TreeService.syncVisual(1, Config.getStageMaxHp(1), false, nil)
	print("[TreeService] Инициализирован 360° The Forest режим: " .. visualMode)
end

return TreeService
