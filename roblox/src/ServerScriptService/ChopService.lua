--!strict
--[[
	ChopService.lua — Обработка ударов игрока по гигантскому дереву и античит частоты.
	Правило: клиент присылает только факт удара (и опционально точку попадания для щепок),
	урон и допустимую частоту ударов считает исключительно сервер по Config.lua.
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local ChopService = {}

local saveService: any = nil
local economyService: any = nil
local treeService: any = nil
local remotes: Folder = nil :: any

-- Последнее время валидного удара по UserId (для античита rate * 1.2)
local lastChopAt: { [number]: number } = {}

local function isWithinChopRange(player: Player): boolean
	local char = player.Character
	local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
	if not root then
		return true
	end
	local treePos = Config.sceneMeters.tree * Config.METERS_TO_STUDS
	local flatDist = Vector3.new(root.Position.X - treePos.X, 0, root.Position.Z - treePos.Z).Magnitude
	local maxDist = Config.chopRangeMeters * Config.METERS_TO_STUDS
	return flatDist <= maxDist
end

local function sanitizeHitPos(rawHit: any): Vector3
	local m2s = Config.METERS_TO_STUDS
	local defaultHit = Vector3.new(0, 1.35 * m2s, 2.4 * m2s)
	if typeof(rawHit) ~= "Vector3" then
		return defaultHit
	end
	-- Защита: ограничиваем точку попадания разумным радиусом вокруг ствола
	if (rawHit - defaultHit).Magnitude > 6.5 * m2s then
		return defaultHit
	end
	return rawHit
end

function ChopService.handleChop(player: Player, rawHitPos: any)
	local data = saveService.get(player)
	if not data or data.finished then
		return
	end

	-- 1. Античит по частоте: отклоняем всё, что быстрее rate * 1.2
	local effRate = Config.getEffectiveRate(data.toolIndex, data.speedLvl)
	local minInterval = 1 / (effRate * Config.chopRateTolerance)
	local now = os.clock()
	local prev = lastChopAt[player.UserId]
	if prev and (now - prev) < minInterval then
		return
	end

	-- 2. Проверка дистанции до дерева
	if not isWithinChopRange(player) then
		return
	end

	lastChopAt[player.UserId] = now

	-- 3. Берём урон строго из Config по купленному инструменту
	local dmg = Config.getToolDamage(data.toolIndex)
	local hitPos = sanitizeHitPos(rawHitPos)

	-- 4. Начисляем древесину (до лимита инвентаря, или сразу в монеты с тележкой)
	economyService.addChoppedWood(player, dmg)

	-- 5. Снимаем прочность ствола (внутри TreeService обновляется визуал и отправляется Feedback)
	treeService.applyDamage(player, dmg, "player", hitPos)
end

function ChopService.clearPlayer(player: Player)
	lastChopAt[player.UserId] = nil
end

function ChopService.init(deps: {
	SaveService: any,
	EconomyService: any,
	TreeService: any,
	Remotes: Folder,
})
	saveService = deps.SaveService
	economyService = deps.EconomyService
	treeService = deps.TreeService
	remotes = deps.Remotes

	local chopRemote = remotes:WaitForChild("ChopRequest") :: RemoteEvent
	chopRemote.OnServerEvent:Connect(function(player: Player, rawHitPos: any)
		ChopService.handleChop(player, rawHitPos)
	end)
end

return ChopService
