--!strict
--[[
	ToolInfo.lua — Метаданные активных инструментов v2 (Руки, Топор / Рунный топор, Бензопила / Про-бензопила).
	Показывает только визуальное название, иконку, акцент и имя 3D-модели (без цифр урона!).
]]

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage:WaitForChild("Config"))

local ToolInfo = {}

export type ToolVisual = {
	id: string,
	name: string,
	badge: string,
	accent: Color3,
	model: string?,
	evolved: boolean,
}

function ToolInfo.describe(
	activeTool: string,
	hasAxe: boolean,
	axeDmgLv: number,
	axeSpdLv: number,
	hasSaw: boolean,
	sawDmgLv: number,
	sawHeatLv: number,
	sawCoolLv: number
): ToolVisual
	if activeTool == "chainsaw" and hasSaw then
		local evo = Config.isSawEvolved(hasSaw, sawDmgLv, sawHeatLv, sawCoolLv)
		if evo then
			return {
				id = "chainsaw",
				name = "Про-бензопила",
				badge = "🔥",
				accent = Color3.fromRGB(255, 198, 72),
				model = Config.saw.modelEvo,
				evolved = true,
			}
		end
		return {
			id = "chainsaw",
			name = "Бензопила",
			badge = "⚙️",
			accent = Color3.fromRGB(238, 118, 74),
			model = Config.saw.modelBase,
			evolved = false,
		}
	elseif activeTool == "axe" and hasAxe then
		local evo = Config.isAxeEvolved(hasAxe, axeDmgLv, axeSpdLv)
		if evo then
			return {
				id = "axe",
				name = "Рунный топор",
				badge = "✨",
				accent = Color3.fromRGB(112, 224, 248),
				model = Config.axe.modelEvo,
				evolved = true,
			}
		end
		return {
			id = "axe",
			name = "Топор",
			badge = "🪓",
			accent = Color3.fromRGB(192, 212, 200),
			model = Config.axe.modelBase,
			evolved = false,
		}
	end

	return {
		id = "hands",
		name = "Руки",
		badge = "✊",
		accent = Color3.fromRGB(196, 178, 152),
		model = nil,
		evolved = false,
	}
end

function ToolInfo.getLabel(
	activeTool: string,
	hasAxe: boolean,
	axeDmgLv: number,
	axeSpdLv: number,
	hasSaw: boolean,
	sawDmgLv: number,
	sawHeatLv: number,
	sawCoolLv: number
): string
	local info = ToolInfo.describe(activeTool, hasAxe, axeDmgLv, axeSpdLv, hasSaw, sawDmgLv, sawHeatLv, sawCoolLv)
	return string.format("%s %s", info.badge, info.name)
end

return ToolInfo
