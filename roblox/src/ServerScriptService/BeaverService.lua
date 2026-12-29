--!strict
--[[
	BeaverService.lua — Пассивная добыча и физический спавн до 5 бобров вокруг ствола.
	Правила из balans-i-chisla.md и oschuschenie-igry.md:
	  • каждый бобёр снимает 0.25% прочности текущей стадии в секунду (никогда не обесценивается);
	  • древесина бобров продаётся сразу в монеты (в инвентарь игрока не идёт);
	  • при покупке бобёр физически появляется у ствола по кругу радиусом ~3.6 м, лицом к стволу;
	  • анимацию частей бобра (голова/лапы/хвост) крутит клиент (FeedbackClient) для 60 FPS.
]]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))

local BeaverService = {}

local saveService: any = nil
local economyService: any = nil
local treeService: any = nil
local remotes: Folder = nil :: any

local beaversFolder: Folder = nil :: any
local spawnedSlots: { [number]: Model } = {}

-- Вычисляет точку и CFrame для бобра №slotIndex (1..5) на кольце вокруг ствола, лицом к дереву (-Z)
local function getSlotCFrame(slotIndex: number): CFrame
	local m2s = Config.METERS_TO_STUDS
	local radius = Config.beaver.ringRadiusMeters * m2s
	-- Ставим бобров полукругом со стороны игрока (+Z), чтобы сразу было видно после покупки
	local anglesDeg = { -42, 42, -88, 88, 145 }
	local deg = anglesDeg[slotIndex] or ((slotIndex - 1) * 72)
	local rad = math.rad(deg)
	local pos = Vector3.new(math.sin(rad) * radius, 0, math.cos(rad) * radius)
	-- CFrame.lookAt разворачивает -Z модели точно к центру дерева (0, 0, 0)
	return CFrame.lookAt(pos, Vector3.new(0, 0, 0))
end

-- Создаёт милую заглушку бобра, если .glb ещё не импортированы в ReplicatedStorage/Assets/Characters
local function createPlaceholderBeaver(slotIndex: number): Model
	local m2s = Config.METERS_TO_STUDS
	local model = Instance.new("Model")
	model.Name = "Beaver_" .. tostring(slotIndex)

	local body = Instance.new("Part")
	body.Name = "beaver_body"
	body.Shape = Enum.PartType.Ball
	body.Size = Vector3.new(0.32 * m2s, 0.34 * m2s, 0.34 * m2s)
	body.CFrame = CFrame.new(0, 0.20 * m2s, 0)
	body.Color = Color3.fromRGB(134, 86, 52)
	body.Material = Enum.Material.SmoothPlastic
	body.Anchored = true
	body.Parent = model

	local head = Instance.new("Part")
	head.Name = "beaver_head"
	head.Shape = Enum.PartType.Ball
	head.Size = Vector3.new(0.34 * m2s, 0.34 * m2s, 0.34 * m2s)
	head.CFrame = CFrame.new(0, 0.50 * m2s, -0.02 * m2s)
	head.Color = Color3.fromRGB(148, 96, 58)
	head.Material = Enum.Material.SmoothPlastic
	head.Anchored = true
	head.Parent = model

	local tail = Instance.new("Part")
	tail.Name = "beaver_tail"
	tail.Size = Vector3.new(0.22 * m2s, 0.05 * m2s, 0.22 * m2s)
	tail.CFrame = CFrame.new(0, 0.04 * m2s, 0.22 * m2s)
	tail.Color = Color3.fromRGB(82, 58, 40)
	tail.Material = Enum.Material.SmoothPlastic
	tail.Anchored = true
	tail.Parent = model

	local root = Instance.new("Part")
	root.Name = "Root"
	root.Size = Vector3.new(0.2, 0.2, 0.2)
	root.CFrame = CFrame.new(0, 0, 0)
	root.Transparency = 1
	root.CanCollide = false
	root.Anchored = true
	root.Parent = model
	model.PrimaryPart = root
	return model
end

-- Клонирует модель бобра из ReplicatedStorage/Assets/Characters (или создаёт заглушку)
local function buildBeaverModel(slotIndex: number): Model
	local assets = ReplicatedStorage:FindFirstChild("Assets")
	local chars = assets and assets:FindFirstChild("Characters")
	local modelNames = Config.beaver.models
	local pickName = modelNames[((slotIndex - 1) % #modelNames) + 1]
	local template = chars and chars:FindFirstChild(pickName)

	local model: Model
	if template and template:IsA("Model") then
		model = template:Clone()
	elseif template and template:IsA("BasePart") then
		model = Instance.new("Model")
		local p = template:Clone()
		p.Parent = model
		model.PrimaryPart = p
	else
		model = createPlaceholderBeaver(slotIndex)
	end

	model.Name = "Beaver_" .. tostring(slotIndex)
	-- Сохраняем уникальный сдвиг фазы (0..1.2 с), чтобы бобры не качались синхронно как роботы
	model:SetAttribute("PhaseOffset", ((slotIndex - 1) * 0.27) % 1.2)
	model:SetAttribute("SlotIndex", slotIndex)

	for _, desc in ipairs(model:GetDescendants()) do
		if desc:IsA("BasePart") then
			desc.Anchored = true
			desc.CanCollide = false
		end
	end

	-- Выравниваем модель точно на землю (minY = 0) в выбранной точке кольца
	local targetCF = getSlotCFrame(slotIndex)
	model:PivotTo(targetCF)
	local bboxCF, bboxSize = model:GetBoundingBox()
	local lowestY = bboxCF.Position.Y - bboxSize.Y * 0.5
	if math.abs(lowestY) > 0.01 then
		model:PivotTo(model:GetPivot() + Vector3.new(0, -lowestY, 0))
	end

	model.Parent = beaversFolder
	return model
end

-- Синхронизирует количество физических бобров у ствола (0..5)
function BeaverService.syncCount(count: number)
	local target = math.clamp(math.floor(count), 0, Config.beaver.max)

	-- Удаляем лишних (например, после «Начать заново»)
	for i = target + 1, Config.beaver.max do
		if spawnedSlots[i] then
			spawnedSlots[i]:Destroy()
			spawnedSlots[i] = nil
		end
	end

	-- Добавляем новых
	for i = 1, target do
		if not spawnedSlots[i] or not spawnedSlots[i].Parent then
			spawnedSlots[i] = buildBeaverModel(i)
		end
	end
end

function BeaverService.init(deps: {
	SaveService: any,
	EconomyService: any,
	TreeService: any,
	Remotes: Folder,
})
	saveService = deps.SaveService
	economyService = deps.EconomyService
	treeService = deps.TreeService
	remotes = deps.Remotes

	local existing = Workspace:FindFirstChild("Beavers")
	if existing and existing:IsA("Folder") then
		beaversFolder = existing
	else
		beaversFolder = Instance.new("Folder")
		beaversFolder.Name = "Beavers"
		beaversFolder.Parent = Workspace
	end

	-- Раз в секунду каждый купленный бобёр грызёт ствол СО СВОЕЙ СТОРОНЫ и приносит монеты
	task.spawn(function()
		while true do
			task.wait(1.0)
			for _, player in ipairs(Players:GetPlayers()) do
				local data = saveService.get(player)
				if data and not data.finished and data.beavers > 0 then
					local stageMaxHp = Config.getStageMaxHp(data.stage)
					local perBeaver = math.max(1, math.floor(stageMaxHp * Config.beaver.pctPerSec + 0.5))
					local totalDmg = perBeaver * data.beavers

					-- Сразу зачисляем монеты (бобры не забивают инвентарь игрока)
					economyService.addDirectMoney(player, totalDmg * Config.woodToMoney)

					local positions: { Vector3 } = {}
					for i = 1, data.beavers do
						local mdl = spawnedSlots[i]
						if mdl and mdl.Parent then
							local bPos = mdl:GetPivot().Position + Vector3.new(0, 1.4, 0)
							table.insert(positions, bPos)
							-- Каждый бобёр буквально выгрызает углубление в том секторе, где стоит!
							treeService.applyDamage(player, perBeaver, "beaver", bPos)
						else
							treeService.applyDamage(player, perBeaver, "beaver", nil)
						end
					end

					local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
					if feedbackRemote and #positions > 0 then
						feedbackRemote:FireClient(player, "beaver_tick", {
							perBeaver = perBeaver,
							positions = positions,
						})
					end
				end
			end
		end
	end)
end

return BeaverService
