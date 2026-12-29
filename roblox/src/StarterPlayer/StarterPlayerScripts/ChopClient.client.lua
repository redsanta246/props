--!strict
--[[
	ChopClient.client.lua — Ввод игрока: работают ОБА режима — и удержание, и тап!
	  • Держишь палец (или ЛКМ) на дереве (или рядом с деревом) — удары идут автоматически
	    с частотой текущего топора + прокачки скорости.
	  • Короткий тап тоже мгновенно отправляет удар (без задержки).
	  • Пока держишь — у дерева пульсирует круг-прицел (понятно без текстового обучения).
	  • Когда подходишь к торговцу с древесиной — автоматическая продажа (или по кнопке в HUD).
	  • Первые 10 секунд для новичка показывает ненавязчивую стрелку-указатель над стволом.
]]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local Remotes = ReplicatedStorage:WaitForChild("Remotes")
local ChopRequest = Remotes:WaitForChild("ChopRequest") :: RemoteEvent
local SellRequest = Remotes:WaitForChild("SellRequest") :: RemoteEvent
local StateUpdate = Remotes:WaitForChild("StateUpdate") :: RemoteEvent

local player = Players.LocalPlayer
local camera = Workspace.CurrentCamera
local m2s = Config.METERS_TO_STUDS

-- Клиентское состояние (приходит с сервера)
local state = {
	toolIndex = 0,
	speedLvl = 0,
	wood = 0,
	hasCart = false,
	finished = false,
}

StateUpdate.OnClientEvent:Connect(function(payload: any)
	if type(payload) ~= "table" then
		return
	end
	if payload.toolIndex ~= nil then state.toolIndex = payload.toolIndex end
	if payload.speedLvl ~= nil then state.speedLvl = payload.speedLvl end
	if payload.wood ~= nil then state.wood = payload.wood end
	if payload.hasCart ~= nil then state.hasCart = payload.hasCart end
	if payload.finished ~= nil then state.finished = payload.finished end
end)

-- Пульсирующий круг-прицел у дерева (показывается, пока игрок держит палец / ЛКМ)
local ringPart = Instance.new("Part")
ringPart.Name = "ChopTargetRing"
ringPart.Shape = Enum.PartType.Cylinder
ringPart.Anchored = true
ringPart.CanCollide = false
ringPart.CastShadow = false
ringPart.Material = Enum.Material.Neon
ringPart.Color = Color3.fromRGB(127, 214, 160)
ringPart.Transparency = 1
ringPart.Size = Vector3.new(0.18, 2.2 * m2s, 2.2 * m2s)
ringPart.CFrame = CFrame.new(0, 1.35 * m2s, 2.45 * m2s) * CFrame.Angles(0, math.rad(90), 0)
ringPart.Parent = Workspace

-- Короткая стрелка-подсказка первые 10 секунд игры (исчезает сразу после первого удара)
local tutorialGui = Instance.new("BillboardGui")
tutorialGui.Name = "FirstChopArrow"
tutorialGui.Size = UDim2.fromOffset(180, 70)
tutorialGui.StudsOffset = Vector3.new(0, 3.2 * m2s, 0)
tutorialGui.AlwaysOnTop = true
tutorialGui.Adornee = ringPart
tutorialGui.Parent = ringPart

local arrowLabel = Instance.new("TextLabel")
arrowLabel.Size = UDim2.fromScale(1, 1)
arrowLabel.BackgroundTransparency = 1
arrowLabel.TextColor3 = Color3.fromRGB(255, 236, 140)
arrowLabel.TextStrokeTransparency = 0.25
arrowLabel.Font = Enum.Font.GothamBlack
arrowLabel.TextScaled = true
arrowLabel.Text = "▼ ДЕРЖИ ИЛИ ТАПАЙ ▼"
arrowLabel.Parent = tutorialGui

local tutorialAlive = true
task.delay(10, function()
	tutorialAlive = false
	if tutorialGui.Parent then
		tutorialGui.Enabled = false
	end
end)

local isHolding = false
local lastSentAt = 0
local lastHitPos = Vector3.new(0, 1.35 * m2s, 2.45 * m2s)
local lastAutoSellAt = 0

local function isPartOfTree(inst: Instance?): boolean
	local cur = inst
	while cur and cur ~= Workspace do
		if cur.Name == "TreeRoot" then
			return true
		end
		cur = cur.Parent
	end
	return false
end

local function isNearTree(): boolean
	local char = player.Character
	local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
	if not root then
		return false
	end
	local treePos = Config.sceneMeters.tree * m2s
	local dist = Vector3.new(root.Position.X - treePos.X, 0, root.Position.Z - treePos.Z).Magnitude
	return dist <= Config.chopRangeMeters * m2s
end

local function raycastTreeAtScreen(screenPos: Vector2): Vector3?
	if not camera then
		camera = Workspace.CurrentCamera
	end
	if not camera then
		return nil
	end
	local unitRay = camera:ViewportPointToRay(screenPos.X, screenPos.Y)
	local params = RaycastParams.new()
	params.FilterType = Enum.RaycastFilterType.Include
	local treeRoot = Workspace:FindFirstChild("TreeRoot")
	if not treeRoot then
		return nil
	end
	params.FilterDescendantsInstances = { treeRoot }
	local result = Workspace:Raycast(unitRay.Origin, unitRay.Direction * 250, params)
	if result and isPartOfTree(result.Instance) then
		return result.Position
	end
	return nil
end

local function defaultHitFacingPlayer(): Vector3
	local treePos = Config.sceneMeters.tree * m2s
	local y = Config.treeVisual.chopYMidMeters * m2s
	local char = player.Character
	local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
	if root then
		local flat = Vector3.new(root.Position.X - treePos.X, 0, root.Position.Z - treePos.Z)
		if flat.Magnitude > 0.01 then
			return Vector3.new(treePos.X, y, treePos.Z) + flat.Unit * (2.4 * m2s)
		end
	end
	return Vector3.new(treePos.X, y, treePos.Z + 2.4 * m2s)
end

local function tryFireChop(hitPos: Vector3?)
	if state.finished then
		return
	end
	local effRate = Config.getEffectiveRate(state.toolIndex, state.speedLvl)
	local interval = 1 / math.max(effRate, 0.5)
	local now = os.clock()
	if (now - lastSentAt) < interval * 0.96 then
		return
	end
	if not isNearTree() then
		return
	end
	lastSentAt = now
	if hitPos then
		lastHitPos = hitPos
	end
	if tutorialAlive then
		tutorialAlive = false
		tutorialGui.Enabled = false
	end
	ChopRequest:FireServer(lastHitPos)
end

-- Нажатие (тап + начало удержания) на телефоне и ПК
UserInputService.InputBegan:Connect(function(input: InputObject, gameProcessed: boolean)
	if gameProcessed then
		return
	end
	if input.UserInputType == Enum.UserInputType.Touch or input.UserInputType == Enum.UserInputType.MouseButton1 then
		local hit = raycastTreeAtScreen(Vector2.new(input.Position.X, input.Position.Y))
		if hit or isNearTree() then
			isHolding = true
			tryFireChop(hit or defaultHitFacingPlayer())
		end
	end
end)

UserInputService.InputChanged:Connect(function(input: InputObject, gameProcessed: boolean)
	if gameProcessed or not isHolding then
		return
	end
	if input.UserInputType == Enum.UserInputType.Touch or input.UserInputType == Enum.UserInputType.MouseMovement then
		local hit = raycastTreeAtScreen(Vector2.new(input.Position.X, input.Position.Y))
		if hit then
			lastHitPos = hit
		end
	end
end)

UserInputService.InputEnded:Connect(function(input: InputObject)
	if input.UserInputType == Enum.UserInputType.Touch or input.UserInputType == Enum.UserInputType.MouseButton1 then
		isHolding = false
	end
end)

-- Основной цикл: авто-удары при удержании, пульсация прицела, автопродажа при подходе к торговцу
RunService.Heartbeat:Connect(function()
	local now = os.clock()

	-- 1. Цикл ударов при удержании + индикатор-прицел с любой стороны ствола (360°)
	if isHolding and not state.finished and isNearTree() then
		tryFireChop(lastHitPos)
		local pulse = 1 + 0.14 * math.sin(now * 10)
		local ringDiam = 1.65 * m2s * pulse
		local treePos = Config.sceneMeters.tree * m2s
		local hitY = math.clamp(
			lastHitPos.Y,
			Config.treeVisual.chopYBotMeters * m2s,
			Config.treeVisual.chopYTopMeters * m2s
		)
		local flatOut = Vector3.new(lastHitPos.X - treePos.X, 0, lastHitPos.Z - treePos.Z)
		local radialDir = if flatOut.Magnitude > 0.01 then flatOut.Unit else Vector3.new(0, 0, 1)
		local ringPos = Vector3.new(lastHitPos.X, hitY, lastHitPos.Z) + radialDir * 0.25
		ringPart.Size = Vector3.new(0.14, ringDiam, ringDiam)
		ringPart.CFrame = CFrame.lookAt(ringPos, ringPos + radialDir) * CFrame.Angles(0, math.rad(90), 0)
		ringPart.Transparency = 0.35
	else
		ringPart.Transparency = 1
	end

	-- 2. Автопродажа при подходе к прилавку торговца (если нет тележки и в инвентаре есть древесина)
	if not state.hasCart and state.wood > 0 and (now - lastAutoSellAt) > 1.2 then
		local char = player.Character
		local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
		if root then
			local shopPos = Config.sceneMeters.shop * m2s
			local flatDist = Vector3.new(root.Position.X - shopPos.X, 0, root.Position.Z - shopPos.Z).Magnitude
			if flatDist <= Config.merchantRangeMeters * m2s then
				lastAutoSellAt = now
				SellRequest:FireServer()
			end
		end
	end
end)
