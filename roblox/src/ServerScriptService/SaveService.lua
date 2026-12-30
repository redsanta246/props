--!strict
--[[
	SaveService.lua — Сохранение и загрузка прогресса игрока v2 в DataStoreService.
	Схема v2 хранит:
	  • две валюты: sawdustBag (рюкзак), sawdustBank (опилки в банке), acorns (жёлуди);
	  • инструменты + уровни прокачки: hasAxe (axeDmgLv, axeSpdLv), hasSaw (sawDmgLv, sawHeatLv, sawCoolLv), activeTool;
	  • персонажа: carryLv, moveLv, yieldLv;
	  • бобров: beavers (0..2), beaverSpdLv, beaverYldLv;
	  • состояние дерева: sectorLayers[1..24] (0..6), sectorHp[1..24], spindleHp, ringsCleared, notchesBroken.
]]

local DataStoreService = game:GetService("DataStoreService")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")

local Config = require(ReplicatedStorage:WaitForChild("Config"))

export type PlayerData = {
	version: number,
	sawdustBag: number,
	sawdustBank: number,
	acorns: number,
	hasAxe: boolean,
	axeDmgLv: number,
	axeSpdLv: number,
	hasSaw: boolean,
	sawDmgLv: number,
	sawHeatLv: number,
	sawCoolLv: number,
	carryLv: number,
	moveLv: number,
	yieldLv: number,
	beavers: number,
	beaverSpdLv: number,
	beaverYldLv: number,
	activeTool: string, -- "hands" | "axe" | "chainsaw"
	sectorLayers: { number }, -- 1..24: сколько слоёв уже пробито (0..6)
	sectorHp: { number },     -- 1..24: остаток скрытого HP текущего слоя
	spindleHp: number,        -- остаток скрытого HP центральной шпильки
	ringsCleared: number,     -- сколько полных колец 360° снято (0..6)
	notchesBroken: number,    -- сколько индивидуальных выемок пробито (0..144)
	totalFelled: number,
	finished: boolean,
}

local STORE_NAME = "GiantTree_PlayerData_v2"
local AUTOSAVE_INTERVAL = 60
local MAX_RETRIES = 3

local SaveService = {}

local store: DataStore? = nil
local storeAvailable = false
local cache: { [number]: PlayerData } = {}
local dirty: { [number]: boolean } = {}

local function makeInitialTreeArrays(): ({ number }, { number })
	local layers: { number } = {}
	local hps: { number } = {}
	local l0Hp = Config.tree.layerNotchHp[1]
	for i = 1, Config.tree.sectors do
		layers[i] = 0
		hps[i] = l0Hp
	end
	return layers, hps
end

function SaveService.createDefault(): PlayerData
	local layers, hps = makeInitialTreeArrays()
	return {
		version = 2,
		sawdustBag = 0,
		sawdustBank = 0,
		acorns = 0,
		hasAxe = false,
		axeDmgLv = 0,
		axeSpdLv = 0,
		hasSaw = false,
		sawDmgLv = 0,
		sawHeatLv = 0,
		sawCoolLv = 0,
		carryLv = 0,
		moveLv = 0,
		yieldLv = 0,
		beavers = 0,
		beaverSpdLv = 0,
		beaverYldLv = 0,
		activeTool = "hands",
		sectorLayers = layers,
		sectorHp = hps,
		spindleHp = Config.tree.spindleHp,
		ringsCleared = 0,
		notchesBroken = 0,
		totalFelled = 0,
		finished = false,
	}
end

local function sanitize(raw: any): PlayerData
	local def = SaveService.createDefault()
	if type(raw) ~= "table" or tonumber(raw.version) ~= 2 then
		return def
	end

	local hasAxe = raw.hasAxe == true
	local hasSaw = raw.hasSaw == true
	local activeTool = tostring(raw.activeTool or "hands")
	if activeTool == "chainsaw" and not hasSaw then
		activeTool = if hasAxe then "axe" else "hands"
	elseif activeTool == "axe" and not hasAxe then
		activeTool = "hands"
	elseif activeTool ~= "hands" and activeTool ~= "axe" and activeTool ~= "chainsaw" then
		activeTool = if hasSaw then "chainsaw" elseif hasAxe then "axe" else "hands"
	end

	local layers, hps = makeInitialTreeArrays()
	local broken = 0
	local minLayer = Config.tree.layers
	if type(raw.sectorLayers) == "table" then
		for i = 1, Config.tree.sectors do
			local lv = math.clamp(math.floor(tonumber(raw.sectorLayers[i]) or 0), 0, Config.tree.layers)
			layers[i] = lv
			broken += lv
			if lv < minLayer then
				minLayer = lv
			end
			if lv < Config.tree.layers then
				local maxLayerHp = Config.tree.layerNotchHp[lv + 1] or Config.tree.layerNotchHp[1]
				local savedHp = type(raw.sectorHp) == "table" and tonumber(raw.sectorHp[i]) or nil
				if savedHp and savedHp > 0 and savedHp <= maxLayerHp then
					hps[i] = savedHp
				else
					hps[i] = maxLayerHp
				end
			else
				hps[i] = 0
			end
		end
	else
		minLayer = 0
	end

	local spindleHp = tonumber(raw.spindleHp)
	if not spindleHp or spindleHp < 0 or spindleHp > Config.tree.spindleHp then
		spindleHp = Config.tree.spindleHp
	end

	return {
		version = 2,
		sawdustBag = math.max(0, math.floor(tonumber(raw.sawdustBag) or 0)),
		sawdustBank = math.max(0, math.floor(tonumber(raw.sawdustBank) or 0)),
		acorns = math.max(0, math.floor(tonumber(raw.acorns) or 0)),
		hasAxe = hasAxe,
		axeDmgLv = math.clamp(math.floor(tonumber(raw.axeDmgLv) or 0), 0, Config.axe.maxDmgLv),
		axeSpdLv = math.clamp(math.floor(tonumber(raw.axeSpdLv) or 0), 0, Config.axe.maxSpdLv),
		hasSaw = hasSaw,
		sawDmgLv = math.clamp(math.floor(tonumber(raw.sawDmgLv) or 0), 0, Config.saw.maxDmgLv),
		sawHeatLv = math.clamp(math.floor(tonumber(raw.sawHeatLv) or 0), 0, Config.saw.maxHeatLv),
		sawCoolLv = math.clamp(math.floor(tonumber(raw.sawCoolLv) or 0), 0, Config.saw.maxCoolLv),
		carryLv = math.clamp(math.floor(tonumber(raw.carryLv) or 0), 0, Config.char.maxCarryLv),
		moveLv = math.clamp(math.floor(tonumber(raw.moveLv) or 0), 0, Config.char.maxMoveLv),
		yieldLv = math.clamp(math.floor(tonumber(raw.yieldLv) or 0), 0, Config.char.maxYieldLv),
		beavers = math.clamp(math.floor(tonumber(raw.beavers) or 0), 0, Config.beaver.max),
		beaverSpdLv = math.clamp(math.floor(tonumber(raw.beaverSpdLv) or 0), 0, Config.beaver.maxSpdLv),
		beaverYldLv = math.clamp(math.floor(tonumber(raw.beaverYldLv) or 0), 0, Config.beaver.maxYldLv),
		activeTool = activeTool,
		sectorLayers = layers,
		sectorHp = hps,
		spindleHp = spindleHp,
		ringsCleared = math.clamp(math.max(minLayer, math.floor(tonumber(raw.ringsCleared) or 0)), 0, Config.tree.layers),
		notchesBroken = broken,
		totalFelled = math.max(0, math.floor(tonumber(raw.totalFelled) or 0)),
		finished = raw.finished == true,
	}
end

local function keyFor(userId: number): string
	return "player_" .. tostring(userId)
end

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
	snapshot.sectorLayers = table.clone(data.sectorLayers)
	snapshot.sectorHp = table.clone(data.sectorHp)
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
