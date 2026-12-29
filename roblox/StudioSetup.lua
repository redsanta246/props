--[[
================================================================================
StudioSetup.lua — Автосборщик всей сцены в Roblox Studio за 1 клик!
================================================================================
КАК ПОЛЬЗОВАТЬСЯ НА ПК (займёт 3 минуты):
1. Открой файл roblox/GiantTree.rbxlx в Roblox Studio.
2. Импортируй нужные .glb файлы из папки props/ (File -> Import 3D, ОБЯЗАТЕЛЬНО
   выставь Scale Unit = Meter!). Импортируй прямо в Workspace.
3. Открой View -> Command Bar внизу Roblox Studio.
4. Скопируй ВЕСЬ этот скрипт целиком, вставь в Command Bar и нажми Enter.
5. Скрипт сам:
   • разложит шаблоны дерева, персонажей и природы по ReplicatedStorage/Assets/;
   • соберёт гигантское дерево (trunk_base_vplug + trunk_lower/upper + trunk_mid
     + trunk_top + 4 кроны canopy_cluster) в Workspace/TreeRoot с точным пивотом 1.8 м;
   • расставит весь лагерь, магазин (с 3 пьедесталами), эльфийские постройки и
     гнома на пне строго по координатам sborka-sceny-roblox.md (метры -> студы);
   • пометит все главные объекты тегом Hero и уберёт временные заглушки!
6. Нажми Play — игра полностью собрана и работает!
================================================================================
]]

local CollectionService = game:GetService("CollectionService")
local Lighting = game:GetService("Lighting")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Workspace = game:GetService("Workspace")

local M2S = 1 / 0.28 -- 1 метр = 3.57142857 студов (Scale Unit = Meter)

local function ensureFolder(parent, name)
	local f = parent:FindFirstChild(name)
	if f and f:IsA("Folder") then
		return f
	end
	f = Instance.new("Folder")
	f.Name = name
	f.Parent = parent
	return f
end

local assets = ensureFolder(ReplicatedStorage, "Assets")
local treesFolder = ensureFolder(assets, "Trees")
local charsFolder = ensureFolder(assets, "Characters")
local propsFolder = ensureFolder(assets, "Props")
local heroFolder = ensureFolder(Workspace, "Hero")
CollectionService:AddTag(heroFolder, "Hero")

-- Ищет импортированную модель по имени (без учёта регистра и суффикса .glb) в Workspace и ReplicatedStorage
local function findImported(stem)
	local lowerStem = string.lower(stem)
	local function matches(inst)
		if not (inst:IsA("Model") or inst:IsA("BasePart")) then
			return false
		end
		local n = string.lower(inst.Name):gsub("%.glb$", "")
		return n == lowerStem
	end

	for _, container in ipairs({ Workspace, treesFolder, charsFolder, propsFolder, ReplicatedStorage }) do
		for _, ch in ipairs(container:GetChildren()) do
			if matches(ch) then
				return ch
			end
		end
	end
	return nil
end

local function anchorAll(inst, canCollide)
	local function apply(p)
		p.Anchored = true
		if canCollide ~= nil then
			p.CanCollide = canCollide
		end
	end
	if inst:IsA("BasePart") then
		apply(inst)
	end
	for _, d in ipairs(inst:GetDescendants()) do
		if d:IsA("BasePart") then
			apply(d)
		end
	end
end

-- Ставит клон модели так, чтобы его нижняя граница оказалась на yMeters (или точный пивот для подвесных моделей)
local function placeHero(template, name, posMeters, yawDeg, scaleFactor, parent, pinTopOrigin)
	local raw = template:Clone()
	local mdl
	if raw:IsA("Model") then
		mdl = raw
	else
		mdl = Instance.new("Model")
		raw.Parent = mdl
		mdl.PrimaryPart = raw
	end
	mdl.Name = name
	if scaleFactor and math.abs(scaleFactor - 1) > 0.001 then
		mdl:ScaleTo(mdl:GetScale() * scaleFactor)
	end
	anchorAll(mdl, true)

	local targetPos = posMeters * M2S
	local cf = CFrame.new(targetPos) * CFrame.Angles(0, math.rad(yawDeg or 0), 0)
	mdl:PivotTo(cf)

	-- Выравниваем по низу (или по верху для подвесных лестницы/фонаря)
	local bboxCF, bboxSize = mdl:GetBoundingBox()
	if pinTopOrigin then
		local topY = bboxCF.Position.Y + bboxSize.Y * 0.5
		mdl:PivotTo(mdl:GetPivot() + Vector3.new(0, targetPos.Y - topY, 0))
	else
		local botY = bboxCF.Position.Y - bboxSize.Y * 0.5
		mdl:PivotTo(mdl:GetPivot() + Vector3.new(0, targetPos.Y - botY, 0))
	end

	mdl.Parent = parent
	CollectionService:AddTag(mdl, "Hero")
	return mdl
end

local placedLog = {}
local missingLog = {}

-- 1. Переносим шаблоны дерева, персонажей и природы в ReplicatedStorage/Assets/
local treeTemplates = {
	"trunk_stump_base", "trunk_chop_ring", "trunk_upper_tall",
	"trunk_base", "trunk_base_vplug", "trunk_base_socket", "trunk_wedge_plug",
	"trunk_lower", "trunk_upper", "trunk_mid", "trunk_top", "canopy_cluster",
	"chip_debris", "debris_chips",
	"trunk_base_cut01", "trunk_base_cut02", "trunk_base_cut03", "trunk_base_cut04", "trunk_base_cut05",
	"trunk_base_cut06", "trunk_base_cut07", "trunk_base_cut08", "trunk_base_cut09", "trunk_base_cut10",
}
for _, tname in ipairs(treeTemplates) do
	local found = findImported(tname)
	if found and found.Parent ~= treesFolder then
		found.Name = tname
		found.Parent = treesFolder
	end
end

local charTemplates = { "beaver_01", "beaver_02", "beaver_03", "wizard_sit", "wizard_stand" }
for _, cname in ipairs(charTemplates) do
	local found = findImported(cname)
	if found and found.Parent ~= charsFolder then
		found.Name = cname
		found.Parent = charsFolder
	end
end

-- Переносим импортированную природу и инструменты в ReplicatedStorage/Assets/Props
local naturePrefixes = {
	"boulder_", "rock_", "cliff_", "fallen_log", "stump_hollow", "tree_young",
	"anthill_", "cave_burrow", "glow_flora", "berry_bush", "reeds_", "stepping_stones",
	"mushroom_", "fern", "bush", "grass_tuft", "flower_patch", "vine", "dead_branch",
	"leaves_pile", "sapling", "axe_", "chainsaw",
}
for _, ch in ipairs(Workspace:GetChildren()) do
	if ch:IsA("Model") or ch:IsA("BasePart") then
		local low = string.lower(ch.Name):gsub("%.glb$", "")
		for _, pref in ipairs(naturePrefixes) do
			if string.sub(low, 1, #pref) == pref then
				ch.Name = low
				ch.Parent = propsFolder
				break
			end
		end
	end
end

-- 2. Собираем Workspace/TreeRoot (главное гигантское дерево 23 м + круговая рубка 360° как в The Forest)
local hasRadialTrunk = treesFolder:FindFirstChild("trunk_chop_ring")
	or treesFolder:FindFirstChild("trunk_stump_base")
local hasAnyTrunk = hasRadialTrunk
	or treesFolder:FindFirstChild("trunk_base_vplug")
	or treesFolder:FindFirstChild("trunk_base")
	or treesFolder:FindFirstChild("trunk_base_cut01")

if hasAnyTrunk then
	local oldRoot = Workspace:FindFirstChild("TreeRoot")
	if oldRoot then
		oldRoot:Destroy()
	end
	local treeRoot = Instance.new("Model")
	treeRoot.Name = "TreeRoot"
	treeRoot.Parent = Workspace
	CollectionService:AddTag(treeRoot, "Hero")

	local splitStuds = 1.75 * M2S
	local falling = Instance.new("Model")
	falling.Name = "FallingAssembly"
	falling.Parent = treeRoot

	local fallPivot = Instance.new("Part")
	fallPivot.Name = "FallPivot"
	fallPivot.Size = Vector3.new(1, 1, 1)
	fallPivot.CFrame = CFrame.new(0, splitStuds, 0)
	fallPivot.Transparency = 1
	fallPivot.CanCollide = false
	fallPivot.Anchored = true
	fallPivot.Parent = falling
	falling.PrimaryPart = fallPivot

	if hasRadialTrunk then
		-- Новый режим 360° (The Forest): пень 0..1.30 м + кольцо рубки 1.30..2.20 м (24×6 = 144 куска + шпилька) + верх 2.20..8 м
		local tplStump = treesFolder:FindFirstChild("trunk_stump_base")
		if tplStump then
			placeHero(tplStump, "trunk_stump_base", Vector3.new(0, 0, 0), 0, 1, treeRoot, false)
			table.insert(placedLog, "trunk_stump_base (0..1.30 м)")
		else
			table.insert(missingLog, "trunk_stump_base")
		end

		local tplRing = treesFolder:FindFirstChild("trunk_chop_ring")
		if tplRing then
			placeHero(tplRing, "trunk_chop_ring", Vector3.new(0, 1.30, 0), 0, 1, treeRoot, false)
			table.insert(placedLog, "trunk_chop_ring (24×6 + шпилька)")
		else
			table.insert(missingLog, "trunk_chop_ring")
		end

		local tplUpperTall = treesFolder:FindFirstChild("trunk_upper_tall")
		if tplUpperTall then
			placeHero(tplUpperTall, "trunk_upper_tall", Vector3.new(0, 2.20, 0), 0, 1, falling, false)
			table.insert(placedLog, "trunk_upper_tall (2.20..8 м в FallingAssembly)")
		else
			table.insert(missingLog, "trunk_upper_tall")
		end
	else
		-- Запасной режим (старые V-plug модели)
		local tplUpper = treesFolder:FindFirstChild("trunk_upper")
		if tplUpper then
			local up = placeHero(tplUpper, "trunk_upper", Vector3.new(0, 1.80, 0), 0, 1, falling, false)
			for _, d in ipairs(up:GetDescendants()) do
				if d:IsA("BasePart") then
					d.Transparency = 1
					d.CanCollide = false
				end
			end
			table.insert(placedLog, "trunk_upper (в FallingAssembly)")
		end

		for _, bname in ipairs({ "trunk_base_vplug", "trunk_base", "trunk_lower" }) do
			local tpl = treesFolder:FindFirstChild(bname)
			if tpl then
				placeHero(tpl, bname, Vector3.new(0, 0, 0), 0, 1, treeRoot, false)
				table.insert(placedLog, bname)
			end
		end
	end

	local tplMid = treesFolder:FindFirstChild("trunk_mid")
	if tplMid then
		placeHero(tplMid, "trunk_mid", Vector3.new(0, 8.0, 0), 0, 1, falling, false)
		table.insert(placedLog, "trunk_mid (Y=8 м)")
	else
		table.insert(missingLog, "trunk_mid")
	end

	local tplTop = treesFolder:FindFirstChild("trunk_top")
	if tplTop then
		placeHero(tplTop, "trunk_top", Vector3.new(0, 16.0, 0), 0, 1, falling, false)
		table.insert(placedLog, "trunk_top (Y=16 м)")
	else
		table.insert(missingLog, "trunk_top")
	end

	-- 4 перекрывающиеся кроны canopy_cluster по таблице sborka-sceny-roblox.md
	local tplCanopy = treesFolder:FindFirstChild("canopy_cluster")
	if tplCanopy then
		local canopySpecs = {
			{ pos = Vector3.new(2.5, 19.0, 1.5),  yaw = 0,   sc = 1.00 },
			{ pos = Vector3.new(-2.8, 20.0, 0.5), yaw = 40,  sc = 0.95 },
			{ pos = Vector3.new(0.5, 21.5, -2.5), yaw = 110, sc = 1.05 },
			{ pos = Vector3.new(-0.5, 22.0, 2.0), yaw = 200, sc = 0.90 },
		}
		for i, c in ipairs(canopySpecs) do
			local cl = placeHero(tplCanopy, "canopy_cluster_" .. i, c.pos, c.yaw, c.sc, falling, false)
			anchorAll(cl, false)
		end
		table.insert(placedLog, "canopy_cluster ×4")
	else
		table.insert(missingLog, "canopy_cluster")
	end
else
	table.insert(missingLog, "trunk_chop_ring + trunk_stump_base + trunk_upper_tall")
end

-- 3. Расставляем Лагерь, Магазин и Эльфийские постройки по sborka-sceny-roblox.md
local heroLayout = {
	-- Лагерь лесоруба (точка отсчёта 12, 0, 7)
	{ stem = "tent",            pos = Vector3.new(12.0, 0, 9.5),    yaw = 20,  top = false },
	{ stem = "campfire",        pos = Vector3.new(12.0, 0, 5.5),    yaw = 0,   top = false },
	{ stem = "stump_seat",      pos = Vector3.new(13.8, 0, 5.2),    yaw = 35,  top = false },
	{ stem = "workbench",       pos = Vector3.new(9.0, 0, 7.0),     yaw = -90, top = false },
	{ stem = "woodpile",        pos = Vector3.new(15.0, 0, 7.6),    yaw = 90,  top = false },
	-- Магазин (точка отсчёта -12, 0, 6)
	{ stem = "merchant_stand",  pos = Vector3.new(-12.0, 0, 6.0),   yaw = 90,  top = false },
	{ stem = "tool_stand",      pos = Vector3.new(-14.5, 0, 7.8),   yaw = 115, top = false },
	{ stem = "sign_board",      pos = Vector3.new(-9.6, 0, 8.6),    yaw = 70,  top = false },
	{ stem = "log_pile_sale",   pos = Vector3.new(-15.0, 0, 4.2),   yaw = 0,   top = false },
	{ stem = "coin_pile",       pos = Vector3.new(-11.4, 0, 4.9),   yaw = 0,   top = false },
	-- Три пьедестала апгрейдов
	{ stem = "upgrade_pedestal", name = "upgrade_pedestal_1", pos = Vector3.new(-13.2, 0, 3.4), yaw = 0, top = false },
	{ stem = "upgrade_pedestal", name = "upgrade_pedestal_2", pos = Vector3.new(-11.5, 0, 2.8), yaw = 0, top = false },
	{ stem = "upgrade_pedestal", name = "upgrade_pedestal_3", pos = Vector3.new(-9.8,  0, 3.2), yaw = 0, top = false },
	-- Эльфийские постройки (вплотную к стволу и кроне; у лестницы и фонаря крепление наверху!)
	{ stem = "elf_platform",    pos = Vector3.new(3.2, 13.6, 0),    yaw = 0,   top = false },
	{ stem = "rope_ladder",     pos = Vector3.new(5.15, 14.2, 0),   yaw = 90,  top = true  },
	{ stem = "hanging_lantern", pos = Vector3.new(-2.4, 19.2, 1.5), yaw = 0,   top = true  },
	{ stem = "log_bridge",      pos = Vector3.new(9.0, 0.0, -8.0),  yaw = 0,   top = false },
}

local movedOriginals = {}
for _, spec in ipairs(heroLayout) do
	local tpl = findImported(spec.stem)
	if tpl then
		local objName = spec.name or spec.stem
		local prev = heroFolder:FindFirstChild(objName)
		if prev then
			prev:Destroy()
		end
		placeHero(tpl, objName, spec.pos, spec.yaw, 1, heroFolder, spec.top)
		movedOriginals[tpl] = spec.stem
		table.insert(placedLog, objName)
	else
		table.insert(missingLog, spec.stem)
	end
end

-- Убираем исходники Hero-моделей из корня Workspace в Assets/Props, чтобы не дублировались
for orig, stem in pairs(movedOriginals) do
	if orig.Parent == Workspace then
		orig.Name = stem
		orig.Parent = propsFolder
	end
end

-- Если импортировали настоящий merchant_stand, убираем временную заглушку
if heroFolder:FindFirstChild("merchant_stand") then
	local ph = heroFolder:FindFirstChild("PlaceholderMerchant")
	if ph then
		ph:Destroy()
	end
end

-- 4. Сажаем гнома-колдуна на stump_seat (13.8, 0, 5.2) лицом к дереву
-- (в wizard_sit.glb сиденье уже на высоте 0.44 м, а низ посоха ровно на Y=0!)
local wizTpl = charsFolder:FindFirstChild("wizard_sit") or charsFolder:FindFirstChild("wizard_stand")
if wizTpl then
	local oldGnome = heroFolder:FindFirstChild("GnomeNPC")
	if oldGnome then
		oldGnome:Destroy()
	end
	local seatPos = Vector3.new(13.8, 0, 5.2)
	local wiz = placeHero(wizTpl, "GnomeNPC", seatPos, 0, 1, heroFolder, false)
	local posStuds = wiz:GetPivot().Position
	wiz:PivotTo(CFrame.lookAt(posStuds, Vector3.new(0, posStuds.Y, 0)))
	table.insert(placedLog, "GnomeNPC (на stump_seat, посох на земле)")
else
	table.insert(missingLog, "wizard_sit")
end

-- 5. Тёплый закатный свет (из чек-листа sborka-sceny-roblox.md)
Lighting.ClockTime = 17.5
Lighting.Brightness = 2.2
Lighting.GlobalShadows = true

print("====================================================================")
print(string.format("[StudioSetup] Расставлено объектов: %d", #placedLog))
if #placedLog > 0 then
	print("  ✅ " .. table.concat(placedLog, ", "))
end
if #missingLog > 0 then
	print("  ⚠️ Не найдены (доимпортируй .glb при желании): " .. table.concat(missingLog, ", "))
end
print("[StudioSetup] Готово! Нажимай Play (F5) и проверяй сцену.")
print("====================================================================")
