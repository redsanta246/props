--!strict
--[[
	ToolInfo.lua — Описания, подписи и цвета карточек инструментов для HUD и магазина.
	Все числовые параметры (цена, урон, скорость) берутся из Config.lua.
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local ToolInfo = {}

ToolInfo.META = {
	[0] = { badge = "✊", accent = Color3.fromRGB(178, 165, 148), shortDesc = "Голые руки" },
	[1] = { badge = "🪨", accent = Color3.fromRGB(158, 164, 170), shortDesc = "Первый нормальный топор" },
	[2] = { badge = "🪓", accent = Color3.fromRGB(190, 202, 214), shortDesc = "Рубит заметно глубже" },
	[3] = { badge = "✨", accent = Color3.fromRGB(110, 218, 240), shortDesc = "Магический рунный край" },
	[4] = { badge = "⚔️", accent = Color3.fromRGB(224, 166, 92),  shortDesc = "Тяжёлый двуручный замах" },
	[5] = { badge = "⚙️", accent = Color3.fromRGB(235, 114, 72),  shortDesc = "Вгрызается в ствол" },
	[6] = { badge = "🔥", accent = Color3.fromRGB(255, 204, 74),  shortDesc = "Финальная мощь лесоруба" },
}

function ToolInfo.get(index: number)
	local cfg = Config.tools[index] or Config.tools[0]
	local meta = ToolInfo.META[index] or ToolInfo.META[0]
	return {
		index = index,
		name = cfg.name,
		price = cfg.price,
		dmg = cfg.dmg,
		rate = cfg.rate,
		model = cfg.model,
		badge = meta.badge,
		accent = meta.accent,
		shortDesc = meta.shortDesc,
	}
end

function ToolInfo.getLabel(index: number): string
	local info = ToolInfo.get(index)
	return string.format("%s %s", info.badge, info.name)
end

return ToolInfo
