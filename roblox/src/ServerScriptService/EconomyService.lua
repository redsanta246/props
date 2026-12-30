--!strict
--[[
	EconomyService.lua — Серверная экономика v2:
	  • Две валюты: Опилки (sawdustBag -> sawdustBank) и Жёлуди (acorns).
	  • Прокачка Персонажа (carry, move, yield), Топора (axe_unlock, axe_dmg, axe_spd),
	    Бензопилы (saw_unlock, saw_dmg, saw_heat, saw_cool) и Бобров за жёлуди (beaver_1, beaver_spd, beaver_yld, beaver_2).
	  • Авто-эволюция визуала Топора (axe_iron -> axe_rune) и Бензопилы (chainsaw -> chainsaw_pro) при макс. уровнях!
	  • Клиенту НЕ отправляется HP дерева или урон!
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local EconomyService = {}

local saveService: any = nil
local remotes: Folder = nil :: any
local getHeatState: ((Player) -> (number, boolean))? = nil
local onBeaverChanged: ((Player, number) -> ())? = nil
local onGnomeEvent: ((Player, string) -> ())? = nil

function EconomyService.init(deps: {
	SaveService: any,
	Remotes: Folder,
	getHeatState: ((Player) -> (number, boolean))?,
	onBeaverChanged: ((Player, number) -> ())?,
	onGnomeEvent: ((Player, string) -> ())?,
})
	saveService = deps.SaveService
	remotes = deps.Remotes
	getHeatState = deps.getHeatState
	onBeaverChanged = deps.onBeaverChanged
	onGnomeEvent = deps.onGnomeEvent
end

function EconomyService.setHeatProvider(fn: (Player) -> (number, boolean))
	getHeatState = fn
end

-- Применяет прокачанную скорость передвижения к Humanoid персонажа
function EconomyService.applyWalkSpeed(player: Player)
	local data = saveService.get(player)
	if not data then
		return
	end
	local char = player.Character
	local hum = char and char:FindFirstChildOfClass("Humanoid")
	if hum then
		hum.WalkSpeed = Config.getMoveSpeed(data.moveLv)
	end
end

-- Отправляет актуальное состояние в HUD (БЕЗ HP дерева и БЕЗ урона!)
function EconomyService.pushState(player: Player)
	local data = saveService.get(player)
	if not data then
		return
	end
	local stateRemote = remotes:FindFirstChild("StateUpdate") :: RemoteEvent?
	if not stateRemote then
		return
	end

	local heat, overheated = 0, false
	if getHeatState then
		heat, overheated = getHeatState(player)
	end

	stateRemote:FireClient(player, {
		sawdustBag = data.sawdustBag,
		sawdustCap = Config.getCarryCapacity(data.carryLv),
		sawdustBank = data.sawdustBank,
		acorns = data.acorns,
		hasAxe = data.hasAxe,
		axeDmgLv = data.axeDmgLv,
		axeSpdLv = data.axeSpdLv,
		axeEvolved = Config.isAxeEvolved(data.hasAxe, data.axeDmgLv, data.axeSpdLv),
		hasSaw = data.hasSaw,
		sawDmgLv = data.sawDmgLv,
		sawHeatLv = data.sawHeatLv,
		sawCoolLv = data.sawCoolLv,
		sawEvolved = Config.isSawEvolved(data.hasSaw, data.sawDmgLv, data.sawHeatLv, data.sawCoolLv),
		carryLv = data.carryLv,
		moveLv = data.moveLv,
		yieldLv = data.yieldLv,
		beavers = data.beavers,
		beaverSpdLv = data.beaverSpdLv,
		beaverYldLv = data.beaverYldLv,
		activeTool = data.activeTool,
		heat = math.floor(heat + 0.5),
		overheated = overheated,
		totalFelled = data.totalFelled,
		finished = data.finished,
	})
end

-- Кладёт добытые игроком опилки в рюкзак (до вместимости carry)
function EconomyService.addSawdustToBag(player: Player, amount: number): number
	local data = saveService.get(player)
	if not data or amount <= 0 then
		return 0
	end
	local cap = Config.getCarryCapacity(data.carryLv)
	local space = math.max(0, cap - data.sawdustBag)
	local gained = math.min(math.max(1, math.floor(amount + 0.5)), space)
	if gained > 0 then
		data.sawdustBag += gained
		saveService.markDirty(player)
	end
	return gained
end

-- Пассивные опилки от бобров (идут СРАЗУ в банк, минуя рюкзак!)
function EconomyService.addDirectSawdust(player: Player, amount: number)
	local data = saveService.get(player)
	if not data or amount <= 0 then
		return
	end
	data.sawdustBank += math.max(1, math.floor(amount + 0.5))
	saveService.markDirty(player)
end

-- Начисление жёлудей за пробитые выемки и полные кольца
function EconomyService.addAcorns(player: Player, amount: number)
	local data = saveService.get(player)
	if not data or amount <= 0 then
		return
	end
	data.acorns += math.floor(amount)
	saveService.markDirty(player)
end

-- Сдача рюкзака опилок у Торговца (или автосдача в финале)
function EconomyService.sellSawdust(player: Player, forceNoRangeCheck: boolean?): number
	local data = saveService.get(player)
	if not data or data.sawdustBag <= 0 then
		return 0
	end

	if not forceNoRangeCheck then
		local char = player.Character
		local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
		if root then
			local shopPos = Config.sceneMeters.shop * Config.METERS_TO_STUDS
			local maxDist = (Config.merchantRangeMeters + 2.5) * Config.METERS_TO_STUDS
			local flatDist = Vector3.new(root.Position.X - shopPos.X, 0, root.Position.Z - shopPos.Z).Magnitude
			if flatDist > maxDist then
				return 0
			end
		end
	end

	local earned = data.sawdustBag
	data.sawdustBag = 0
	data.sawdustBank += earned
	saveService.markDirty(player)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "sold", { earned = earned })
	end
	EconomyService.pushState(player)
	return earned
end

-- Переключение активного инструмента (hands / axe / chainsaw)
function EconomyService.swapTool(player: Player, targetTool: string): boolean
	local data = saveService.get(player)
	if not data then
		return false
	end
	if targetTool == "chainsaw" and data.hasSaw then
		data.activeTool = "chainsaw"
	elseif targetTool == "axe" and data.hasAxe then
		data.activeTool = "axe"
	elseif targetTool == "hands" then
		data.activeTool = "hands"
	else
		return false
	end
	saveService.markDirty(player)
	EconomyService.pushState(player)
	return true
end

-- Серверная валидация покупок и апгрейдов
function EconomyService.tryBuy(player: Player, itemId: string): (boolean, string)
	local data = saveService.get(player)
	if not data then
		return false, "no_data"
	end

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	local function fireBought(extra: { [string]: any }?)
		local payload: { [string]: any } = { item = itemId }
		if extra then
			for k, v in pairs(extra) do
				payload[k] = v
			end
		end
		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", payload)
		end
		saveService.markDirty(player)
		EconomyService.pushState(player)
	end

	-- === ТОПОР (Опилки) ===
	if itemId == "axe_unlock" then
		if data.hasAxe then return false, "maxed" end
		if data.sawdustBank < Config.axe.unlockCost then return false, "no_sawdust" end
		data.sawdustBank -= Config.axe.unlockCost
		data.hasAxe = true
		data.activeTool = "axe"
		if onGnomeEvent then onGnomeEvent(player, "axe_unlock") end
		fireBought({ unlocked = "axe" })
		return true, "ok"

	elseif itemId == "axe_dmg" then
		if not data.hasAxe then return false, "locked" end
		local cost = Config.getNextCost(Config.axe.dmgCosts, data.axeDmgLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		local wasEvo = Config.isAxeEvolved(data.hasAxe, data.axeDmgLv, data.axeSpdLv)
		data.sawdustBank -= cost
		data.axeDmgLv += 1
		local nowEvo = Config.isAxeEvolved(data.hasAxe, data.axeDmgLv, data.axeSpdLv)
		if not wasEvo and nowEvo then
			if feedbackRemote then feedbackRemote:FireClient(player, "evolution", { tool = "axe", name = "Рунный топор" }) end
			if onGnomeEvent then onGnomeEvent(player, "axe_evo") end
		end
		fireBought({ level = data.axeDmgLv, evolved = nowEvo })
		return true, "ok"

	elseif itemId == "axe_spd" then
		if not data.hasAxe then return false, "locked" end
		local cost = Config.getNextCost(Config.axe.spdCosts, data.axeSpdLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		local wasEvo = Config.isAxeEvolved(data.hasAxe, data.axeDmgLv, data.axeSpdLv)
		data.sawdustBank -= cost
		data.axeSpdLv += 1
		local nowEvo = Config.isAxeEvolved(data.hasAxe, data.axeDmgLv, data.axeSpdLv)
		if not wasEvo and nowEvo then
			if feedbackRemote then feedbackRemote:FireClient(player, "evolution", { tool = "axe", name = "Рунный топор" }) end
			if onGnomeEvent then onGnomeEvent(player, "axe_evo") end
		end
		fireBought({ level = data.axeSpdLv, evolved = nowEvo })
		return true, "ok"

	-- === БЕНЗОПИЛА (Опилки) ===
	elseif itemId == "saw_unlock" then
		if data.hasSaw then return false, "maxed" end
		if data.sawdustBank < Config.saw.unlockCost then return false, "no_sawdust" end
		data.sawdustBank -= Config.saw.unlockCost
		data.hasSaw = true
		data.activeTool = "chainsaw"
		if onGnomeEvent then onGnomeEvent(player, "saw_unlock") end
		fireBought({ unlocked = "chainsaw" })
		return true, "ok"

	elseif itemId == "saw_dmg" or itemId == "saw_heat" or itemId == "saw_cool" then
		if not data.hasSaw then return false, "locked" end
		local costTable = if itemId == "saw_dmg" then Config.saw.dmgCosts elseif itemId == "saw_heat" then Config.saw.heatCosts else Config.saw.coolCosts
		local curLv = if itemId == "saw_dmg" then data.sawDmgLv elseif itemId == "saw_heat" then data.sawHeatLv else data.sawCoolLv
		local cost = Config.getNextCost(costTable, curLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		local wasEvo = Config.isSawEvolved(data.hasSaw, data.sawDmgLv, data.sawHeatLv, data.sawCoolLv)
		data.sawdustBank -= cost
		if itemId == "saw_dmg" then
			data.sawDmgLv += 1
		elseif itemId == "saw_heat" then
			data.sawHeatLv += 1
		else
			data.sawCoolLv += 1
		end
		local nowEvo = Config.isSawEvolved(data.hasSaw, data.sawDmgLv, data.sawHeatLv, data.sawCoolLv)
		if not wasEvo and nowEvo then
			if feedbackRemote then feedbackRemote:FireClient(player, "evolution", { tool = "chainsaw", name = "Про-бензопила" }) end
			if onGnomeEvent then onGnomeEvent(player, "saw_evo") end
		end
		fireBought({ evolved = nowEvo })
		return true, "ok"

	-- === ПЕРСОНАЖ (Опилки) ===
	elseif itemId == "carry" then
		local cost = Config.getNextCost(Config.char.carryCosts, data.carryLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		data.sawdustBank -= cost
		data.carryLv += 1
		fireBought({ level = data.carryLv })
		return true, "ok"

	elseif itemId == "move" then
		local cost = Config.getNextCost(Config.char.moveCosts, data.moveLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		data.sawdustBank -= cost
		data.moveLv += 1
		EconomyService.applyWalkSpeed(player)
		fireBought({ level = data.moveLv })
		return true, "ok"

	elseif itemId == "yield" then
		local cost = Config.getNextCost(Config.char.yieldCosts, data.yieldLv)
		if not cost then return false, "maxed" end
		if data.sawdustBank < cost then return false, "no_sawdust" end
		data.sawdustBank -= cost
		data.yieldLv += 1
		fireBought({ level = data.yieldLv })
		return true, "ok"

	-- === БОБРЫ (строго ЖЁЛУДИ!) ===
	elseif itemId == "beaver_1" then
		if data.beavers >= 1 then return false, "maxed" end
		if data.acorns < Config.beaver.firstCost then return false, "no_acorns" end
		data.acorns -= Config.beaver.firstCost
		data.beavers = 1
		if onBeaverChanged then onBeaverChanged(player, 1) end
		if onGnomeEvent then onGnomeEvent(player, "beaver_1") end
		fireBought({ beavers = 1 })
		return true, "ok"

	elseif itemId == "beaver_2" then
		if data.beavers < 1 then return false, "locked" end
		if data.beavers >= Config.beaver.max then return false, "maxed" end
		if data.acorns < Config.beaver.secondCost then return false, "no_acorns" end
		data.acorns -= Config.beaver.secondCost
		data.beavers = 2
		if onBeaverChanged then onBeaverChanged(player, 2) end
		if onGnomeEvent then onGnomeEvent(player, "beaver_2") end
		fireBought({ beavers = 2 })
		return true, "ok"

	elseif itemId == "beaver_spd" then
		if data.beavers < 1 then return false, "locked" end
		local cost = Config.getNextCost(Config.beaver.spdCosts, data.beaverSpdLv)
		if not cost then return false, "maxed" end
		if data.acorns < cost then return false, "no_acorns" end
		data.acorns -= cost
		data.beaverSpdLv += 1
		fireBought({ level = data.beaverSpdLv })
		return true, "ok"

	elseif itemId == "beaver_yld" then
		if data.beavers < 1 then return false, "locked" end
		local cost = Config.getNextCost(Config.beaver.yldCosts, data.beaverYldLv)
		if not cost then return false, "maxed" end
		if data.acorns < cost then return false, "no_acorns" end
		data.acorns -= cost
		data.beaverYldLv += 1
		fireBought({ level = data.beaverYldLv })
		return true, "ok"
	end

	return false, "unknown_item"
end

return EconomyService
