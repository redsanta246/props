--!strict
--[[
	HudClient.client.lua — Мобильный HUD и 4-вкладочный Магазин v2 (БЕЗ полосы HP дерева и БЕЗ цифр урона!).
	  • Верхняя полоса: 💰 Опилки (банк) | 🪵 Рюкзак X/Cap | 🌰 Жёлуди.
	  • Внизу слева: переключатель активного инструмента (✊ Руки / 🪓 Топор / ⚙️ Пила) + шкала нагрева пилы 🔥/❄️!
	  • Внизу справа: кнопка «🛒 Магазин» (подсвечивается точкой, если хватает опилок ИЛИ жёлудей).
	  • Магазин с 4 вкладками: [Перс] [Топор] [Пила] [🦫 Бобры].
	  • Реплики гнома над головой + баннер и финальные титры.
]]

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local Shared = ReplicatedStorage:WaitForChild("Shared")
local Format = require(Shared:WaitForChild("Format"))
local ToolInfo = require(Shared:WaitForChild("ToolInfo"))
local Anim = require(Shared:WaitForChild("Anim"))

local Remotes = ReplicatedStorage:WaitForChild("Remotes")
local StateUpdate = Remotes:WaitForChild("StateUpdate") :: RemoteEvent
local BuyRequest = Remotes:WaitForChild("BuyRequest") :: RemoteEvent
local SwapToolRequest = Remotes:WaitForChild("SwapToolRequest") :: RemoteEvent
local SellRequest = Remotes:WaitForChild("SellRequest") :: RemoteEvent
local RestartRequest = Remotes:WaitForChild("RestartRequest") :: RemoteEvent
local FeedbackRemote = Remotes:WaitForChild("Feedback") :: RemoteEvent

local player = Players.LocalPlayer
local playerGui = player:WaitForChild("PlayerGui")

local state = {
	sawdustBag = 0,
	sawdustCap = Config.getCarryCapacity(0),
	sawdustBank = 0,
	acorns = 0,
	hasAxe = false,
	axeDmgLv = 0,
	axeSpdLv = 0,
	axeEvolved = false,
	hasSaw = false,
	sawDmgLv = 0,
	sawHeatLv = 0,
	sawCoolLv = 0,
	sawEvolved = false,
	carryLv = 0,
	moveLv = 0,
	yieldLv = 0,
	beavers = 0,
	beaverSpdLv = 0,
	beaverYldLv = 0,
	activeTool = "hands",
	heat = 0,
	overheated = false,
	totalFelled = 0,
	finished = false,
}

local displayedBank = 0
local shopOpen = false
local activeTab: "char" | "axe" | "saw" | "beaver" = "axe"

local function addCorner(inst: GuiObject, radius: number)
	local c = Instance.new("UICorner")
	c.CornerRadius = UDim.new(0, radius)
	c.Parent = inst
end

local function addStroke(inst: GuiObject, color: Color3, thickness: number?)
	local s = Instance.new("UIStroke")
	s.Color = color
	s.Thickness = thickness or 1.5
	s.Transparency = 0.25
	s.Parent = inst
end

-- === КОРНЕВОЙ SCREEN GUI ===
local screenGui = Instance.new("ScreenGui")
screenGui.Name = "GiantTreeHUD"
screenGui.ResetOnSpawn = false
screenGui.IgnoreGuiInset = false
screenGui.ZIndexBehavior = Enum.ZIndexBehavior.Sibling
screenGui.Parent = playerGui

-- 1. ВЕРХНЯЯ ПОЛОСА (Опилки в банке | Рюкзак | Жёлуди) — НЕТ полоски HP!
local topBar = Instance.new("Frame")
topBar.Name = "TopBar"
topBar.AnchorPoint = Vector2.new(0.5, 0)
topBar.Position = UDim2.new(0.5, 0, 0, 10)
topBar.Size = UDim2.new(0.95, 0, 0, 50)
topBar.BackgroundColor3 = Color3.fromRGB(18, 28, 22)
topBar.BackgroundTransparency = 0.14
topBar.Parent = screenGui
addCorner(topBar, 14)
addStroke(topBar, Color3.fromRGB(64, 110, 82), 1.5)

local topConstraint = Instance.new("UISizeConstraint")
topConstraint.MaxSize = Vector2.new(660, 54)
topConstraint.Parent = topBar

local topLayout = Instance.new("UIListLayout")
topLayout.FillDirection = Enum.FillDirection.Horizontal
topLayout.HorizontalAlignment = Enum.HorizontalAlignment.Center
topLayout.VerticalAlignment = Enum.VerticalAlignment.Center
topLayout.Padding = UDim.new(0, 7)
topLayout.Parent = topBar

local function makeTopPill(name: string, widthScale: number, textColor: Color3): TextLabel
	local lbl = Instance.new("TextLabel")
	lbl.Name = name
	lbl.Size = UDim2.new(widthScale, -8, 0.82, 0)
	lbl.BackgroundColor3 = Color3.fromRGB(26, 40, 32)
	lbl.BackgroundTransparency = 0.22
	lbl.Font = Enum.Font.GothamBold
	lbl.TextColor3 = textColor
	lbl.TextScaled = true
	lbl.Text = "..."
	lbl.Parent = topBar
	addCorner(lbl, 10)

	local pad = Instance.new("UIPadding")
	pad.PaddingLeft = UDim.new(0, 7)
	pad.PaddingRight = UDim.new(0, 7)
	pad.PaddingTop = UDim.new(0, 4)
	pad.PaddingBottom = UDim.new(0, 4)
	pad.Parent = lbl
	return lbl
end

local bankLabel = makeTopPill("SawdustBank", 0.34, Color3.fromRGB(255, 220, 105))
local bagLabel = makeTopPill("SawdustBag", 0.37, Color3.fromRGB(232, 240, 232))
local acornLabel = makeTopPill("Acorns", 0.29, Color3.fromRGB(255, 192, 112))

-- Подсказка «Рюкзак полон! К Торговцу»
local fullHint = Instance.new("TextButton")
fullHint.Name = "FullBagHint"
fullHint.AnchorPoint = Vector2.new(0.5, 0)
fullHint.Position = UDim2.new(0.5, 0, 0, 66)
fullHint.Size = UDim2.fromOffset(244, 34)
fullHint.BackgroundColor3 = Color3.fromRGB(228, 178, 52)
fullHint.TextColor3 = Color3.fromRGB(24, 20, 12)
fullHint.Font = Enum.Font.GothamBold
fullHint.TextSize = 14
fullHint.Text = "🎒 Рюкзак полон! К Торговцу"
fullHint.Visible = false
fullHint.Parent = screenGui
addCorner(fullHint, 10)
fullHint.MouseButton1Click:Connect(function()
	SellRequest:FireServer()
end)

-- 2. ЛЕВЫЙ НИЖНИЙ УГОЛ: ПЕРЕКЛЮЧАТЕЛЬ ИНСТРУМЕНТОВ + ШКАЛА НАГРЕВА БЕНЗОПИЛЫ
local toolDock = Instance.new("Frame")
toolDock.Name = "ToolDock"
toolDock.AnchorPoint = Vector2.new(0, 1)
toolDock.Position = UDim2.new(0, 14, 1, -18)
toolDock.Size = UDim2.fromOffset(210, 86)
toolDock.BackgroundTransparency = 1
toolDock.Parent = screenGui

-- Шкала нагрева бензопилы (видна только после покупки бензопилы)
local heatFrame = Instance.new("Frame")
heatFrame.Name = "HeatBar"
heatFrame.Position = UDim2.fromOffset(0, 0)
heatFrame.Size = UDim2.new(1, 0, 0, 26)
heatFrame.BackgroundColor3 = Color3.fromRGB(24, 20, 20)
heatFrame.BackgroundTransparency = 0.14
heatFrame.Visible = false
heatFrame.Parent = toolDock
addCorner(heatFrame, 8)
addStroke(heatFrame, Color3.fromRGB(168, 92, 68), 1.5)

local heatFill = Instance.new("Frame")
heatFill.Name = "Fill"
heatFill.Size = UDim2.new(0, 0, 1, 0)
heatFill.BackgroundColor3 = Color3.fromRGB(255, 142, 56)
heatFill.BorderSizePixel = 0
heatFill.Parent = heatFrame
addCorner(heatFill, 8)

local heatText = Instance.new("TextLabel")
heatText.Size = UDim2.fromScale(1, 1)
heatText.BackgroundTransparency = 1
heatText.Font = Enum.Font.GothamBlack
heatText.TextSize = 12
heatText.TextColor3 = Color3.fromRGB(255, 248, 240)
heatText.TextStrokeTransparency = 0.35
heatText.Text = "🔥 Нагрев 0%"
heatText.ZIndex = 2
heatText.Parent = heatFrame

local toolRow = Instance.new("Frame")
toolRow.Position = UDim2.fromOffset(0, 32)
toolRow.Size = UDim2.new(1, 0, 0, 52)
toolRow.BackgroundTransparency = 1
toolRow.Parent = toolDock

local toolRowLayout = Instance.new("UIListLayout")
toolRowLayout.FillDirection = Enum.FillDirection.Horizontal
toolRowLayout.Padding = UDim.new(0, 8)
toolRowLayout.VerticalAlignment = Enum.VerticalAlignment.Center
toolRowLayout.Parent = toolRow

local function makeToolBtn(name: string, text: string): TextButton
	local b = Instance.new("TextButton")
	b.Name = name
	b.Size = UDim2.fromOffset(98, 50)
	b.BackgroundColor3 = Color3.fromRGB(26, 40, 32)
	b.TextColor3 = Color3.fromRGB(224, 240, 230)
	b.Font = Enum.Font.GothamBold
	b.TextSize = 13
	b.TextWrapped = true
	b.Text = text
	b.Parent = toolRow
	addCorner(b, 12)
	addStroke(b, Color3.fromRGB(82, 134, 98), 1.5)
	return b
end

local btnAxeSlot = makeToolBtn("BtnAxe", "✊ Руки")
local btnSawSlot = makeToolBtn("BtnSaw", "⚙️ Пила")
btnSawSlot.Visible = false

btnAxeSlot.MouseButton1Click:Connect(function()
	if state.hasAxe then
		SwapToolRequest:FireServer("axe")
	else
		SwapToolRequest:FireServer("hands")
	end
end)

btnSawSlot.MouseButton1Click:Connect(function()
	if state.hasSaw then
		SwapToolRequest:FireServer("chainsaw")
	end
end)

-- 3. ПРАВЫЙ НИЖНИЙ УГОЛ: КНОПКА МАГАЗИНА
local shopBtn = Instance.new("TextButton")
shopBtn.Name = "ShopButton"
shopBtn.AnchorPoint = Vector2.new(1, 1)
shopBtn.Position = UDim2.new(1, -14, 1, -18)
shopBtn.Size = UDim2.fromOffset(146, 52)
shopBtn.BackgroundColor3 = Color3.fromRGB(48, 148, 88)
shopBtn.TextColor3 = Color3.fromRGB(255, 255, 255)
shopBtn.Font = Enum.Font.GothamBlack
shopBtn.TextSize = 17
shopBtn.Text = "🛒 Магазин"
shopBtn.Parent = screenGui
addCorner(shopBtn, 14)
addStroke(shopBtn, Color3.fromRGB(142, 236, 176), 2)

local shopDot = Instance.new("Frame")
shopDot.Name = "ReadyDot"
shopDot.AnchorPoint = Vector2.new(1, 0)
shopDot.Position = UDim2.new(1, -6, 0, 6)
shopDot.Size = UDim2.fromOffset(12, 12)
shopDot.BackgroundColor3 = Color3.fromRGB(255, 224, 72)
shopDot.Visible = false
shopDot.Parent = shopBtn
addCorner(shopDot, 6)

-- 4. ПАНЕЛЬ МАГАЗИНА С 4 ВКЛАДКАМИ
local shopPanel = Instance.new("Frame")
shopPanel.Name = "ShopPanel"
shopPanel.AnchorPoint = Vector2.new(0.5, 1)
shopPanel.Position = UDim2.new(0.5, 0, 1.6, 0)
shopPanel.Size = UDim2.new(0.95, 0, 0.56, 0)
shopPanel.BackgroundColor3 = Color3.fromRGB(17, 25, 20)
shopPanel.BackgroundTransparency = 0.04
shopPanel.Visible = false
shopPanel.Parent = screenGui
addCorner(shopPanel, 18)
addStroke(shopPanel, Color3.fromRGB(86, 162, 114), 2)

local shopMaxConstraint = Instance.new("UISizeConstraint")
shopMaxConstraint.MaxSize = Vector2.new(640, 440)
shopMaxConstraint.Parent = shopPanel

local shopHeader = Instance.new("Frame")
shopHeader.Size = UDim2.new(1, 0, 0, 42)
shopHeader.BackgroundTransparency = 1
shopHeader.Parent = shopPanel

local shopTitle = Instance.new("TextLabel")
shopTitle.Position = UDim2.fromOffset(14, 0)
shopTitle.Size = UDim2.new(0.75, 0, 1, 0)
shopTitle.BackgroundTransparency = 1
shopTitle.Font = Enum.Font.GothamBlack
shopTitle.TextSize = 18
shopTitle.TextXAlignment = Enum.TextXAlignment.Left
shopTitle.TextColor3 = Color3.fromRGB(214, 244, 224)
shopTitle.Text = "🛒 Лавка улучшений"
shopTitle.Parent = shopHeader

local closeShopBtn = Instance.new("TextButton")
closeShopBtn.AnchorPoint = Vector2.new(1, 0.5)
closeShopBtn.Position = UDim2.new(1, -10, 0.5, 0)
closeShopBtn.Size = UDim2.fromOffset(32, 32)
closeShopBtn.BackgroundColor3 = Color3.fromRGB(40, 56, 46)
closeShopBtn.TextColor3 = Color3.fromRGB(230, 240, 232)
closeShopBtn.Font = Enum.Font.GothamBold
closeShopBtn.TextSize = 17
closeShopBtn.Text = "✕"
closeShopBtn.Parent = shopHeader
addCorner(closeShopBtn, 9)

-- Вкладки: Перс | Топор | Пила | Бобры
local tabsRow = Instance.new("Frame")
tabsRow.Position = UDim2.fromOffset(10, 44)
tabsRow.Size = UDim2.new(1, -20, 0, 36)
tabsRow.BackgroundTransparency = 1
tabsRow.Parent = shopPanel

local tabsLayout = Instance.new("UIListLayout")
tabsLayout.FillDirection = Enum.FillDirection.Horizontal
tabsLayout.Padding = UDim.new(0, 6)
tabsLayout.Parent = tabsRow

local tabButtons: { [string]: TextButton } = {}
local tabDefs = {
	{ id = "axe",    label = "🪓 Топор" },
	{ id = "char",   label = "🧑 Перс" },
	{ id = "saw",    label = "⚙️ Пила" },
	{ id = "beaver", label = "🦫 Бобры" },
}

local rebuildShopCards: () -> ()

for _, td in ipairs(tabDefs) do
	local tb = Instance.new("TextButton")
	tb.Name = "Tab_" .. td.id
	tb.Size = UDim2.new(0.25, -5, 1, 0)
	tb.BackgroundColor3 = Color3.fromRGB(26, 38, 30)
	tb.TextColor3 = Color3.fromRGB(190, 212, 198)
	tb.Font = Enum.Font.GothamBold
	tb.TextSize = 13
	tb.Text = td.label
	tb.Parent = tabsRow
	addCorner(tb, 9)
	tabButtons[td.id] = tb
	tb.MouseButton1Click:Connect(function()
		activeTab = td.id :: any
		rebuildShopCards()
	end)
end

local shopScroll = Instance.new("ScrollingFrame")
shopScroll.Name = "ItemsList"
shopScroll.Position = UDim2.fromOffset(10, 86)
shopScroll.Size = UDim2.new(1, -20, 1, -94)
shopScroll.BackgroundTransparency = 1
shopScroll.BorderSizePixel = 0
shopScroll.ScrollBarThickness = 5
shopScroll.AutomaticCanvasSize = Enum.AutomaticSize.Y
shopScroll.CanvasSize = UDim2.new(0, 0, 0, 0)
shopScroll.Parent = shopPanel

local listLayout = Instance.new("UIListLayout")
listLayout.SortOrder = Enum.SortOrder.LayoutOrder
listLayout.Padding = UDim.new(0, 8)
listLayout.Parent = shopScroll

local cardRefs: { [string]: { frame: Frame, buyBtn: TextButton } } = {}

local function createCard(
	itemId: string,
	order: number,
	title: string,
	subtitle: string,
	cost: number?,
	currency: "sawdust" | "acorns",
	lockedText: string?
)
	local balance = if currency == "acorns" then state.acorns else state.sawdustBank
	local icon = if currency == "acorns" then "🌰" else "🪵"
	local isMaxed = cost == nil and lockedText == nil
	local isLocked = lockedText ~= nil
	local canAfford = (not isMaxed) and (not isLocked) and cost ~= nil and balance >= cost

	local card = Instance.new("Frame")
	card.Name = "Card_" .. itemId
	card.LayoutOrder = order
	card.Size = UDim2.new(1, -6, 0, 68)
	card.BackgroundColor3 = if canAfford then Color3.fromRGB(28, 46, 35) elseif isMaxed then Color3.fromRGB(26, 40, 44) else Color3.fromRGB(24, 30, 27)
	card.Parent = shopScroll
	addCorner(card, 12)
	addStroke(
		card,
		if canAfford then Color3.fromRGB(108, 206, 146) elseif isMaxed then Color3.fromRGB(112, 204, 224) else Color3.fromRGB(58, 66, 60),
		1.5
	)

	local titleLbl = Instance.new("TextLabel")
	titleLbl.Position = UDim2.fromOffset(12, 7)
	titleLbl.Size = UDim2.new(0.62, -12, 0, 24)
	titleLbl.BackgroundTransparency = 1
	titleLbl.Font = Enum.Font.GothamBold
	titleLbl.TextSize = 15
	titleLbl.TextXAlignment = Enum.TextXAlignment.Left
	titleLbl.TextColor3 = if canAfford or isMaxed then Color3.fromRGB(240, 248, 242) else Color3.fromRGB(160, 168, 162)
	titleLbl.Text = title
	titleLbl.Parent = card

	local subLbl = Instance.new("TextLabel")
	subLbl.Position = UDim2.fromOffset(12, 33)
	subLbl.Size = UDim2.new(0.62, -12, 0, 26)
	subLbl.BackgroundTransparency = 1
	subLbl.Font = Enum.Font.Gotham
	subLbl.TextSize = 12
	subLbl.TextWrapped = true
	subLbl.TextXAlignment = Enum.TextXAlignment.Left
	subLbl.TextColor3 = Color3.fromRGB(168, 192, 176)
	subLbl.Text = subtitle
	subLbl.Parent = card

	local buyBtn = Instance.new("TextButton")
	buyBtn.AnchorPoint = Vector2.new(1, 0.5)
	buyBtn.Position = UDim2.new(1, -10, 0.5, 0)
	buyBtn.Size = UDim2.fromOffset(122, 44)
	buyBtn.Font = Enum.Font.GothamBold
	buyBtn.TextSize = 13
	buyBtn.TextWrapped = true
	if isMaxed then
		buyBtn.BackgroundColor3 = Color3.fromRGB(48, 92, 104)
		buyBtn.TextColor3 = Color3.fromRGB(210, 244, 255)
		buyBtn.Text = "✨ МАКС"
	elseif isLocked then
		buyBtn.BackgroundColor3 = Color3.fromRGB(44, 50, 48)
		buyBtn.TextColor3 = Color3.fromRGB(146, 154, 150)
		buyBtn.Text = lockedText :: string
	elseif canAfford and cost then
		buyBtn.BackgroundColor3 = if currency == "acorns" then Color3.fromRGB(224, 162, 58) else Color3.fromRGB(72, 188, 114)
		buyBtn.TextColor3 = Color3.fromRGB(14, 22, 16)
		buyBtn.Text = string.format("Купить\n%s %s", Format.compact(cost), icon)
	elseif cost then
		local missing = math.max(0, cost - balance)
		buyBtn.BackgroundColor3 = Color3.fromRGB(52, 60, 54)
		buyBtn.TextColor3 = Color3.fromRGB(172, 180, 174)
		buyBtn.Text = string.format("%s %s\n(ещё %s)", Format.compact(cost), icon, Format.compact(missing))
	end
	buyBtn.Parent = card
	addCorner(buyBtn, 10)

	cardRefs[itemId] = { frame = card, buyBtn = buyBtn }

	buyBtn.MouseButton1Click:Connect(function()
		if not canAfford then
			Anim.shakeButton(buyBtn)
			return
		end
		BuyRequest:FireServer(itemId)
	end)
end

local function hasAnyAffordableUpgrade(): boolean
	local sb = state.sawdustBank
	local ac = state.acorns
	if not state.hasAxe and sb >= Config.axe.unlockCost then return true end
	if state.hasAxe then
		local c1 = Config.getNextCost(Config.axe.dmgCosts, state.axeDmgLv)
		local c2 = Config.getNextCost(Config.axe.spdCosts, state.axeSpdLv)
		if (c1 and sb >= c1) or (c2 and sb >= c2) then return true end
	end
	if not state.hasSaw and sb >= Config.saw.unlockCost then return true end
	if state.hasSaw then
		local c1 = Config.getNextCost(Config.saw.dmgCosts, state.sawDmgLv)
		local c2 = Config.getNextCost(Config.saw.heatCosts, state.sawHeatLv)
		local c3 = Config.getNextCost(Config.saw.coolCosts, state.sawCoolLv)
		if (c1 and sb >= c1) or (c2 and sb >= c2) or (c3 and sb >= c3) then return true end
	end
	local cc = Config.getNextCost(Config.char.carryCosts, state.carryLv)
	local cm = Config.getNextCost(Config.char.moveCosts, state.moveLv)
	local cy = Config.getNextCost(Config.char.yieldCosts, state.yieldLv)
	if (cc and sb >= cc) or (cm and sb >= cm) or (cy and sb >= cy) then return true end
	if state.beavers == 0 and ac >= Config.beaver.firstCost then return true end
	if state.beavers >= 1 then
		if state.beavers < Config.beaver.max and ac >= Config.beaver.secondCost then return true end
		local bs = Config.getNextCost(Config.beaver.spdCosts, state.beaverSpdLv)
		local by = Config.getNextCost(Config.beaver.yldCosts, state.beaverYldLv)
		if (bs and ac >= bs) or (by and ac >= by) then return true end
	end
	return false
end

rebuildShopCards = function()
	for id, tb in pairs(tabButtons) do
		local selected = (id == activeTab)
		tb.BackgroundColor3 = if selected then Color3.fromRGB(54, 142, 88) else Color3.fromRGB(26, 38, 30)
		tb.TextColor3 = if selected then Color3.fromRGB(255, 255, 255) else Color3.fromRGB(178, 200, 186)
	end

	for _, child in ipairs(shopScroll:GetChildren()) do
		if child:IsA("Frame") then
			child:Destroy()
		end
	end
	table.clear(cardRefs)

	if activeTab == "axe" then
		if not state.hasAxe then
			createCard("axe_unlock", 1, "🪓 Купить Топор", "Сменит голые руки · откроет прокачку и эволюцию!", Config.axe.unlockCost, "sawdust", nil)
		else
			local evoTitle = if state.axeEvolved then "✨ Рунный эльфийский топор!" else "🪓 Статус топора"
			local evoSub = if state.axeEvolved
				then "Эволюция открыта! Максимальная мощь топора."
				else string.format("Прокачай силу (%d/%d) и скорость (%d/%d) до макс. для эволюции!", state.axeDmgLv, Config.axe.maxDmgLv, state.axeSpdLv, Config.axe.maxSpdLv)
			createCard("axe_info", 0, evoTitle, evoSub, nil, "sawdust", if state.axeEvolved then nil else "Эволюция")

			local dCost = Config.getNextCost(Config.axe.dmgCosts, state.axeDmgLv)
			createCard(
				"axe_dmg",
				1,
				string.format("💪 Сила удара (%d/%d)", state.axeDmgLv, Config.axe.maxDmgLv),
				"Топор глубже вгрызается в толщу ствола",
				dCost,
				"sawdust",
				nil
			)
			local sCost = Config.getNextCost(Config.axe.spdCosts, state.axeSpdLv)
			createCard(
				"axe_spd",
				2,
				string.format("⚡ Скорость замаха (%d/%d)", state.axeSpdLv, Config.axe.maxSpdLv),
				string.format("Частота ударов: %.2f/с", Config.getAxeRate(true, state.axeSpdLv)),
				sCost,
				"sawdust",
				nil
			)
		end

	elseif activeTab == "char" then
		local cCost = Config.getNextCost(Config.char.carryCosts, state.carryLv)
		createCard(
			"carry",
			1,
			string.format("🎒 Вместимость (%d/%d)", state.carryLv, Config.char.maxCarryLv),
			string.format("Рюкзак опилок: %s (реже бегать к лавке)", Format.compact(Config.getCarryCapacity(state.carryLv))),
			cCost,
			"sawdust",
			nil
		)
		local mCost = Config.getNextCost(Config.char.moveCosts, state.moveLv)
		createCard(
			"move",
			2,
			string.format("👟 Скорость бега (%d/%d)", state.moveLv, Config.char.maxMoveLv),
			string.format("Бег %.1f студ/с — быстрее сдавать опилки", Config.getMoveSpeed(state.moveLv)),
			mCost,
			"sawdust",
			nil
		)
		local yCost = Config.getNextCost(Config.char.yieldCosts, state.yieldLv)
		createCard(
			"yield",
			3,
			string.format("🪵 Опилки за клик (%d/%d)", state.yieldLv, Config.char.maxYieldLv),
			string.format("Сейчас +%s опилок за удар", Format.compact(Config.getClickYield(state.yieldLv))),
			yCost,
			"sawdust",
			nil
		)

	elseif activeTab == "saw" then
		if not state.hasSaw then
			createCard(
				"saw_unlock",
				1,
				"⚙️ Купить Бензопилу",
				"Мощно пилит, но быстро перегревается — комбинируй с Топором!",
				Config.saw.unlockCost,
				"sawdust",
				nil
			)
		else
			local evoTitle = if state.sawEvolved then "🔥 Про-бензопила!" else "⚙️ Статус бензопилы"
			local evoSub = if state.sawEvolved
				then "Эволюция открыта! Максимальная мощь пиления."
				else "Докачай все 3 ветки до макс., чтобы открыть Про-бензопилу!"
			createCard("saw_info", 0, evoTitle, evoSub, nil, "sawdust", if state.sawEvolved then nil else "Эволюция")

			local dCost = Config.getNextCost(Config.saw.dmgCosts, state.sawDmgLv)
			createCard(
				"saw_dmg",
				1,
				string.format("🪚 Мощь цепи (%d/%d)", state.sawDmgLv, Config.saw.maxDmgLv),
				"Быстрее пропиливает плотную сердцевину",
				dCost,
				"sawdust",
				nil
			)
			local hCost = Config.getNextCost(Config.saw.heatCosts, state.sawHeatLv)
			local burstSec = 100 / Config.getSawHeatPerSec(state.sawHeatLv)
			createCard(
				"saw_heat",
				2,
				string.format("🛡️ Анти-перегрев (%d/%d)", state.sawHeatLv, Config.saw.maxHeatLv),
				string.format("Пилит ~%.1f сек до перегрева", burstSec),
				hCost,
				"sawdust",
				nil
			)
			local clCost = Config.getNextCost(Config.saw.coolCosts, state.sawCoolLv)
			local coolSec = 100 / Config.getSawCoolPerSec(state.sawCoolLv)
			createCard(
				"saw_cool",
				3,
				string.format("❄️ Охлаждение (%d/%d)", state.sawCoolLv, Config.saw.maxCoolLv),
				string.format("Полное остывание за ~%.1f сек", coolSec),
				clCost,
				"sawdust",
				nil
			)
		end

	elseif activeTab == "beaver" then
		if state.beavers == 0 then
			createCard(
				"beaver_1",
				1,
				"🦫 Нанять Бобра #1",
				"Пассивно грызёт ствол и носит опилки сразу в банк (за Жёлуди!)",
				Config.beaver.firstCost,
				"acorns",
				nil
			)
		else
			local sCost = Config.getNextCost(Config.beaver.spdCosts, state.beaverSpdLv)
			createCard(
				"beaver_spd",
				1,
				string.format("⚡ Скорость грызни (%d/%d)", state.beaverSpdLv, Config.beaver.maxSpdLv),
				string.format("%.2f укусов/с · быстрее выгрызает выемки", Config.getBeaverRate(state.beaverSpdLv)),
				sCost,
				"acorns",
				nil
			)
			local yCost = Config.getNextCost(Config.beaver.yldCosts, state.beaverYldLv)
			createCard(
				"beaver_yld",
				2,
				string.format("🪵 Принос опилок (%d/%d)", state.beaverYldLv, Config.beaver.maxYldLv),
				string.format("+%s опилок/укус сразу в банк (минуя рюкзак)", Format.compact(Config.getBeaverYield(state.beaverYldLv))),
				yCost,
				"acorns",
				nil
			)
			if state.beavers < Config.beaver.max then
				createCard(
					"beaver_2",
					3,
					"🦫🦫 Второй Бобёр (2/2)",
					"Дорогая веха: ×2 к пассивному грызению и опилкам!",
					Config.beaver.secondCost,
					"acorns",
					nil
				)
			else
				createCard("beaver_2", 3, "🦫🦫 Два Бобра (2/2)", "Оба бобра в деле!", nil, "acorns", nil)
			end
		end
	end

	shopDot.Visible = hasAnyAffordableUpgrade() and not shopOpen
end

local function setShopOpen(open: boolean)
	shopOpen = open
	if open then
		shopPanel.Visible = true
		shopDot.Visible = false
		rebuildShopCards()
		Anim.to(shopPanel, { Position = UDim2.new(0.5, 0, 1, -12) }, 0.25, Enum.EasingStyle.Back, Enum.EasingDirection.Out):Play()
	else
		local tw = Anim.to(shopPanel, { Position = UDim2.new(0.5, 0, 1.6, 0) }, 0.2, Enum.EasingStyle.Quad, Enum.EasingDirection.In)
		tw:Play()
		tw.Completed:Once(function()
			if not shopOpen then
				shopPanel.Visible = false
			end
		end)
		rebuildShopCards()
	end
end

shopBtn.MouseButton1Click:Connect(function()
	setShopOpen(not shopOpen)
end)
closeShopBtn.MouseButton1Click:Connect(function()
	setShopOpen(false)
end)

-- 5. РЕПЛИКИ ГНОМА
local gnomeBanner = Instance.new("TextLabel")
gnomeBanner.Name = "GnomeSubtitle"
gnomeBanner.AnchorPoint = Vector2.new(0.5, 1)
gnomeBanner.Position = UDim2.new(0.5, 0, 1, -110)
gnomeBanner.Size = UDim2.new(0.86, 0, 0, 44)
gnomeBanner.BackgroundColor3 = Color3.fromRGB(22, 20, 32)
gnomeBanner.BackgroundTransparency = 0.14
gnomeBanner.TextColor3 = Color3.fromRGB(238, 228, 255)
gnomeBanner.Font = Enum.Font.GothamMedium
gnomeBanner.TextSize = 15
gnomeBanner.TextWrapped = true
gnomeBanner.Visible = false
gnomeBanner.Parent = screenGui
addCorner(gnomeBanner, 12)
addStroke(gnomeBanner, Color3.fromRGB(132, 114, 186), 1.5)

local gnomeMaxConstraint = Instance.new("UISizeConstraint")
gnomeMaxConstraint.MaxSize = Vector2.new(500, 50)
gnomeMaxConstraint.Parent = gnomeBanner

local gnomeHideToken = 0

local function showGnomeSpeech(text: string)
	gnomeHideToken += 1
	local myToken = gnomeHideToken
	gnomeBanner.Text = "🧙 «" .. text .. "»"
	gnomeBanner.Visible = true

	local hero = Workspace:FindFirstChild("Hero")
	local gnome = hero and (hero:FindFirstChild("GnomeNPC") or hero:FindFirstChild("wizard_sit") or hero:FindFirstChild("wizard_stand"))
	if gnome then
		local adornee = gnome:FindFirstChild("wizard_head", true) or gnome:FindFirstChildWhichIsA("BasePart", true)
		if adornee and adornee:IsA("BasePart") then
			local existing = adornee:FindFirstChild("GnomeBubble") :: BillboardGui?
			if not existing then
				existing = Instance.new("BillboardGui")
				existing.Name = "GnomeBubble"
				existing.Size = UDim2.fromOffset(220, 56)
				existing.StudsOffset = Vector3.new(0, 3.2, 0)
				existing.AlwaysOnTop = true
				existing.MaxDistance = 95
				existing.Parent = adornee

				local bg = Instance.new("TextLabel")
				bg.Name = "Text"
				bg.Size = UDim2.fromScale(1, 1)
				bg.BackgroundColor3 = Color3.fromRGB(24, 22, 34)
				bg.BackgroundTransparency = 0.1
				bg.TextColor3 = Color3.fromRGB(248, 242, 255)
				bg.Font = Enum.Font.GothamBold
				bg.TextScaled = true
				bg.TextWrapped = true
				bg.Parent = existing
				addCorner(bg, 10)
			end
			local txt = existing:FindFirstChild("Text") :: TextLabel?
			if txt then txt.Text = text end
			existing.Enabled = true
			task.delay(4.8, function()
				if gnomeHideToken == myToken and existing and existing.Parent then
					existing.Enabled = false
				end
			end)
		end
	end

	task.delay(4.8, function()
		if gnomeHideToken == myToken then
			gnomeBanner.Visible = false
		end
	end)
end

-- 6. ФИНАЛЬНЫЙ ЭКРАН ТИТРОВ
local finaleOverlay = Instance.new("Frame")
finaleOverlay.Name = "FinaleOverlay"
finaleOverlay.Size = UDim2.fromScale(1, 1)
finaleOverlay.BackgroundColor3 = Color3.fromRGB(8, 12, 10)
finaleOverlay.BackgroundTransparency = 1
finaleOverlay.Visible = false
finaleOverlay.ZIndex = 20
finaleOverlay.Parent = screenGui

local finaleCard = Instance.new("Frame")
finaleCard.AnchorPoint = Vector2.new(0.5, 0.5)
finaleCard.Position = UDim2.fromScale(0.5, 0.5)
finaleCard.Size = UDim2.new(0.86, 0, 0, 260)
finaleCard.BackgroundColor3 = Color3.fromRGB(20, 32, 24)
finaleCard.Visible = false
finaleCard.ZIndex = 21
finaleCard.Parent = finaleOverlay
addCorner(finaleCard, 18)
addStroke(finaleCard, Color3.fromRGB(127, 214, 160), 2)

local fConstraint = Instance.new("UISizeConstraint")
fConstraint.MaxSize = Vector2.new(440, 280)
fConstraint.Parent = finaleCard

local finaleTitle = Instance.new("TextLabel")
finaleTitle.Position = UDim2.fromOffset(16, 22)
finaleTitle.Size = UDim2.new(1, -32, 0, 44)
finaleTitle.BackgroundTransparency = 1
finaleTitle.Font = Enum.Font.GothamBlack
finaleTitle.TextSize = 26
finaleTitle.TextColor3 = Color3.fromRGB(168, 242, 192)
finaleTitle.Text = "🌲 Дерево срублено!"
finaleTitle.ZIndex = 22
finaleTitle.Parent = finaleCard

local finaleSub = Instance.new("TextLabel")
finaleSub.Position = UDim2.fromOffset(16, 76)
finaleSub.Size = UDim2.new(1, -32, 0, 82)
finaleSub.BackgroundTransparency = 1
finaleSub.Font = Enum.Font.Gotham
finaleSub.TextSize = 16
finaleSub.TextWrapped = true
finaleSub.TextColor3 = Color3.fromRGB(218, 232, 222)
finaleSub.Text = "Вот теперь ты настоящий лесоруб.\nСпасибо, что играл в «Гигантское дерево»!"
finaleSub.ZIndex = 22
finaleSub.Parent = finaleCard

local restartBtn = Instance.new("TextButton")
restartBtn.AnchorPoint = Vector2.new(0.5, 1)
restartBtn.Position = UDim2.new(0.5, 0, 1, -22)
restartBtn.Size = UDim2.fromOffset(220, 52)
restartBtn.BackgroundColor3 = Color3.fromRGB(78, 198, 122)
restartBtn.TextColor3 = Color3.fromRGB(14, 24, 18)
restartBtn.Font = Enum.Font.GothamBlack
restartBtn.TextSize = 18
restartBtn.Text = "🔄 Начать заново"
restartBtn.ZIndex = 22
restartBtn.Parent = finaleCard
addCorner(restartBtn, 14)

restartBtn.MouseButton1Click:Connect(function()
	finaleCard.Visible = false
	finaleOverlay.Visible = false
	RestartRequest:FireServer()
end)

local function updateHeatBar()
	heatFrame.Visible = state.hasSaw and not state.finished
	if not heatFrame.Visible then
		return
	end
	local pct = math.clamp(state.heat, 0, 100) / 100
	heatFill.Size = UDim2.new(pct, 0, 1, 0)
	if state.overheated then
		heatFill.BackgroundColor3 = Color3.fromRGB(235, 62, 56)
		heatText.Text = string.format("💥 ПЕРЕГРЕВ! Остывает %d%%", math.floor(state.heat + 0.5))
	elseif state.heat > 70 then
		heatFill.BackgroundColor3 = Color3.fromRGB(248, 114, 52)
		heatText.Text = string.format("🔥 Горячо! %d%%", math.floor(state.heat + 0.5))
	else
		heatFill.BackgroundColor3 = Color3.fromRGB(245, 178, 66)
		heatText.Text = string.format("🔥 Нагрев %d%%", math.floor(state.heat + 0.5))
	end
end

local function updateTopHud()
	bagLabel.Text = string.format("🎒 %s / %s", Format.compact(state.sawdustBag), Format.compact(state.sawdustCap))
	acornLabel.Text = "🌰 " .. Format.compact(state.acorns)

	local isFull = state.sawdustBag >= state.sawdustCap
	fullHint.Visible = isFull and not state.finished
	bagLabel.TextColor3 = if isFull then Color3.fromRGB(255, 226, 90) else Color3.fromRGB(232, 240, 232)

	-- Кнопки переключения активного инструмента
	local axeLabel = ToolInfo.getLabel(
		if state.hasAxe then "axe" else "hands",
		state.hasAxe, state.axeDmgLv, state.axeSpdLv,
		false, 0, 0, 0
	)
	btnAxeSlot.Text = axeLabel
	local axeActive = (state.activeTool ~= "chainsaw")
	btnAxeSlot.BackgroundColor3 = if axeActive then Color3.fromRGB(54, 146, 92) else Color3.fromRGB(26, 40, 32)

	btnSawSlot.Visible = state.hasSaw
	if state.hasSaw then
		btnSawSlot.Text = ToolInfo.getLabel(
			"chainsaw",
			state.hasAxe, state.axeDmgLv, state.axeSpdLv,
			true, state.sawDmgLv, state.sawHeatLv, state.sawCoolLv
		)
		local sawActive = (state.activeTool == "chainsaw")
		btnSawSlot.BackgroundColor3 = if state.overheated
			then Color3.fromRGB(142, 42, 40)
			elseif sawActive then Color3.fromRGB(214, 114, 48)
			else Color3.fromRGB(34, 34, 36)
	end

	updateHeatBar()
end

RunService.RenderStepped:Connect(function(dt)
	local diff = state.sawdustBank - displayedBank
	if math.abs(diff) > 0.5 then
		displayedBank += diff * math.min(1, dt * 10)
	else
		displayedBank = state.sawdustBank
	end
	bankLabel.Text = "🪵 " .. Format.compact(math.floor(displayedBank + 0.5))

	if state.sawdustBag >= state.sawdustCap and not state.finished then
		local pulse = 0.5 + 0.5 * math.sin(os.clock() * 6.5)
		bagLabel.BackgroundColor3 = Color3.fromRGB(math.floor(70 + 60 * pulse), math.floor(62 + 44 * pulse), 24)
	else
		bagLabel.BackgroundColor3 = Color3.fromRGB(26, 40, 32)
	end
end)

StateUpdate.OnClientEvent:Connect(function(payload: any)
	if type(payload) ~= "table" then
		return
	end
	local oldBank = state.sawdustBank
	for k, v in pairs(payload) do
		(state :: any)[k] = v
	end

	if state.sawdustBank > oldBank then
		bankLabel.TextColor3 = Color3.fromRGB(255, 248, 175)
		Anim.to(bankLabel, { TextColor3 = Color3.fromRGB(255, 220, 105) }, 0.3):Play()
	end

	updateTopHud()
	rebuildShopCards()

	if state.finished and not finaleOverlay.Visible then
		setShopOpen(false)
		finaleOverlay.Visible = true
		finaleOverlay.BackgroundTransparency = 0.15
		finaleCard.Visible = true
	end
end)

FeedbackRemote.OnClientEvent:Connect(function(kind: string, data: any)
	if kind == "heat_update" and type(data) == "table" then
		if data.heat ~= nil then state.heat = tonumber(data.heat) or 0 end
		if data.overheated ~= nil then state.overheated = data.overheated == true end
		updateTopHud()
	elseif kind == "saw_overheat" then
		state.heat = 100
		state.overheated = true
		updateTopHud()
		Anim.shakeButton(btnSawSlot)
	elseif kind == "saw_overheated_block" then
		Anim.shakeButton(btnSawSlot)
	elseif kind == "saw_cooled" then
		state.heat = 0
		state.overheated = false
		updateTopHud()
	elseif kind == "bought" and type(data) == "table" then
		local ref = cardRefs[tostring(data.item)]
		if ref and ref.frame.Parent then
			Anim.flashGreen(ref.frame)
		end
	elseif kind == "buy_failed" and type(data) == "table" then
		local ref = cardRefs[tostring(data.item)]
		if ref and ref.buyBtn.Parent then
			Anim.shakeButton(ref.buyBtn)
		end
	elseif kind == "gnome" and type(data) == "table" and type(data.text) == "string" then
		showGnomeSpeech(data.text)
	elseif kind == "fell" then
		setShopOpen(false)
		finaleOverlay.Visible = true
		finaleOverlay.BackgroundTransparency = 1
		finaleCard.Visible = false
		task.delay(2.0, function()
			Anim.to(finaleOverlay, { BackgroundTransparency = 0.55 }, 1.0):Play()
		end)
		task.delay(3.4, function()
			Anim.to(finaleOverlay, { BackgroundTransparency = 0.12 }, 1.2):Play()
			local bonusText = if type(data) == "table" and (data.bonusSawdust or 0) > 0
				then string.format("\nСдано опилок из рюкзака: +%s 🪵!", Format.compact(data.bonusSawdust))
				else ""
			finaleSub.Text = "Вот теперь ты настоящий лесоруб." .. bonusText .. "\nСпасибо, что играл в «Гигантское дерево»!"
			finaleCard.Visible = true
		end)
	elseif kind == "restarted" then
		finaleCard.Visible = false
		finaleOverlay.Visible = false
	end
end)

updateTopHud()
rebuildShopCards()
