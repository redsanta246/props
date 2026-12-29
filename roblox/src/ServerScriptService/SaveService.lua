--!strict
--[[
	SaveService.lua — Сохранение и загрузка прогресса игрока в DataStoreService.
	Правила архитектуры:
	  • схема данных с полем version = 1 (чтобы будущие поля не ломали старые сейвы);
	  • pcall вокруг каждого обращения, до 3 повторов с паузой;
	  • автосейв каждые 60 секунд + сохранение при выходе + BindToClose;
	  • если DataStore недоступен (например, локальный тест в Studio без API Services),
	    игра продолжает работать в памяти и лишь пишет warn в консоль.
]]

local DataStoreService = game:GetService("DataStoreService")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")

local Config = require(ReplicatedStorage:WaitForChild("Config"))

export type PlayerData = {
	version: number,
	money: number,
	wood: number,
	toolIndex: number,
	stage: number,              -- Текущая стадия одного гигантского дерева (1..Config.maxStage)
	treeHp: number,             -- Остаток прочности текущей стадии
	sectorProgress: { number }, -- Прогресс рубки каждого из 12 секторов по кругу (0..1)
	beavers: number,
	hasCart: boolean,
	speedLvl: number,
	invLvl: number,
	totalFelled: number,        -- Сколько раз полностью срублено гигантское дерево
	finished: boolean,          -- Дерево уже повалено в текущем забеге (показаны титры)
}

local STORE_NAME = "GiantTree_PlayerData_v1"
local AUTOSAVE_INTERVAL = 60
local MAX_RETRIES = 3

local SaveService = {}

local store: DataStore? = nil
local storeAvailable = false
local cache: { [number]: PlayerData } = {}
local dirty: { [number]: boolean } = {}

local function makeEmptySectors(): { number }
	local arr: { number } = {}
	for i = 1, Config.treeVisual.radialSectors do
		arr[i] = 0
	end
	return arr
end

-- Создаёт чистый профиль нового игрока
function SaveService.createDefault(): PlayerData
	return {
		version = 1,
		money = 0,
		wood = 0,
		toolIndex = 0,
		stage = 1,
		treeHp = Config.getStageMaxHp(1),
		sectorProgress = makeEmptySectors(),
		beavers = 0,
		hasCart = false,
		speedLvl = 0,
		invLvl = 0,
		totalFelled = 0,
		finished = false,
	}
end

-- Мигрирует и валидирует загруженные данные (защита от битых/старых полей)
local function sanitize(raw: any): PlayerData
	local def = SaveService.createDefault()
	if type(raw) ~= "table" then
		return def
	end

	local stage = math.clamp(math.floor(tonumber(raw.stage or raw.tier) or 1), 1, Config.maxStage)
	local maxHp = Config.getStageMaxHp(stage)
	local hp = tonumber(raw.treeHp)
	if not hp or hp <= 0 or hp > maxHp then
		hp = maxHp
	end

	local sectors = makeEmptySectors()
	if type(raw.sectorProgress) == "table" then
		for i = 1, Config.treeVisual.radialSectors do
			local v = tonumber(raw.sectorProgress[i])
			if v then
				sectors[i] = math.clamp(v, 0, 1)
			end
		end
	end

	return {
		version = 1,
		money = math.max(0, math.floor(tonumber(raw.money) or 0)),
		wood = math.max(0, math.floor(tonumber(raw.wood) or 0)),
		toolIndex = math.clamp(math.floor(tonumber(raw.toolIndex) or 0), 0, Config.maxToolIndex),
		stage = stage,
		treeHp = hp,
		sectorProgress = sectors,
		beavers = math.clamp(math.floor(tonumber(raw.beavers) or 0), 0, Config.beaver.max),
		hasCart = raw.hasCart == true,
		speedLvl = math.clamp(math.floor(tonumber(raw.speedLvl) or 0), 0, Config.speed.max),
		invLvl = math.clamp(math.floor(tonumber(raw.invLvl) or 0), 0, Config.inv.max),
		totalFelled = math.max(0, math.floor(tonumber(raw.totalFelled) or 0)),
		finished = raw.finished == true,
	}
end

local function keyFor(userId: number): string
	return "player_" .. tostring(userId)
end

-- Вызов с 3 повторами и паузой (экспоненциальная задержка 0.5, 1.0, 1.5 с)
local function callWithRetries(fn: () -> any): (boolean, any)
	local lastErr: any = nil
	for attempt = 1, MAX_RETRIES do
		local ok, result = pcall(fn)
		if ok then
			return true, result
		end
		lastErr = result
		if attempt < MAX_RETRIES then
			task.wait(0.5 * attempt)
		end
	end
	return false, lastErr
end

function SaveService.init()
	local ok, ds = pcall(function()
		return DataStoreService:GetDataStore(STORE_NAME)
	end)
	if ok and ds then
		store = ds
		storeAvailable = true
	else
		storeAvailable = false
		warn("[SaveService] DataStore недоступен, прогресс будет храниться в памяти: " .. tostring(ds))
	end

	-- Фоновый автосейв каждые 60 секунд
	task.spawn(function()
		while true do
			task.wait(AUTOSAVE_INTERVAL)
			for _, player in ipairs(Players:GetPlayers()) do
				if dirty[player.UserId] then
					SaveService.save(player)
				end
			end
		end
	end)

	-- Сохраняем всех при остановке сервера
	game:BindToClose(function()
		for _, player in ipairs(Players:GetPlayers()) do
			SaveService.save(player)
		end
	end)
end

function SaveService.load(player: Player): PlayerData
	local uid = player.UserId
	if not storeAvailable or not store then
		local data = SaveService.createDefault()
		cache[uid] = data
		dirty[uid] = false
		return data
	end

	local ds = store :: DataStore
	local ok, loaded = callWithRetries(function()
		return ds:GetAsync(keyFor(uid))
	end)

	if not ok then
		warn(string.format("[SaveService] Ошибка загрузки для %s (%d): %s", player.Name, uid, tostring(loaded)))
		local data = SaveService.createDefault()
		cache[uid] = data
		dirty[uid] = false
		return data
	end

	local data = sanitize(loaded)
	cache[uid] = data
	dirty[uid] = false
	return data
end

function SaveService.get(player: Player): PlayerData?
	return cache[player.UserId]
end

function SaveService.markDirty(player: Player)
	dirty[player.UserId] = true
end

function SaveService.save(player: Player): boolean
	local uid = player.UserId
	local data = cache[uid]
	if not data then
		return false
	end
	if not storeAvailable or not store then
		return false
	end

	local ds = store :: DataStore
	local snapshot = table.clone(data)
	local ok, err = callWithRetries(function()
		ds:SetAsync(keyFor(uid), snapshot)
		return true
	end)

	if not ok then
		warn(string.format("[SaveService] Ошибка сохранения для %s (%d): %s", player.Name, uid, tostring(err)))
		return false
	end

	dirty[uid] = false
	return true
end

function SaveService.release(player: Player)
	SaveService.save(player)
	local uid = player.UserId
	cache[uid] = nil
	dirty[uid] = nil
end

return SaveService
