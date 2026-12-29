--!strict
--[[
	TreeService.lua — Управление одним гигантским деревом (10 стадий, плавный V-надруб, падение).
	Автоматически подстраивается под доступные в ReplicatedStorage/Assets/Trees модели:
	  1. Лучший режим: trunk_base_vplug (2 узла trunk_socket + trunk_plug) + trunk_lower/trunk_upper
	     — плавное вдвигание V-пробки на каждом ударе без рывков + падение от пня 1.80 м в финале.
	  2. Резервный режим: trunk_base_cut01..10 (предварительно клонированные стадии,
	     подмена прозрачностью/видимостью без пересоздания инстансов).
	  3. Демо-режим (до импорта GLB): аккуратная стилизованная заглушка из Parts,
	     чтобы режим сразу работал из коробки по нажатию Play в Studio!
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

-- Ссылки на визуальные узлы дерева в Workspace/TreeRoot
local treeRoot: Model = nil :: any
local fallingAssembly: Model? = nil
local vplugPart: BasePart? = nil
local vplugBaseCFrame: CFrame? = nil
local trunkSocketModel: Instance? = nil
local trunkIntactModel: Instance? = nil
local trunkLowerModel: Instance? = nil
local trunkUpperModel: Instance? = nil
local cutStageModels: { [number]: Instance } = {}
local currentMode: "vplug" | "stages" | "placeholder" = "placeholder"
local isFalling = false

local function setModelVisible(inst: Instance?, visible: boolean, collide: boolean?)
	if not inst then
		return
	end
	local useCollide = if collide == nil then visible else collide
	local function apply(p: BasePart)
		p.Transparency = if visible then 0 else 1
		p.CanCollide = useCollide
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

-- Вычисляет суммарный прогресс разрушения ствола (0.0 .. 1.0) по всем 10 стадиям
local function computeTotalProgress(stage: number, treeHp: number, finished: boolean): number
	if finished then
		return 1
	end
	local maxHp = Config.getStageMaxHp(stage)
	local frac = 1 - math.clamp(treeHp / math.max(maxHp, 1), 0, 1)
	return math.clamp(((stage - 1) + frac) / Config.maxStage, 0, 1)
end

-- Находит или создаёт визуальную структуру Workspace/TreeRoot
local function bindTreeVisuals()
	local existing = Workspace:FindFirstChild("TreeRoot")
	if existing and existing:IsA("Model") then
		treeRoot = existing
	else
		treeRoot = Instance.new("Model")
		treeRoot.Name = "TreeRoot"
		treeRoot.Parent = Workspace
	end

	local assets = ReplicatedStorage:FindFirstChild("Assets")
	local treesFolder = assets and assets:FindFirstChild("Trees")

	-- Проверяем, загружены ли V-пробка и разделённый ствол
	local vplugTemplate = treesFolder and treesFolder:FindFirstChild("trunk_base_vplug")
	local intactTemplate = treesFolder and treesFolder:FindFirstChild("trunk_base")
	local lowerTemplate = treesFolder and treesFolder:FindFirstChild("trunk_lower")
	local upperTemplate = treesFolder and treesFolder:FindFirstChild("trunk_upper")

	-- Если в TreeRoot уже стоит собранная сцена с trunk_plug, просто цепляемся к ней
	local existingPlug = treeRoot:FindFirstChild("trunk_plug", true)
	if existingPlug and existingPlug:IsA("BasePart") then
		vplugPart = existingPlug
		vplugBaseCFrame = existingPlug.CFrame
		trunkSocketModel = treeRoot:FindFirstChild("trunk_base_vplug") or existingPlug.Parent
		trunkIntactModel = treeRoot:FindFirstChild("trunk_base")
		trunkLowerModel = treeRoot:FindFirstChild("trunk_lower")
		trunkUpperModel = treeRoot:FindFirstChild("trunk_upper")
		fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
		currentMode = "vplug"
		return
	end

	if vplugTemplate then
		-- Режим 1: Плавная V-пробка из Assets/Trees
		local vplugClone = vplugTemplate:Clone()
		vplugClone.Name = "trunk_base_vplug"
		vplugClone.Parent = treeRoot
		trunkSocketModel = vplugClone
		local plug = vplugClone:FindFirstChild("trunk_plug", true)
		if plug and plug:IsA("BasePart") then
			vplugPart = plug
			vplugBaseCFrame = plug.CFrame
		end
		if intactTemplate then
			local intact = intactTemplate:Clone()
			intact.Name = "trunk_base"
			intact.Parent = treeRoot
			trunkIntactModel = intact
		end
		if lowerTemplate then
			local lower = lowerTemplate:Clone()
			lower.Name = "trunk_lower"
			lower.Parent = treeRoot
			trunkLowerModel = lower
			setModelVisible(lower, false, false)
		end
		if upperTemplate then
			local upper = upperTemplate:Clone()
			upper.Name = "trunk_upper"
			upper.Parent = treeRoot
			trunkUpperModel = upper
			setModelVisible(upper, false, false)
		end
		fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
		currentMode = "vplug"
		return
	end

	-- Режим 2: 10 предклонированных стадий trunk_base_cut01..10
	if treesFolder and treesFolder:FindFirstChild("trunk_base_cut01") then
		for i = 1, Config.maxStage do
			local cname = string.format("trunk_base_cut%02d", i)
			local tpl = treesFolder:FindFirstChild(cname)
			if tpl then
				local clone = tpl:Clone()
				clone.Name = cname
				clone.Parent = treeRoot
				setModelVisible(clone, false, false)
				cutStageModels[i] = clone
			end
		end
		fallingAssembly = treeRoot:FindFirstChild("FallingAssembly") :: Model?
		currentMode = "stages"
		return
	end

	-- Режим 3: Заглушка (плейсхолдер из Parts), чтобы игра работала сразу без импорта GLB
	currentMode = "placeholder"
	local existingFallback = treeRoot:FindFirstChild("FallingAssembly")
	if existingFallback and existingFallback:IsA("Model") then
		fallingAssembly = existingFallback
		local plugP = treeRoot:FindFirstChild("PlaceholderVPlug", true)
		if plugP and plugP:IsA("BasePart") then
			vplugPart = plugP
			vplugBaseCFrame = plugP.CFrame
		end
		return
	end

	local m2s = Config.METERS_TO_STUDS
	local splitStuds = Config.treeVisual.splitHeightMeters * m2s

	-- Пень (стоит в земле 0..1.8 м)
	local stump = Instance.new("Part")
	stump.Name = "PlaceholderStump"
	stump.Shape = Enum.PartType.Cylinder
	stump.Size = Vector3.new(splitStuds, 4.8 * m2s, 4.8 * m2s)
	stump.CFrame = CFrame.new(0, splitStuds * 0.5, 0) * CFrame.Angles(0, 0, math.rad(90))
	stump.Color = Color3.fromRGB(110, 74, 46)
	stump.Material = Enum.Material.Wood
	stump.Anchored = true
	stump.Parent = treeRoot
	trunkLowerModel = stump

	-- Падающая верхняя часть (1.8..23 м + крона) с пивотом ровно на высоте среза 1.8 м
	local fallModel = Instance.new("Model")
	fallModel.Name = "FallingAssembly"
	fallModel.Parent = treeRoot

	local pivotAnchor = Instance.new("Part")
	pivotAnchor.Name = "FallPivot"
	pivotAnchor.Size = Vector3.new(1, 1, 1)
	pivotAnchor.CFrame = CFrame.new(0, splitStuds, 0)
	pivotAnchor.Transparency = 1
	pivotAnchor.CanCollide = false
	pivotAnchor.Anchored = true
	pivotAnchor.Parent = fallModel
	fallModel.PrimaryPart = pivotAnchor

	local upperLen = (23.0 - Config.treeVisual.splitHeightMeters) * m2s
	local upperTrunk = Instance.new("Part")
	upperTrunk.Name = "PlaceholderUpperTrunk"
	upperTrunk.Shape = Enum.PartType.Cylinder
	upperTrunk.Size = Vector3.new(upperLen, 4.2 * m2s, 4.2 * m2s)
	upperTrunk.CFrame = CFrame.new(0, splitStuds + upperLen * 0.5, 0) * CFrame.Angles(0, 0, math.rad(90))
	upperTrunk.Color = Color3.fromRGB(124, 84, 52)
	upperTrunk.Material = Enum.Material.Wood
	upperTrunk.Anchored = true
	upperTrunk.Parent = fallModel

	-- Визуальный надруб (светлый брусок V-пробки на +Z, который уходит вглубь с каждым ударом)
	local notch = Instance.new("Part")
	notch.Name = "PlaceholderVPlug"
	notch.Size = Vector3.new(2.2 * m2s, 1.1 * m2s, 0.9 * m2s)
	notch.CFrame = CFrame.new(0, 1.35 * m2s, 2.35 * m2s)
	notch.Color = Color3.fromRGB(205, 172, 122)
	notch.Material = Enum.Material.WoodPlanks
	notch.Anchored = true
	notch.CanCollide = false
	notch.Parent = fallModel
	vplugPart = notch
	vplugBaseCFrame = notch.CFrame

	-- Крона из 4 перекрывающихся шаров по координатам sborka-sceny-roblox.md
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
end

-- Обновляет внешний вид ствола под текущую стадию и прогресс (без создания новых объектов!)
function TreeService.syncVisual(stage: number, treeHp: number, finished: boolean)
	if not treeRoot then
		return
	end
	local totalProgress = computeTotalProgress(stage, treeHp, finished)
	local m2s = Config.METERS_TO_STUDS

	if currentMode == "vplug" then
		-- До первого удара показываем целый ствол (если есть), после — сокет + скользящую пробку
		local showCut = totalProgress > 0.001
		if trunkIntactModel then
			setModelVisible(trunkIntactModel, not showCut and not isFalling, not showCut and not isFalling)
		end
		if trunkSocketModel then
			setModelVisible(trunkSocketModel, showCut and not isFalling, showCut and not isFalling)
		end
		if vplugPart and vplugBaseCFrame then
			local slideStuds = totalProgress * Config.treeVisual.vplugMaxSlideMeters * m2s
			vplugPart.CFrame = vplugBaseCFrame * CFrame.new(0, 0, -slideStuds)
		end

	elseif currentMode == "stages" then
		local activeIdx = math.clamp(stage, 1, Config.maxStage)
		for i, mdl in pairs(cutStageModels) do
			setModelVisible(mdl, (i == activeIdx) and not isFalling, (i == activeIdx) and not isFalling)
		end

	else
		-- Плейсхолдер: вдвигаем брусок надруба внутрь + расширяем тёмный срез
		if vplugPart and vplugBaseCFrame then
			local slideStuds = totalProgress * 1.8 * m2s
			vplugPart.CFrame = vplugBaseCFrame * CFrame.new(0, 0, -slideStuds)
			vplugPart.Transparency = if totalProgress > 0.001 then 0 else 1
		end
	end

	-- Накопленный наклон на стадиях 7..9 (+1° за стадию в сторону надруба)
	if fallingAssembly and not isFalling and not finished then
		local leanDeg = 0
		if stage >= 7 then
			leanDeg = math.min(stage - 6, Config.treeVisual.maxStageLeanDeg)
		end
		local basePivot = CFrame.new(0, Config.treeVisual.splitHeightMeters * m2s, 0)
		fallingAssembly:PivotTo(basePivot * CFrame.Angles(math.rad(leanDeg), 0, 0))
	end
end

-- Запускает финальное падение гигантского дерева (стадия 10 -> 0 HP)
local function triggerFinaleFall(player: Player, data: any)
	if isFalling then
		return
	end
	isFalling = true
	data.finished = true
	data.treeHp = 0
	data.totalFelled += 1

	-- Продаём остаток древесины в инвентаре, чтобы игрок увидел честный итог монет
	local bonusCoins = economyService.sellWood(player, true)
	saveService.markDirty(player)
	economyService.pushState(player)

	-- Переключаем нижнюю часть на пень 1.80 м + падающий верх (если загружены раздельные модели)
	if currentMode == "vplug" then
		setModelVisible(trunkIntactModel, false, false)
		setModelVisible(trunkSocketModel, false, false)
		setModelVisible(trunkLowerModel, true, true)
		setModelVisible(trunkUpperModel, true, true)
	end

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

	-- Замах тишины (0.3 с) -> падение 0..85° вокруг среза пня 1.80 м
	task.delay(0.3, function()
		if fallingAssembly then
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

-- Наносит урон дереву от игрока или бобра (единый источник истины!)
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
	TreeService.syncVisual(data.stage, data.treeHp, data.finished)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		local maxHp = Config.getStageMaxHp(data.stage)
		feedbackRemote:FireClient(player, "hit", {
			damage = math.floor(damage + 0.5),
			source = source,
			hitPos = hitPos,
			stage = data.stage,
			totalProgress = computeTotalProgress(data.stage, data.treeHp, data.finished),
			stageHpRatio = math.clamp(data.treeHp / math.max(maxHp, 1), 0, 1),
		})
		if stageChanged then
			feedbackRemote:FireClient(player, "stage", { stage = data.stage })
		end
	end

	-- Реплики гнома на ключевых стадиях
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

	-- Копируем поля в существующую таблицу кеша
	for k, v in pairs(fresh) do
		data[k] = v
	end
	saveService.markDirty(player)

	-- Возвращаем дерево в исходное вертикальное положение
	local m2s = Config.METERS_TO_STUDS
	if fallingAssembly then
		fallingAssembly:PivotTo(CFrame.new(0, Config.treeVisual.splitHeightMeters * m2s, 0))
	end
	if currentMode == "vplug" then
		setModelVisible(trunkLowerModel, false, false)
		setModelVisible(trunkUpperModel, false, false)
	end
	TreeService.syncVisual(data.stage, data.treeHp, false)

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
	TreeService.syncVisual(1, Config.getStageMaxHp(1), false)
	print("[TreeService] Инициализирован, режим визуала: " .. currentMode)
end

return TreeService
