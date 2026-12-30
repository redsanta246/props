--!strict
--[[
	TreeService.lua — Скрытая послойная 360° рубка гигантского дерева (v2).
	  • 24 сектора × 6 слоёв глубины (144 выемки) + тонкая центральная шпилька (spindle).
	  • НИКАКИХ цифр HP или урона клиенту! Прогресс виден только по вырубленным выемкам,
	    треску, вылетающим жёлудям и лёгкому крену ствола перед финалом.
	  • Направленный трекинг: удар игрока или бобра бьёт именно в тот сектор, куда направлен.
	    Когда сектор вырублен до шпильки (layer == 6), урон мягко перетекает на ближайший целый.
	  • При пробитии выемки падают Жёлуди (1..12), а за полное 360° кольцо — бонус (+6..+80)!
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

local NUM_SECTORS = Config.tree.sectors
local NUM_LAYERS = Config.tree.layers

local treeRoot: Model = nil :: any
local fallingAssembly: Model? = nil
local spindlePart: BasePart? = nil
local radialChunks: { [number]: { [number]: BasePart } } = {}
local chunkBaseCFrames: { [number]: { [number]: CFrame } } = {}
local chunkBaseColors: { [number]: { [number]: Color3 } } = {}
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

local function indexRadialRing(ringContainer: Instance): boolean
	table.clear(radialChunks)
	table.clear(chunkBaseCFrames)
	table.clear(chunkBaseColors)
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
					local sIdx = (tonumber(sStr) or 0) + 1 -- 1..24
					local lIdx = (tonumber(lStr) or 0) + 1 -- 1..6
					if sIdx >= 1 and sIdx <= NUM_SECTORS and lIdx >= 1 and lIdx <= NUM_LAYERS then
						radialChunks[sIdx] = radialChunks[sIdx] or {}
						chunkBaseCFrames[sIdx] = chunkBaseCFrames[sIdx] or {}
						chunkBaseColors[sIdx] = chunkBaseColors[sIdx] or {}
						radialChunks[sIdx][lIdx] = desc
						chunkBaseCFrames[sIdx][lIdx] = desc.CFrame
						chunkBaseColors[sIdx][lIdx] = desc.Color
						foundChunks += 1
						if lIdx == 1 then
							sectorCentersXZ[sIdx] = Vector2.new(desc.Position.X, desc.Position.Z)
						end
					end
				end
			end
		end
	end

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

-- Полноценная 24×6 радиальная заглушка (работает в Studio сразу по F5 до импорта .glb!)
local function buildRadialPlaceholder()
	local m2s = Config.METERS_TO_STUDS
	local yBot = Config.treeVisual.chopYBotMeters * m2s
	local yMid = Config.treeVisual.chopYMidMeters * m2s
	local yTop = Config.treeVisual.chopYTopMeters * m2s
	local chopH = yTop - yBot

	local stump = Instance.new("Part")
	stump.Name = "PlaceholderStump"
	stump.Shape = Enum.PartType.Cylinder
	stump.Size = Vector3.new(yBot, 4.9 * m2s, 4.9 * m2s)
	stump.CFrame = CFrame.new(0, yBot * 0.5, 0) * CFrame.Angles(0, 0, math.rad(90))
	stump.Color = Color3.fromRGB(92, 62, 38)
	stump.Material = Enum.Material.Wood
	stump.Anchored = true
	stump.Parent = treeRoot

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

	-- 6 тонких концентрических слоёв (от внешней коры 2.16 м до шпильки 0.38 м)
	local layerRadii = { 2.16, 1.82, 1.48, 1.14, 0.80, 0.48 }
	local layerDepths = { 0.36, 0.36, 0.36, 0.35, 0.34, 0.30 }
	local layerColors = {
		Color3.fromRGB(96, 66, 42),   -- L0: внешняя кора
		Color3.fromRGB(214, 180, 128), -- L1: подкорье
		Color3.fromRGB(198, 162, 108), -- L2: светлая древесина
		Color3.fromRGB(180, 140, 88),  -- L3: плотная середина
		Color3.fromRGB(158, 116, 70),  -- L4: ядровая древесина
		Color3.fromRGB(132, 92, 54),   -- L5: железная сердцевина
	}

	for s = 0, NUM_SECTORS - 1 do
		local ang = (s / NUM_SECTORS) * math.pi * 2
		for l = 0, NUM_LAYERS - 1 do
			local rM = layerRadii[l + 1]
			local chordW = math.max(0.18, (2 * math.pi * rM / NUM_SECTORS) * 1.05) * m2s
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
	visualMode = "placeholder_radial_24x6"
end

local function bindTreeVisuals()
	local existing = Workspace:FindFirstChild("TreeRoot")
	if existing and existing:IsA("Model") then
		treeRoot = existing
	else
		treeRoot = Instance.new("Model")
		treeRoot.Name = "TreeRoot"
		treeRoot.Parent = Workspace
	end

	local existingRing = treeRoot:FindFirstChild("trunk_chop_ring")
	if existingRing and indexRadialRing(existingRing) then
		fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
		visualMode = "radial360_glb"
		return
	end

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

	buildRadialPlaceholder()
end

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

-- Находит ближайший ещё не прорубленный до шпильки сектор (layer < 6)
local function findTargetSector(sectorLayers: { number }, preferred: number): number?
	if (sectorLayers[preferred] or 0) < NUM_LAYERS then
		return preferred
	end
	for offset = 1, math.floor(NUM_SECTORS / 2) do
		local cw = ((preferred - 1 + offset) % NUM_SECTORS) + 1
		if (sectorLayers[cw] or 0) < NUM_LAYERS then
			return cw
		end
		local ccw = ((preferred - 1 - offset + NUM_SECTORS) % NUM_SECTORS) + 1
		if (sectorLayers[ccw] or 0) < NUM_LAYERS then
			return ccw
		end
	end
	return nil
end

function TreeService.syncVisual(sectorLayers: { number }?, ringsCleared: number, finished: boolean, sectorHp: { number }?)
	if not treeRoot then
		return
	end
	local m2s = Config.METERS_TO_STUDS

	for s = 1, NUM_SECTORS do
		local clearedLv = if finished then NUM_LAYERS else (if sectorLayers then (sectorLayers[s] or 0) else 0)
		local layers = radialChunks[s]
		local baseCFs = chunkBaseCFrames[s]
		local baseCols = chunkBaseColors[s]
		if layers then
			for l = 1, NUM_LAYERS do
				local part = layers[l]
				local carved = finished or (clearedLv >= l)
				setPartVisible(part, not carved, not carved)
				if part and not carved and baseCFs and baseCFs[l] then
					local baseCF = baseCFs[l]
					if l == clearedLv + 1 and sectorHp then
						local maxHp = Config.tree.layerNotchHp[l] or 18
						local curHp = sectorHp[s] or maxHp
						local steps = Config.tree.layerCrackSteps[l] or 3
						local wear = math.clamp(1 - (curHp / math.max(maxHp, 1)), 0, 0.999)
						local crackStep = math.floor(wear * steps)
						if crackStep > 0 then
							local frac = crackStep / steps
							local flat = Vector3.new(baseCF.Position.X, 0, baseCF.Position.Z)
							local inward = if flat.Magnitude > 0.01 then -flat.Unit else Vector3.new(0, 0, -1)
							local indentStuds = frac * 0.24 * m2s
							part.CFrame = (baseCF + inward * indentStuds) * CFrame.Angles(math.rad(frac * 5.5), 0, 0)
							if baseCols and baseCols[l] then
								part.Color = baseCols[l]:Lerp(Color3.fromRGB(224, 188, 134), frac * 0.35)
							end
						else
							part.CFrame = baseCF
							if baseCols and baseCols[l] then
								part.Color = baseCols[l]
							end
						end
					else
						part.CFrame = baseCF
						if baseCols and baseCols[l] then
							part.Color = baseCols[l]
						end
					end
				end
			end
		end
	end

	setPartVisible(spindlePart, not finished and not isFalling, not finished and not isFalling)

	-- Плавный крен ствола, когда сняты 4+ полных кольца (подсказывает близость финала без цифр!)
	if fallingAssembly and not isFalling and not finished then
		local leanDeg = if ringsCleared >= 4 then math.min((ringsCleared - 3) * 1.0, Config.treeVisual.maxStageLeanDeg) else 0
		local basePivot = CFrame.new(0, Config.treeVisual.chopYMidMeters * m2s, 0)
		fallingAssembly:PivotTo(basePivot * CFrame.Angles(math.rad(leanDeg), 0, 0))
	end
end

local function triggerFinaleFall(player: Player, data: any)
	if isFalling then
		return
	end
	isFalling = true
	data.finished = true
	data.spindleHp = 0
	for s = 1, NUM_SECTORS do
		data.sectorLayers[s] = NUM_LAYERS
		data.sectorHp[s] = 0
	end
	data.ringsCleared = NUM_LAYERS
	data.notchesBroken = NUM_SECTORS * NUM_LAYERS
	data.totalFelled += 1

	local bonusSawdust = economyService.sellSawdust(player, true)
	saveService.markDirty(player)
	economyService.pushState(player)
	TreeService.syncVisual(data.sectorLayers, data.ringsCleared, true, data.sectorHp)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "fell", {
			totalFelled = data.totalFelled,
			bonusSawdust = bonusSawdust,
			duration = Config.treeVisual.fallDurationSec,
		})
	end
	if onGnomeEvent then
		onGnomeEvent(player, "finale")
	end

	local fallYaw = math.atan2(lastFallDirXZ.X, lastFallDirXZ.Y)
	task.delay(0.3, function()
		if fallingAssembly then
			local base = fallingAssembly:GetPivot()
			local orientedBase = CFrame.new(base.Position) * CFrame.Angles(0, fallYaw, 0)
			fallingAssembly:PivotTo(orientedBase)
			Anim.fallTree(
				fallingAssembly,
				Config.treeVisual.fallDurationSec - 1.2,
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

-- Наносит скрытый урон в целевой сектор; каждые 3–5 ударов делает видимый надломчик, а при пробитии — выдаёт жёлуди!
function TreeService.applyDamage(
	player: Player,
	damage: number,
	source: "player" | "beaver",
	hitPos: Vector3?,
	sawdustGained: number?
)
	local data = saveService.get(player)
	if not data or data.finished or isFalling or damage <= 0 then
		return
	end

	local layers = data.sectorLayers
	local hps = data.sectorHp
	local hitSector = pickSectorForHitPos(hitPos)
	if hitPos and (hitPos.X * hitPos.X + hitPos.Z * hitPos.Z) > 0.1 then
		lastFallDirXZ = Vector2.new(-hitPos.X, -hitPos.Z).Unit
	end

	local poppedEvents: { { pos: Vector3, acorns: number, layer: number } } = {}
	local crackEvents: { { pos: Vector3, step: number, steps: number } } = {}
	local ringBonuses: { { ring: number, acorns: number } } = {}
	local felled = false
	local rem = damage

	while rem > 1e-6 do
		local tgt = findTargetSector(layers, hitSector)
		if not tgt then
			-- Все 144 выемки сняты — бьём тонкую центральную шпильку!
			data.spindleHp -= rem
			rem = 0
			if data.spindleHp <= 0 then
				data.spindleHp = 0
				felled = true
			end
			break
		end

		local curLayer = layers[tgt] or 0 -- 0..5
		local maxLayerHp = Config.tree.layerNotchHp[curLayer + 1] or 5
		local steps = Config.tree.layerCrackSteps[curLayer + 1] or 3
		local curHp = hps[tgt] or maxLayerHp
		local prevStep = math.floor(math.clamp(1 - curHp / math.max(maxLayerHp, 1), 0, 0.999) * steps)
		local take = math.min(rem, curHp)
		curHp -= take
		rem -= take

		if curHp <= 1e-6 then
			local brokeLayer = curLayer + 1 -- 1..6
			layers[tgt] = brokeLayer
			data.notchesBroken += 1

			local acornDrop = Config.tree.layerAcornDrop[brokeLayer] or 1
			economyService.addAcorns(player, acornDrop)

			local popPos = Vector3.new(0, Config.treeVisual.chopYMidMeters * Config.METERS_TO_STUDS, 2.2 * Config.METERS_TO_STUDS)
			if radialChunks[tgt] and radialChunks[tgt][brokeLayer] then
				popPos = radialChunks[tgt][brokeLayer].Position
			end
			table.insert(poppedEvents, {
				pos = popPos,
				acorns = acornDrop,
				layer = brokeLayer,
			})

			if brokeLayer < NUM_LAYERS then
				hps[tgt] = Config.tree.layerNotchHp[brokeLayer + 1]
			else
				hps[tgt] = 0
			end

			-- Проверяем, завершено ли очередное полное 360° кольцо!
			local minLv = NUM_LAYERS
			for s = 1, NUM_SECTORS do
				if (layers[s] or 0) < minLv then
					minLv = layers[s] or 0
				end
			end
			if minLv > data.ringsCleared then
				for r = data.ringsCleared + 1, minLv do
					local bonus = Config.tree.layerRingBonus[r] or 10
					economyService.addAcorns(player, bonus)
					table.insert(ringBonuses, { ring = r, acorns = bonus })
				end
				data.ringsCleared = minLv
			end
		else
			hps[tgt] = curHp
			local nextStep = math.floor(math.clamp(1 - curHp / math.max(maxLayerHp, 1), 0, 0.999) * steps)
			if nextStep > prevStep then
				local cPos = Vector3.new(0, Config.treeVisual.chopYMidMeters * Config.METERS_TO_STUDS, 2.2 * Config.METERS_TO_STUDS)
				if radialChunks[tgt] and radialChunks[tgt][curLayer + 1] then
					cPos = radialChunks[tgt][curLayer + 1].Position
				end
				table.insert(crackEvents, { pos = cPos, step = nextStep, steps = steps })
			end
		end
	end

	saveService.markDirty(player)
	TreeService.syncVisual(layers, data.ringsCleared, data.finished, hps)

	-- ВАЖНО: клиенту НИКОГДА не отправляется damage или treeHp! Только визуальные эффекты и жёлуди!
	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "hit", {
			source = source,
			tool = data.activeTool,
			hitPos = hitPos,
			sawdust = sawdustGained or 0,
		})
		for _, cr in ipairs(crackEvents) do
			feedbackRemote:FireClient(player, "micro_crack", {
				pos = cr.pos,
				step = cr.step,
				steps = cr.steps,
			})
		end
		for _, pop in ipairs(poppedEvents) do
			feedbackRemote:FireClient(player, "chunk_pop", {
				pos = pop.pos,
				acorns = pop.acorns,
				layer = pop.layer,
			})
		end
		for _, rb in ipairs(ringBonuses) do
			feedbackRemote:FireClient(player, "ring_clear", {
				ring = rb.ring,
				acorns = rb.acorns,
			})
			if onGnomeEvent then
				if rb.ring == 1 then
					onGnomeEvent(player, "ring_1")
				elseif rb.ring == 3 then
					onGnomeEvent(player, "ring_3")
				elseif rb.ring == 6 then
					onGnomeEvent(player, "ring_5")
				end
			end
		end
	end

	if felled then
		triggerFinaleFall(player, data)
	else
		economyService.pushState(player)
	end
end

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
	TreeService.syncVisual(data.sectorLayers, data.ringsCleared, false, data.sectorHp)

	if onRestartReset then
		onRestartReset(player)
	end
	economyService.applyWalkSpeed(player)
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
	TreeService.syncVisual(nil, 0, false)
	print("[TreeService] Инициализирован v2 24×6 The Forest режим (без цифр HP): " .. visualMode)
end

return TreeService
