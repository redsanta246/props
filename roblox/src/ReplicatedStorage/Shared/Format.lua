--!strict
--[[
	Format.lua — Читаемое форматирование чисел для мобильного HUD (1 250, 12.4K, 1.5M).
]]

local Format = {}

-- Разбивает целое число пробелами по тысячам: 12500 -> "12 500"
function Format.spaced(n: number): string
	local rounded = math.floor(n + 0.5)
	local sign = ""
	if rounded < 0 then
		sign = "-"
		rounded = -rounded
	end
	local s = tostring(rounded)
	local out = s:reverse():gsub("(%d%d%d)", "%1 "):reverse()
	if out:sub(1, 1) == " " then
		out = out:sub(2)
	end
	return sign .. out
end

-- Компактный формат для больших значений: 15400 -> "15.4K", 2100000 -> "2.1M"
function Format.compact(n: number): string
	local absN = math.abs(n)
	if absN >= 1e9 then
		return string.format("%.2fB", n / 1e9):gsub("%.00B", "B")
	elseif absN >= 1e6 then
		return string.format("%.2fM", n / 1e6):gsub("%.00M", "M")
	elseif absN >= 1e4 then
		return string.format("%.1fK", n / 1e3):gsub("%.0K", "K")
	else
		return Format.spaced(n)
	end
end

return Format
