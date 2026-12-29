--!strict
--[[
	Bootstrap.server.lua — Главная точка входа сервера «Гигантское дерево».
	Подключает все сервисы в строгом порядке:
	  1. Создаёт ReplicatedStorage/Remotes и папки Assets (если их ещё нет).
	  2. Гарантирует базовую сцену (земля, спавн, прилавок торговца, гном на пне) —
	     если модели Hero уже расставлены через StudioSetup.lua, заглушки не создаются!
	  3. Запускает SaveService -> EconomyService -> TreeService -> BeaverService -> ChopService.
	  4. Подключает RemoteEvents (BuyRequest, SellRequest, RestartRequest) и вход/выход игроков.
]]

local CollectionService = game:GetService("CollectionService")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerScriptService = game:GetService("ServerScriptService")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local SaveService = require(ServerScriptService:WaitForChild("SaveService"))
local EconomyService = require(ServerScriptService:WaitForChild("EconomyService"))
local TreeService = require(ServerScriptService:WaitForChild("TreeService"))
local ChopService = require(ServerScriptService:WaitForChild("ChopService"))
local BeaverService = require(ServerScriptService:WaitForChild("BeaverService"))

local function ensureFolder(parent: Instance, name: string): Folder
	local f = parent:FindFirstChild(name)
	if f and f:IsA("Folder") then
		return f
	end
	local created = Instance.new("Folder")
	created.Name = name
	created.Parent = parent
	return created
end

local function ensureRemote(parent: Folder, name: string): RemoteEvent
	local r = parent:FindFirstChild(name)
	if r and r:IsA("RemoteEvent") then
		return r
	end
	local created = Instance.new("RemoteEvent")
	created.Name = name
	created.Parent = parent
	return created
end

-- Создаёт минимальные ориентиры (земля, спавн, лавка торговца, гном на пне),
-- если пользователь ещё не импортировал .glb модели через StudioSetup.lua
local function ensurePlayableEnvironment()
	local m2s = Config.METERS_TO_STUDS

	-- 1. Ровная травяная земля 200x2x200 м (если в Workspace нет земли)
	if not Workspace:FindFirstChild("Baseplate") and not Workspace:FindFirstChild("Ground") then
		local ground = Instance.new("Part")
		ground.Name = "Ground"
		ground.Size = Vector3.new(200 * m2s, 2 * m2s, 200 * m2s)
		ground.Position = Vector3.new(0, -1 * m2s, 0)
		ground.Color = Color3.fromRGB(92, 138, 71)
		ground.Material = Enum.Material.Grass
		ground.Anchored = true
		ground.Parent = Workspace
	end

	-- 2. Точка появления игрока лицом к надрубу дерева (+Z -> 0)
	if not Workspace:FindFirstChild("SpawnLocation") then
		local sp = Instance.new("SpawnLocation")
		sp.Name = "SpawnLocation"
		sp.Size = Vector3.new(8, 1, 8)
		sp.CFrame = CFrame.lookAt(
			Config.sceneMeters.spawn * m2s,
			Vector3.new(0, Config.sceneMeters.spawn.Y * m2s, 0)
		)
		sp.Transparency = 1
		sp.CanCollide = false
		sp.Anchored = true
		sp.Duration = 0
		sp.Parent = Workspace
	end

	local hero = ensureFolder(Workspace, "Hero")
	CollectionService:AddTag(hero, "Hero")

	-- 3. Зона торговца (если merchant_stand ещё не импортирован)
	if not hero:FindFirstChild("merchant_stand") and not hero:FindFirstChild("PlaceholderMerchant") then
		local shopPos = Config.sceneMeters.shop * m2s
		local stall = Instance.new("Model")
		stall.Name = "PlaceholderMerchant"

		local counter = Instance.new("Part")
		counter.Name = "Counter"
		counter.Size = Vector3.new(3.0 * m2s, 1.1 * m2s, 1.4 * m2s)
		counter.CFrame = CFrame.new(shopPos + Vector3.new(0, 0.55 * m2s, 0)) * CFrame.Angles(0, math.rad(90), 0)
		counter.Color = Color3.fromRGB(146, 98, 56)
		counter.Material = Enum.Material.WoodPlanks
		counter.Anchored = true
		counter.Parent = stall

		local roof = Instance.new("Part")
		roof.Name = "Canopy"
		roof.Size = Vector3.new(3.4 * m2s, 0.3 * m2s, 1.8 * m2s)
		roof.CFrame = CFrame.new(shopPos + Vector3.new(0, 2.5 * m2s, 0)) * CFrame.Angles(0, math.rad(90), 0)
		roof.Color = Color3.fromRGB(196, 72, 54)
		roof.Material = Enum.Material.Fabric
		roof.Anchored = true
		roof.Parent = stall

		local signGui = Instance.new("BillboardGui")
		signGui.Size = UDim2.fromOffset(180, 50)
		signGui.StudsOffset = Vector3.new(0, 3.8 * m2s, 0)
		signGui.AlwaysOnTop = false
		signGui.MaxDistance = 90
		signGui.Parent = counter

		local lbl = Instance.new("TextLabel")
		lbl.Size = UDim2.fromScale(1, 1)
		lbl.BackgroundColor3 = Color3.fromRGB(26, 36, 30)
		lbl.BackgroundTransparency = 0.2
		lbl.TextColor3 = Color3.fromRGB(255, 224, 120)
		lbl.Font = Enum.Font.GothamBold
		lbl.TextScaled = true
		lbl.Text = "🪙 ТОРГОВЕЦ"
		lbl.Parent = signGui

		local corner = Instance.new("UICorner")
		corner.CornerRadius = UDim.new(0, 8)
		corner.Parent = lbl

		stall.PrimaryPart = counter
		stall.Parent = hero
		CollectionService:AddTag(stall, "Hero")
	end

	-- 4. Гном-колдун на пне у костра (если wizard_sit ещё не импортирован)
	if not hero:FindFirstChild("wizard_sit") and not hero:FindFirstChild("GnomeNPC") then
		local assets = ReplicatedStorage:FindFirstChild("Assets")
		local chars = assets and assets:FindFirstChild("Characters")
		local wizTemplate = chars and (chars:FindFirstChild("wizard_sit") or chars:FindFirstChild("wizard_stand"))

		local seatPos = Config.sceneMeters.gnomeSeat * m2s
		local treePos = Config.sceneMeters.tree * m2s
		local lookCF = CFrame.lookAt(seatPos, Vector3.new(treePos.X, seatPos.Y, treePos.Z))

		if wizTemplate and wizTemplate:IsA("Model") then
			local wiz = wizTemplate:Clone()
			wiz.Name = "GnomeNPC"
			wiz:PivotTo(lookCF)
			for _, d in ipairs(wiz:GetDescendants()) do
				if d:IsA("BasePart") then
					d.Anchored = true
				end
			end
			wiz.Parent = hero
			CollectionService:AddTag(wiz, "Hero")
		else
			local wiz = Instance.new("Model")
			wiz.Name = "GnomeNPC"

			local stump = Instance.new("Part")
			stump.Name = "PlaceholderStump"
			stump.Shape = Enum.PartType.Cylinder
			stump.Size = Vector3.new(0.45 * m2s, 0.8 * m2s, 0.8 * m2s)
			stump.CFrame = lookCF * CFrame.new(0, 0.225 * m2s, 0) * CFrame.Angles(0, 0, math.rad(90))
			stump.Color = Color3.fromRGB(110, 74, 44)
			stump.Material = Enum.Material.Wood
			stump.Anchored = true
			stump.Parent = wiz

			local body = Instance.new("Part")
			body.Name = "wizard_body"
			body.Size = Vector3.new(0.6 * m2s, 0.7 * m2s, 0.55 * m2s)
			body.CFrame = lookCF * CFrame.new(0, 0.80 * m2s, 0)
			body.Color = Color3.fromRGB(72, 62, 102)
			body.Material = Enum.Material.SmoothPlastic
			body.Anchored = true
			body.Parent = wiz

			local head = Instance.new("Part")
			head.Name = "wizard_head"
			head.Shape = Enum.PartType.Ball
			head.Size = Vector3.new(0.5 * m2s, 0.5 * m2s, 0.5 * m2s)
			head.CFrame = lookCF * CFrame.new(0, 1.30 * m2s, 0)
			head.Color = Color3.fromRGB(228, 198, 174)
			head.Material = Enum.Material.SmoothPlastic
			head.Anchored = true
			head.Parent = wiz

			local hat = Instance.new("Part")
			hat.Name = "Hat"
			hat.Size = Vector3.new(0.75 * m2s, 0.55 * m2s, 0.75 * m2s)
			hat.CFrame = lookCF * CFrame.new(0, 1.70 * m2s, 0)
			hat.Color = Color3.fromRGB(58, 52, 84)
			hat.Material = Enum.Material.SmoothPlastic
			hat.Anchored = true
			hat.Parent = wiz

			wiz.PrimaryPart = body
			wiz.Parent = hero
			CollectionService:AddTag(wiz, "Hero")
		end
	end
end

-- === ЗАПУСК СЕРВЕРА ===

print("[Bootstrap] Config загружен (maxStage=" .. tostring(Config.maxStage) .. ", tools=" .. tostring(Config.maxToolIndex + 1) .. ")")

local remotes = ensureFolder(ReplicatedStorage, "Remotes")
local _chopReq = ensureRemote(remotes, "ChopRequest")
local buyReq = ensureRemote(remotes, "BuyRequest")
local sellReq = ensureRemote(remotes, "SellRequest")
local restartReq = ensureRemote(remotes, "RestartRequest")
local _stateUpd = ensureRemote(remotes, "StateUpdate")
local feedbackRemote = ensureRemote(remotes, "Feedback")

local assetsFolder = ensureFolder(ReplicatedStorage, "Assets")
ensureFolder(assetsFolder, "Trees")
ensureFolder(assetsFolder, "Characters")
ensureFolder(assetsFolder, "Props")

ensurePlayableEnvironment()

-- Ограничение частоты реплик гнома (не чаще раза в 20 секунд, кроме финала и старта)
local lastGnomeLineAt: { [number]: number } = {}
local function sendGnomeLine(player: Player, eventKey: string)
	local text = Config.gnomeLines[eventKey]
	if not text then
		return
	end
	local now = os.clock()
	local force = (eventKey == "start" or eventKey == "finale")
	if not force and lastGnomeLineAt[player.UserId] and (now - lastGnomeLineAt[player.UserId]) < Config.feel.gnomeCooldownSec then
		return
	end
	lastGnomeLineAt[player.UserId] = now
	feedbackRemote:FireClient(player, "gnome", {
		event = eventKey,
		text = text,
	})
end

SaveService.init()

EconomyService.init({
	SaveService = SaveService,
	Remotes = remotes,
	onBeaverBought = function(_player: Player, newCount: number)
		BeaverService.syncCount(newCount)
	end,
	onGnomeEvent = sendGnomeLine,
})

TreeService.init({
	SaveService = SaveService,
	EconomyService = EconomyService,
	Remotes = remotes,
	onGnomeEvent = sendGnomeLine,
	onRestartReset = function(_player: Player)
		BeaverService.syncCount(0)
	end,
})

BeaverService.init({
	SaveService = SaveService,
	EconomyService = EconomyService,
	TreeService = TreeService,
	Remotes = remotes,
})

ChopService.init({
	SaveService = SaveService,
	EconomyService = EconomyService,
	TreeService = TreeService,
	Remotes = remotes,
})

-- Подключаем покупки, продажу у торговца и перезапуск после титров
buyReq.OnServerEvent:Connect(function(player: Player, itemId: any)
	if type(itemId) ~= "string" then
		return
	end
	local ok, reason = EconomyService.tryBuy(player, itemId)
	if not ok then
		feedbackRemote:FireClient(player, "buy_failed", { item = itemId, reason = reason })
	end
end)

sellReq.OnServerEvent:Connect(function(player: Player)
	EconomyService.sellWood(player, false)
end)

restartReq.OnServerEvent:Connect(function(player: Player)
	TreeService.restartForPlayer(player)
end)

local function onPlayerAdded(player: Player)
	local data = SaveService.load(player)
	TreeService.syncVisual(data.stage, data.treeHp, data.finished, data.sectorProgress)
	BeaverService.syncCount(data.beavers)
	EconomyService.pushState(player)

	-- Приветственная реплика гнома через пару секунд после входа
	task.delay(2.5, function()
		if player.Parent and not data.finished then
			sendGnomeLine(player, "start")
		end
	end)
end

Players.PlayerAdded:Connect(onPlayerAdded)
for _, p in ipairs(Players:GetPlayers()) do
	task.spawn(onPlayerAdded, p)
end

Players.PlayerRemoving:Connect(function(player: Player)
	ChopService.clearPlayer(player)
	lastGnomeLineAt[player.UserId] = nil
	SaveService.release(player)
end)

print("[Bootstrap] Все сервисы «Гигантское дерево» успешно запущены!")
