--!strict
--[[
	EconomyService.lua — Серверная экономика: деньги, древесина, инвентарь, продажа и покупки.
	Правило архитектуры: клиент НИКОГДА не присылает цены или суммы, только id товара или запрос продажи.
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local EconomyService = {}

local saveService: any = nil
local remotes: Folder = nil :: any
local onBeaverBought: ((Player, number) -> ())? = nil
local onGnomeEvent: ((Player, string) -> ())? = nil

function EconomyService.init(deps: {
	SaveService: any,
	Remotes: Folder,
	onBeaverBought: ((Player, number) -> ())?,
	onGnomeEvent: ((Player, string) -> ())?,
})
	saveService = deps.SaveService
	remotes = deps.Remotes
	onBeaverBought = deps.onBeaverBought
	onGnomeEvent = deps.onGnomeEvent
end

-- Отправляет актуальное состояние игрока в HUD клиента
function EconomyService.pushState(player: Player)
	local data = saveService.get(player)
	if not data then
		return
	end
	local stateRemote = remotes:FindFirstChild("StateUpdate") :: RemoteEvent?
	if not stateRemote then
		return
	end

	local stageMaxHp = Config.getStageMaxHp(data.stage)
	local stageFrac = 1 - math.clamp(data.treeHp / math.max(stageMaxHp, 1), 0, 1)
	local totalProgress = math.clamp(((data.stage - 1) + stageFrac) / Config.maxStage, 0, 1)
	if data.finished then
		totalProgress = 1
	end

	stateRemote:FireClient(player, {
		money = data.money,
		wood = data.wood,
		invCap = Config.getInvCapacity(data.invLvl),
		toolIndex = data.toolIndex,
		stage = data.stage,
		maxStage = Config.maxStage,
		treeHp = data.treeHp,
		stageMaxHp = stageMaxHp,
		totalProgress = totalProgress,
		beavers = data.beavers,
		hasCart = data.hasCart,
		speedLvl = data.speedLvl,
		invLvl = data.invLvl,
		totalFelled = data.totalFelled,
		finished = data.finished,
	})
end

-- Начисление древесины с удара игрока (при наличии тележки продаётся сразу 1:1 в монеты)
function EconomyService.addChoppedWood(player: Player, amount: number): (number, boolean)
	local data = saveService.get(player)
	if not data or amount <= 0 then
		return 0, false
	end

	if data.hasCart then
		local earned = math.floor(amount * Config.woodToMoney + 0.5)
		data.money += earned
		saveService.markDirty(player)
		return earned, true -- autoSold = true
	end

	local cap = Config.getInvCapacity(data.invLvl)
	local space = math.max(0, cap - data.wood)
	local gained = math.min(math.floor(amount + 0.5), space)
	if gained > 0 then
		data.wood += gained
		saveService.markDirty(player)
	end
	return gained, false
end

-- Начисление мгновенных монет (например, от пассивной добычи бобров — в инвентарь не идёт)
function EconomyService.addDirectMoney(player: Player, amount: number)
	local data = saveService.get(player)
	if not data or amount <= 0 then
		return
	end
	data.money += math.floor(amount + 0.5)
	saveService.markDirty(player)
end

-- Продажа всей древесины из инвентаря у торговца (или при финале)
function EconomyService.sellWood(player: Player, forceNoRangeCheck: boolean?): number
	local data = saveService.get(player)
	if not data or data.wood <= 0 then
		return 0
	end

	-- Проверяем дистанцию до магазина на сервере (кроме принудительной автопродажи на финале)
	if not forceNoRangeCheck and not data.hasCart then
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

	local earned = data.wood * Config.woodToMoney
	data.wood = 0
	data.money += earned
	saveService.markDirty(player)

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?
	if feedbackRemote then
		feedbackRemote:FireClient(player, "sold", { earned = earned })
	end
	EconomyService.pushState(player)
	return earned
end

-- Серверная валидация и выполнение покупки из магазина
-- Допустимые itemId: "tool", "beaver", "cart", "speed", "inv"
function EconomyService.tryBuy(player: Player, itemId: string): (boolean, string)
	local data = saveService.get(player)
	if not data then
		return false, "no_data"
	end

	local feedbackRemote = remotes:FindFirstChild("Feedback") :: RemoteEvent?

	if itemId == "tool" then
		-- Строгий порядок инструментов: можно купить только следующий (toolIndex + 1)
		local nextIdx = data.toolIndex + 1
		local nextTool = Config.tools[nextIdx]
		if not nextTool then
			return false, "maxed"
		end
		if data.money < nextTool.price then
			return false, "no_money"
		end
		data.money -= nextTool.price
		data.toolIndex = nextIdx
		saveService.markDirty(player)

		if nextIdx == 1 and onGnomeEvent then
			onGnomeEvent(player, "first_tool")
		end
		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", { item = "tool", index = nextIdx, name = nextTool.name })
		end
		EconomyService.pushState(player)
		return true, "ok"

	elseif itemId == "beaver" then
		if data.beavers >= Config.beaver.max then
			return false, "maxed"
		end
		local price = Config.getBeaverPrice(data.beavers)
		if data.money < price then
			return false, "no_money"
		end
		data.money -= price
		data.beavers += 1
		saveService.markDirty(player)

		if onBeaverBought then
			onBeaverBought(player, data.beavers)
		end
		if data.beavers == 1 and onGnomeEvent then
			onGnomeEvent(player, "first_beaver")
		end
		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", { item = "beaver", count = data.beavers })
		end
		EconomyService.pushState(player)
		return true, "ok"

	elseif itemId == "cart" then
		if data.hasCart then
			return false, "maxed"
		end
		if data.money < Config.cart.price then
			return false, "no_money"
		end
		data.money -= Config.cart.price
		data.hasCart = true
		-- Сразу продаём накопленную в инвентаре древесину
		if data.wood > 0 then
			data.money += data.wood * Config.woodToMoney
			data.wood = 0
		end
		saveService.markDirty(player)

		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", { item = "cart" })
		end
		EconomyService.pushState(player)
		return true, "ok"

	elseif itemId == "speed" then
		if data.speedLvl >= Config.speed.max then
			return false, "maxed"
		end
		local price = Config.getSpeedPrice(data.speedLvl)
		if data.money < price then
			return false, "no_money"
		end
		data.money -= price
		data.speedLvl += 1
		saveService.markDirty(player)

		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", { item = "speed", level = data.speedLvl })
		end
		EconomyService.pushState(player)
		return true, "ok"

	elseif itemId == "inv" then
		if data.invLvl >= Config.inv.max then
			return false, "maxed"
		end
		local price = Config.getInvPrice(data.invLvl)
		if data.money < price then
			return false, "no_money"
		end
		data.money -= price
		data.invLvl += 1
		saveService.markDirty(player)

		if feedbackRemote then
			feedbackRemote:FireClient(player, "bought", { item = "inv", level = data.invLvl })
		end
		EconomyService.pushState(player)
		return true, "ok"
	end

	return false, "unknown_item"
end

return EconomyService
