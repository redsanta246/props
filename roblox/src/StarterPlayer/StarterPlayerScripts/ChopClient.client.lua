--!strict
--[[
	ChopClient.client.lua — Ввод игрока v2:
	  • Удержание и тап по дереву (с частотой активного инструмента: Руки / Топор / Бензопила).
	  • Клавиши 1 (Топор/Руки) и 2 (Бензопила) для мгновенного свитча на ПК (на телефоне — кнопки в HUD).
	  • Автосдача опилок из рюкзака при подходе к прилавку Торговца!
]]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local Remotes = ReplicatedStorage:WaitForChild("Remotes")
local ChopRequest = Remotes:WaitForChild("ChopRequest") :: RemoteEvent
local SwapToolRequest = Remotes:WaitForChild("SwapToolRequest") :: RemoteEvent
local SellRequest = Remotes:WaitForChild("SellRequest") :: RemoteEvent
local StateUpdate = Remotes:WaitForChild("StateUpdate") :: RemoteEvent
local FeedbackRemote = Remotes:WaitForChild("Feedback") :: RemoteEvent

local player = Players.LocalPlayer
local camera = Workspace.CurrentCamera
local m2s = Config.METERS_TO_STUDS

local state = {
	activeTool = "hands",
	hasAxe = false,
	axeSpdLv = 0,
	hasSaw = false,
	sawdustBag = 0,
	overheated = false,
	finished = false,
}

StateUpdate.OnClientEvent:Connect(function(payload: any)
	if type(payload) ~= "table" then
		return
	end
	if payload.activeTool ~= nil then state.activeTool = payload.activeTool end
	if payload.hasAxe ~= nil then state.hasAxe = payload.hasAxe end
	if payload.axeSpdLv ~= nil then state.axeSpdLv = payload.axeSpdLv end
	if payload.hasSaw ~= nil then state.hasSaw = payload.hasSaw end
	if payload.sawdustBag ~= nil then state.sawdustBag = payload.sawdustBag end
	if payload.overheated ~= nil then state.overheated = payload.overheated end
	if payload.finished ~= nil then state.finished = payload.finished end
end)

FeedbackRemote.OnClientEvent:Connect(function(kind: string, data: any)
	if kind == "heat_update" and type(data) == "table" then
		if data.overheated ~= nil then
			state.overheated = data.overheated == true
		end
	elseif kind == "saw_overheat" then
		state.overheated = true
	elseif kind == "saw_cooled" then
		state.overheated = false
	end
end)

-- Пульсирующий круг-прицел у дерева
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
ringPart.CFrame = CFrame.new(0, 1.75 * m2s, 2.45 * m2s) * CFrame.Angles(0, math.rad(90), 0)
ringPart.Parent = Workspace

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
local lastHitPos = Vector3.new(0, 1.75 * m2s, 2.45 * m2s)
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
	local effRate = Config.getActiveToolRate(state.activeTool, state.hasAxe, state.axeSpdLv, state.hasSaw)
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

UserInputService.InputBegan:Connect(function(input: InputObject, gameProcessed: boolean)
	if gameProcessed then
		return
	end
	-- Быстрый свитч на ПК: 1 = Топор (или Руки), 2 = Бензопила
	if input.KeyCode == Enum.KeyCode.One then
		if state.hasAxe then
			SwapToolRequest:FireServer("axe")
		else
			SwapToolRequest:FireServer("hands")
		end
		return
	elseif input.KeyCode == Enum.KeyCode.Two then
		if state.hasSaw then
			SwapToolRequest:FireServer("chainsaw")
		end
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

RunService.Heartbeat:Connect(function()
	local now = os.clock()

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
		-- Цвет прицела: красный при перегретой пиле, оранжевый при пилении, зелёный при топоре/руках
		if state.activeTool == "chainsaw" and state.overheated then
			ringPart.Color = Color3.fromRGB(235, 72, 62)
		elseif state.activeTool == "chainsaw" then
			ringPart.Color = Color3.fromRGB(255, 166, 72)
		else
			ringPart.Color = Color3.fromRGB(127, 214, 160)
		end
		ringPart.Transparency = 0.35
	else
		ringPart.Transparency = 1
	end

	-- Автосдача опилок при подходе к прилавку Торговца
	if state.sawdustBag > 0 and (now - lastAutoSellAt) > 1.1 then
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
