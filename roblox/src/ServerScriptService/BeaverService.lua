--!strict
--[[
	BeaverService.lua — Пассивная добыча и физический спавн до 2 бобров (нанимаются за Жёлуди!).
	  • Каждый бобёр реально выгрызает визуальные выемки со своей стороны ствола (24×6).
	  • Частота укусов и скрытый урон растут от прокачки `beaverSpdLv` (0.75 -> 2.60 укусов/с).
	  • Опилки `beaverYldLv` (4 -> 155/укус) доставляются СРАЗУ в банк игрока, не забивая рюкзак!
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
local biteAccum: { [number]: number } = {}

local DECK_Y_METERS = 0.98

local function getSlotCFrame(slotIndex: number): CFrame
	local m2s = Config.METERS_TO_STUDS
	local radius = 3.22 * m2s
	local deckY = DECK_Y_METERS * m2s
	-- Два милых бобра стоят прямо на деревянном помосте лесоруба на уровне зоны рубки!
	local anglesDeg = { -20, 20 }
	local deg = anglesDeg[slotIndex] or ((slotIndex - 1) * 40)
	local rad = math.rad(deg)
	local pos = Vector3.new(math.sin(rad) * radius, deckY, math.cos(rad) * radius)
	return CFrame.lookAt(pos, Vector3.new(0, deckY, 0))
end

local function createPlaceholderBeaver(slotIndex: number): Model
	local m2s = Config.METERS_TO_STUDS
	local model = Instance.new("Model")
	model.Name = "Beaver_" .. tostring(slotIndex)

	local body = Instance.new("Part")
	body.Name = "beaver_body"
	body.Shape = Enum.PartType.Ball
	body.Size = Vector3.new(0.32 * m2s, 0.34 * m2s, 0.34 * m2s)
	body.CFrame = CFrame.new(0, 0.20 * m2s, 0)
	body.Color = Color3.fromRGB(182, 121, 76)
	body.Material = Enum.Material.SmoothPlastic
	body.Anchored = true
	body.Parent = model

	local head = Instance.new("Part")
	head.Name = "beaver_head"
	head.Shape = Enum.PartType.Ball
	head.Size = Vector3.new(0.34 * m2s, 0.34 * m2s, 0.34 * m2s)
	head.CFrame = CFrame.new(0, 0.50 * m2s, -0.02 * m2s)
	head.Color = Color3.fromRGB(194, 133, 87)
	head.Material = Enum.Material.SmoothPlastic
	head.Anchored = true
	head.Parent = model

	local tail = Instance.new("Part")
	tail.Name = "beaver_tail"
	tail.Size = Vector3.new(0.22 * m2s, 0.05 * m2s, 0.22 * m2s)
	tail.CFrame = CFrame.new(0, 0.04 * m2s, 0.22 * m2s)
	tail.Color = Color3.fromRGB(92, 61, 40)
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
	model:SetAttribute("PhaseOffset", ((slotIndex - 1) * 0.45) % 1.2)
	model:SetAttribute("SlotIndex", slotIndex)

	for _, desc in ipairs(model:GetDescendants()) do
		if desc:IsA("BasePart") then
			desc.Anchored = true
			desc.CanCollide = false
		end
	end

	local targetCF = getSlotCFrame(slotIndex)
	model:PivotTo(targetCF)
	local deckY = DECK_Y_METERS * Config.METERS_TO_STUDS
	local bboxCF, bboxSize = model:GetBoundingBox()
	local lowestY = bboxCF.Position.Y - bboxSize.Y * 0.5
	if math.abs(lowestY - deckY) > 0.01 then
		model:PivotTo(model:GetPivot() + Vector3.new(0, deckY - lowestY, 0))
	end

	model.Parent = beaversFolder
	return model
end

function BeaverService.syncCount(count: number)
	local target = math.clamp(math.floor(count), 0, Config.beaver.max)

	for i = target + 1, Config.beaver.max do
		if spawnedSlots[i] then
			spawnedSlots[i]:Destroy()
			spawnedSlots[i] = nil
		end
	end

	for i = 1, target do
		if not spawnedSlots[i] or not spawnedSlots[i].Parent then
			spawnedSlots[i] = buildBeaverModel(i)
		end
	end
end

function BeaverService.clearPlayer(player: Player)
	biteAccum[player.UserId] = nil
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

	-- Тик 0.2 с с точным аккумулятором укусов по Config.getBeaverRate(beaverSpdLv)
	task.spawn(function()
		local step = 0.2
		while true do
			task.wait(step)
			for _, player in ipairs(Players:GetPlayers()) do
				local data = saveService.get(player)
				if data and not data.finished and data.beavers > 0 then
					local uid = player.UserId
					local rate = Config.getBeaverRate(data.beaverSpdLv)
					local acc = (biteAccum[uid] or 0) + rate * step
					local bites = math.floor(acc)
					biteAccum[uid] = acc - bites

					if bites >= 1 then
						local biteDmg = Config.getBeaverDamage(data.beaverSpdLv) * bites
						local biteSawdust = Config.getBeaverYield(data.beaverYldLv) * bites
						local positions: { Vector3 } = {}

						for i = 1, data.beavers do
							-- Опилки от бобров идут напрямую в банк (не занимают рюкзак!)
							economyService.addDirectSawdust(player, biteSawdust)
							local mdl = spawnedSlots[i]
							if mdl and mdl.Parent then
								local bPos = mdl:GetPivot().Position + Vector3.new(0, 1.4, 0)
								table.insert(positions, bPos)
								treeService.applyDamage(player, biteDmg, "beaver", bPos, biteSawdust)
							else
								treeService.applyDamage(player, biteDmg, "beaver", nil, biteSawdust)
							end
						end

						local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
						if feedbackRemote and #positions > 0 then
							-- Отправляем только визуальные позиции и опилки (НИКАКОГО урона!)
							feedbackRemote:FireClient(player, "beaver_tick", {
								sawdust = biteSawdust,
								positions = positions,
							})
						end
					end
				end
			end
		end
	end)
end

return BeaverService
