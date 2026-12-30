--!strict
--[[
	ChopService.lua — Обработка ударов игрока v2 + серверная механика перегрева/остывания бензопилы.
	  • Нагрев бензопилы считается строго на сервере (0..100%).
	  • При 100% пила уходит в ПЕРЕГРЕВ и блокируется до полного остывания (0%), вынуждая
	    переключаться на Топор!
	  • Остывание идёт пассивно в фоне (шаг 0.1 с), даже когда игрок рубит Топором или бежит к Торговцу!
]]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local ChopService = {}

local saveService: any = nil
local economyService: any = nil
local treeService: any = nil
local remotes: Folder = nil :: any
local onGnomeEvent: ((Player, string) -> ())? = nil

local lastChopAt: { [number]: number } = {}
local lastSawTickAt: { [number]: number } = {}
local sawHeat: { [number]: number } = {}
local sawOverheated: { [number]: boolean } = {}
local lastSentHeat: { [number]: number } = {}
local lastOverheatWarnAt: { [number]: number } = {}

local function isWithinChopRange(player: Player): boolean
	local char = player.Character
	local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
	if not root then
		return true
	end
	local treePos = Config.sceneMeters.tree * Config.METERS_TO_STUDS
	local flatDist = Vector3.new(root.Position.X - treePos.X, 0, root.Position.Z - treePos.Z).Magnitude
	return flatDist <= Config.chopRangeMeters * Config.METERS_TO_STUDS
end

local function sanitizeHitPos(rawHit: any): Vector3
	local m2s = Config.METERS_TO_STUDS
	local defaultHit = Vector3.new(0, Config.treeVisual.chopYMidMeters * m2s, 2.4 * m2s)
	if typeof(rawHit) ~= "Vector3" then
		return defaultHit
	end
	if (rawHit - defaultHit).Magnitude > 6.5 * m2s then
		return defaultHit
	end
	return rawHit
end

local function emitHeat(player: Player, force: boolean?)
	local uid = player.UserId
	local h = math.floor((sawHeat[uid] or 0) + 0.5)
	if not force and lastSentHeat[uid] == h then
		return
	end
	lastSentHeat[uid] = h
	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "heat_update", {
			heat = h,
			overheated = sawOverheated[uid] == true,
		})
	end
end

function ChopService.getHeatState(player: Player): (number, boolean)
	local uid = player.UserId
	return sawHeat[uid] or 0, sawOverheated[uid] == true
end

function ChopService.resetHeat(player: Player)
	local uid = player.UserId
	sawHeat[uid] = 0
	sawOverheated[uid] = false
	lastSentHeat[uid] = 0
	emitHeat(player, true)
end

function ChopService.handleChop(player: Player, rawHitPos: any)
	local data = saveService.get(player)
	if not data or data.finished then
		return
	end

	local uid = player.UserId
	local tool = data.activeTool
	if tool == "chainsaw" and not data.hasSaw then
		tool = if data.hasAxe then "axe" else "hands"
		data.activeTool = tool
	elseif tool == "axe" and not data.hasAxe then
		tool = "hands"
		data.activeTool = tool
	end

	-- 1. Античит по частоте активного инструмента
	local effRate = Config.getActiveToolRate(tool, data.hasAxe, data.axeSpdLv, data.hasSaw)
	local minInterval = 1 / (effRate * Config.chopRateTolerance)
	local now = os.clock()
	local prev = lastChopAt[uid]
	if prev and (now - prev) < minInterval then
		return
	end

	-- 2. Дистанция до ствола
	if not isWithinChopRange(player) then
		return
	end

	local hitPos = sanitizeHitPos(rawHitPos)
	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?

	-- 3. Если выбрана Бензопила — проверяем перегрев!
	if tool == "chainsaw" then
		if sawOverheated[uid] then
			if not lastOverheatWarnAt[uid] or (now - lastOverheatWarnAt[uid]) > 0.7 then
				lastOverheatWarnAt[uid] = now
				if feedbackRemote then
					feedbackRemote:FireClient(player, "saw_overheated_block", {
						heat = math.floor((sawHeat[uid] or 100) + 0.5),
					})
				end
			end
			return
		end

		lastChopAt[uid] = now
		lastSawTickAt[uid] = now

		local heatStep = Config.getSawHeatPerSec(data.sawHeatLv) / Config.saw.tickRate
		local newHeat = math.min(100, (sawHeat[uid] or 0) + heatStep)
		sawHeat[uid] = newHeat
		if newHeat >= 100 then
			sawOverheated[uid] = true
			if feedbackRemote then
				feedbackRemote:FireClient(player, "saw_overheat", { hitPos = hitPos })
			end
			if onGnomeEvent then
				onGnomeEvent(player, "saw_overheat")
			end
		end
		emitHeat(player, newHeat >= 100)

		local dmg = Config.getSawTickDamage(data.hasSaw, data.sawDmgLv, data.sawHeatLv, data.sawCoolLv)
		local rawSawdust = Config.getClickYield(data.yieldLv) * Config.saw.yieldTickMult
		local gained = economyService.addSawdustToBag(player, rawSawdust)
		treeService.applyDamage(player, dmg, "player", hitPos, gained)
		return
	end

	-- 4. Топор или Голые руки
	lastChopAt[uid] = now
	local dmg = if tool == "axe"
		then Config.getAxeDamage(data.hasAxe, data.axeDmgLv, data.axeSpdLv)
		else Config.hands.dmg
	local rawSawdust = Config.getClickYield(data.yieldLv)
	local gained = economyService.addSawdustToBag(player, rawSawdust)
	treeService.applyDamage(player, dmg, "player", hitPos, gained)
end

function ChopService.clearPlayer(player: Player)
	local uid = player.UserId
	lastChopAt[uid] = nil
	lastSawTickAt[uid] = nil
	sawHeat[uid] = nil
	sawOverheated[uid] = nil
	lastSentHeat[uid] = nil
	lastOverheatWarnAt[uid] = nil
end

function ChopService.init(deps: {
	SaveService: any,
	EconomyService: any,
	TreeService: any,
	Remotes: Folder,
	onGnomeEvent: ((Player, string) -> ())?,
})
	saveService = deps.SaveService
	economyService = deps.EconomyService
	treeService = deps.TreeService
	remotes = deps.Remotes
	onGnomeEvent = deps.onGnomeEvent

	local chopRemote = remotes:WaitForChild("ChopRequest") :: RemoteEvent
	chopRemote.OnServerEvent:Connect(function(player: Player, rawHitPos: any)
		ChopService.handleChop(player, rawHitPos)
	end)

	-- Фоновый цикл остывания бензопилы (работает даже когда игрок переключился на Топор!)
	task.spawn(function()
		local step = 0.1
		while true do
			task.wait(step)
			local now = os.clock()
			for _, player in ipairs(Players:GetPlayers()) do
				local uid = player.UserId
				local h = sawHeat[uid] or 0
				if h > 0 then
					local lastSaw = lastSawTickAt[uid] or 0
					if (now - lastSaw) > 0.28 then
						local data = saveService.get(player)
						local coolLv = if data then data.sawCoolLv else 0
						local mult = if sawOverheated[uid] then 1.0 else Config.saw.nonOverheatCoolBonus
						local coolDelta = Config.getSawCoolPerSec(coolLv) * mult * step
						local nextH = math.max(0, h - coolDelta)
						sawHeat[uid] = nextH
						local clearedOverheat = false
						if nextH <= 0 and sawOverheated[uid] then
							sawOverheated[uid] = false
							clearedOverheat = true
						end
						emitHeat(player, clearedOverheat or nextH == 0)
						if clearedOverheat then
							local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
							if feedbackRemote then
								feedbackRemote:FireClient(player, "saw_cooled", {})
							end
						end
					end
				end
			end
		end
	end)
end

return ChopService
