--!strict
--[[
	HudClient.client.lua — Минималистичный мобильный HUD, магазин, реплики гнома и титры финала.
	Дизайн по oschuschenie-igry.md:
	  • Верхняя полоса: Монеты (плавная прокрутка + прыжок), Древесина/инвентарь (жёлтый пульс
	    при заполнении), текущий топор (крупный текст). Полосы прочности дерева НЕТ!
	  • Кнопка «🛒 Магазин» в правом нижнем углу — не перекрывает дерево.
	  • Магазин занимает нижнюю половину экрана: ТОПОРЫ строго ВЫШЕ бобров (+ подсказка
	    «Сначала топор», если хватает на оба). Купленные товары скрываются, недоступные — серые.
	  • Короткие пузыри реплик над головой гнома.
	  • Финальный экран титров с кнопкой «Начать заново».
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
local SellRequest = Remotes:WaitForChild("SellRequest") :: RemoteEvent
local RestartRequest = Remotes:WaitForChild("RestartRequest") :: RemoteEvent
local FeedbackRemote = Remotes:WaitForChild("Feedback") :: RemoteEvent

local player = Players.LocalPlayer
local playerGui = player:WaitForChild("PlayerGui")

-- Текущее состояние HUD
local state = {
	money = 0,
	wood = 0,
	invCap = Config.invBase,
	toolIndex = 0,
	stage = 1,
	beavers = 0,
	hasCart = false,
	speedLvl = 0,
	invLvl = 0,
	totalFelled = 0,
	finished = false,
}

local displayedMoney = 0
local shopOpen = false

-- Вспомогательные конструкторы UI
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

-- 1. ВЕРХНЯЯ ПОЛОСА HUD (монеты | древесина | текущий топор)
local topBar = Instance.new("Frame")
topBar.Name = "TopBar"
topBar.AnchorPoint = Vector2.new(0.5, 0)
topBar.Position = UDim2.new(0.5, 0, 0, 10)
topBar.Size = UDim2.new(0.94, 0, 0, 52)
topBar.BackgroundColor3 = Color3.fromRGB(18, 28, 22)
topBar.BackgroundTransparency = 0.14
topBar.Parent = screenGui
addCorner(topBar, 14)
addStroke(topBar, Color3.fromRGB(64, 110, 82), 1.5)

local topConstraint = Instance.new("UISizeConstraint")
topConstraint.MaxSize = Vector2.new(680, 56)
topConstraint.Parent = topBar

local topLayout = Instance.new("UIListLayout")
topLayout.FillDirection = Enum.FillDirection.Horizontal
topLayout.HorizontalAlignment = Enum.HorizontalAlignment.Center
topLayout.VerticalAlignment = Enum.VerticalAlignment.Center
topLayout.Padding = UDim.new(0, 8)
topLayout.Parent = topBar

local function makeTopPill(name: string, widthScale: number, textColor: Color3): TextLabel
	local lbl = Instance.new("TextLabel")
	lbl.Name = name
	lbl.Size = UDim2.new(widthScale, -8, 0.82, 0)
	lbl.BackgroundColor3 = Color3.fromRGB(26, 40, 32)
	lbl.BackgroundTransparency = 0.25
	lbl.Font = Enum.Font.GothamBold
	lbl.TextColor3 = textColor
	lbl.TextScaled = true
	lbl.Text = "..."
	lbl.Parent = topBar
	addCorner(lbl, 10)

	local pad = Instance.new("UIPadding")
	pad.PaddingLeft = UDim.new(0, 8)
	pad.PaddingRight = UDim.new(0, 8)
	pad.PaddingTop = UDim.new(0, 4)
	pad.PaddingBottom = UDim.new(0, 4)
	pad.Parent = lbl
	return lbl
end

local moneyLabel = makeTopPill("Money", 0.31, Color3.fromRGB(255, 220, 105))
local woodLabel = makeTopPill("Wood", 0.34, Color3.fromRGB(232, 240, 232))
local toolLabel = makeTopPill("Tool", 0.35, Color3.fromRGB(165, 232, 190))

-- Подсказка «К торговцу!» когда инвентарь заполнен (исчезает после покупки тележки)
local fullHint = Instance.new("TextButton")
fullHint.Name = "FullInventoryHint"
fullHint.AnchorPoint = Vector2.new(0.5, 0)
fullHint.Position = UDim2.new(0.5, 0, 0, 68)
fullHint.Size = UDim2.fromOffset(230, 34)
fullHint.BackgroundColor3 = Color3.fromRGB(228, 178, 52)
fullHint.TextColor3 = Color3.fromRGB(24, 20, 12)
fullHint.Font = Enum.Font.GothamBold
fullHint.TextSize = 15
fullHint.Text = "🪵 Полон! Подойди к торговцу"
fullHint.Visible = false
fullHint.Parent = screenGui
addCorner(fullHint, 10)

fullHint.MouseButton1Click:Connect(function()
	SellRequest:FireServer()
end)

-- 2. КНОПКА МАГАЗИНА (правый нижний угол, не перекрывает дерево)
local shopBtn = Instance.new("TextButton")
shopBtn.Name = "ShopButton"
shopBtn.AnchorPoint = Vector2.new(1, 1)
shopBtn.Position = UDim2.new(1, -16, 1, -18)
shopBtn.Size = UDim2.fromOffset(154, 52)
shopBtn.BackgroundColor3 = Color3.fromRGB(48, 148, 88)
shopBtn.TextColor3 = Color3.fromRGB(255, 255, 255)
shopBtn.Font = Enum.Font.GothamBlack
shopBtn.TextSize = 18
shopBtn.Text = "🛒 Магазин"
shopBtn.Parent = screenGui
addCorner(shopBtn, 14)
addStroke(shopBtn, Color3.fromRGB(142, 236, 176), 2)

-- Индикатор доступной покупки (зелёная точка на кнопке магазина)
local shopDot = Instance.new("Frame")
shopDot.Name = "ReadyDot"
shopDot.AnchorPoint = Vector2.new(1, 0)
shopDot.Position = UDim2.new(1, -6, 0, 6)
shopDot.Size = UDim2.fromOffset(12, 12)
shopDot.BackgroundColor3 = Color3.fromRGB(255, 224, 72)
shopDot.Visible = false
shopDot.Parent = shopBtn
addCorner(shopDot, 6)

-- 3. ПАНЕЛЬ МАГАЗИНА (нижняя половина экрана, выезжает снизу вверх)
local shopPanel = Instance.new("Frame")
shopPanel.Name = "ShopPanel"
shopPanel.AnchorPoint = Vector2.new(0.5, 1)
shopPanel.Position = UDim2.new(0.5, 0, 1.6, 0) -- Спрятана под экраном
shopPanel.Size = UDim2.new(0.95, 0, 0.50, 0)
shopPanel.BackgroundColor3 = Color3.fromRGB(17, 25, 20)
shopPanel.BackgroundTransparency = 0.05
shopPanel.Visible = false
shopPanel.Parent = screenGui
addCorner(shopPanel, 18)
addStroke(shopPanel, Color3.fromRGB(86, 162, 114), 2)

local shopMaxConstraint = Instance.new("UISizeConstraint")
shopMaxConstraint.MaxSize = Vector2.new(640, 420)
shopMaxConstraint.Parent = shopPanel

local shopHeader = Instance.new("Frame")
shopHeader.Size = UDim2.new(1, 0, 0, 44)
shopHeader.BackgroundTransparency = 1
shopHeader.Parent = shopPanel

local shopTitle = Instance.new("TextLabel")
shopTitle.Position = UDim2.fromOffset(16, 0)
shopTitle.Size = UDim2.new(0.7, 0, 1, 0)
shopTitle.BackgroundTransparency = 1
shopTitle.Font = Enum.Font.GothamBlack
shopTitle.TextSize = 19
shopTitle.TextXAlignment = Enum.TextXAlignment.Left
shopTitle.TextColor3 = Color3.fromRGB(214, 244, 224)
shopTitle.Text = "🛒 Магазин лесоруба"
shopTitle.Parent = shopHeader

local closeShopBtn = Instance.new("TextButton")
closeShopBtn.AnchorPoint = Vector2.new(1, 0.5)
closeShopBtn.Position = UDim2.new(1, -12, 0.5, 0)
closeShopBtn.Size = UDim2.fromOffset(34, 34)
closeShopBtn.BackgroundColor3 = Color3.fromRGB(40, 56, 46)
closeShopBtn.TextColor3 = Color3.fromRGB(230, 240, 232)
closeShopBtn.Font = Enum.Font.GothamBold
closeShopBtn.TextSize = 18
closeShopBtn.Text = "✕"
closeShopBtn.Parent = shopHeader
addCorner(closeShopBtn, 9)

local shopScroll = Instance.new("ScrollingFrame")
shopScroll.Name = "ItemsList"
shopScroll.Position = UDim2.fromOffset(10, 46)
shopScroll.Size = UDim2.new(1, -20, 1, -54)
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

local function createShopCard(
	itemId: string,
	order: number,
	title: string,
	subtitle: string,
	price: number,
	canAfford: boolean,
	highlightHint: string?
)
	local card = Instance.new("Frame")
	card.Name = "Card_" .. itemId
	card.LayoutOrder = order
	card.Size = UDim2.new(1, -6, 0, 68)
	card.BackgroundColor3 = if canAfford then Color3.fromRGB(28, 44, 34) else Color3.fromRGB(26, 31, 28)
	card.Parent = shopScroll
	addCorner(card, 12)
	addStroke(
		card,
		if canAfford then Color3.fromRGB(108, 206, 146) else Color3.fromRGB(58, 66, 60),
		1.5
	)

	local titleLbl = Instance.new("TextLabel")
	titleLbl.Position = UDim2.fromOffset(12, 8)
	titleLbl.Size = UDim2.new(0.62, -12, 0, 24)
	titleLbl.BackgroundTransparency = 1
	titleLbl.Font = Enum.Font.GothamBold
	titleLbl.TextSize = 16
	titleLbl.TextXAlignment = Enum.TextXAlignment.Left
	titleLbl.TextColor3 = if canAfford then Color3.fromRGB(238, 248, 240) else Color3.fromRGB(152, 160, 154)
	titleLbl.Text = title
	titleLbl.Parent = card

	local subLbl = Instance.new("TextLabel")
	subLbl.Position = UDim2.fromOffset(12, 34)
	subLbl.Size = UDim2.new(0.62, -12, 0, 24)
	subLbl.BackgroundTransparency = 1
	subLbl.Font = Enum.Font.Gotham
	subLbl.TextSize = 13
	subLbl.TextXAlignment = Enum.TextXAlignment.Left
	subLbl.TextColor3 = if highlightHint then Color3.fromRGB(255, 214, 96) else Color3.fromRGB(162, 186, 170)
	subLbl.Text = if highlightHint then (subtitle .. " · " .. highlightHint) else subtitle
	subLbl.Parent = card

	local buyBtn = Instance.new("TextButton")
	buyBtn.AnchorPoint = Vector2.new(1, 0.5)
	buyBtn.Position = UDim2.new(1, -10, 0.5, 0)
	buyBtn.Size = UDim2.fromOffset(124, 44)
	buyBtn.BackgroundColor3 = if canAfford then Color3.fromRGB(72, 188, 114) else Color3.fromRGB(54, 62, 56)
	buyBtn.TextColor3 = if canAfford then Color3.fromRGB(14, 24, 18) else Color3.fromRGB(164, 172, 166)
	buyBtn.Font = Enum.Font.GothamBold
	buyBtn.TextSize = 14
	buyBtn.TextWrapped = true
	if canAfford then
		buyBtn.Text = string.format("Купить\n%s 🪙", Format.compact(price))
	else
		local missing = math.max(0, price - state.money)
		buyBtn.Text = string.format("%s 🪙\n(ещё %s)", Format.compact(price), Format.compact(missing))
	end
	buyBtn.Parent = card
	addCorner(buyBtn, 10)

	cardRefs[itemId] = { frame = card, buyBtn = buyBtn }

	buyBtn.MouseButton1Click:Connect(function()
		if not canAfford then
			Anim.shakeButton(buyBtn)
			return
		end
		-- Лёгкое нажатие кнопки (масштаб / цвет) и отправка только id на сервер
		BuyRequest:FireServer(itemId)
	end)
end

-- Перестраивает список карточек магазина строго по приоритету:
-- 1) Следующий топор (ВЫШЕ бобров!), 2) Тележка, 3) Бобры, 4) Скорость, 5) Инвентарь
local function rebuildShopCards()
	for _, child in ipairs(shopScroll:GetChildren()) do
		if child:IsA("Frame") then
			child:Destroy()
		end
	end
	table.clear(cardRefs)

	local anyAffordable = false
	local nextTool = Config.tools[state.toolIndex + 1]
	local canAffordTool = nextTool ~= nil and state.money >= nextTool.price

	-- 1. Инструмент (строго выше бобров — защита от ошибки баланса!)
	if nextTool then
		local curDmg = Config.getToolDamage(state.toolIndex)
		local info = ToolInfo.get(state.toolIndex + 1)
		local sub = string.format("%d дров/удар (было %d)", nextTool.dmg, curDmg)
		if canAffordTool then
			anyAffordable = true
		end
		createShopCard("tool", 1, info.badge .. " " .. nextTool.name, sub, nextTool.price, canAffordTool, nil)
	end

	-- 2. Тележка (автопродажа) — исчезает после покупки
	if not state.hasCart then
		local afford = state.money >= Config.cart.price
		if afford then
			anyAffordable = true
		end
		createShopCard("cart", 2, "🛒 Тележка", "Автопродажа дров сразу в монеты", Config.cart.price, afford, nil)
	end

	-- 3. Бобры (ниже топоров + подсказка «сначала топор», если хватает на оба)
	if state.beavers < Config.beaver.max then
		local bPrice = Config.getBeaverPrice(state.beavers)
		local afford = state.money >= bPrice
		if afford then
			anyAffordable = true
		end
		local hint = if (afford and canAffordTool) then "💡 Сначала топор!" else nil
		local title = string.format("🦫 Бобёр (%d/%d)", state.beavers + 1, Config.beaver.max)
		createShopCard("beaver", 3, title, "+0.25% прочности ствола/с (автопродажа)", bPrice, afford, hint)
	end

	-- 4. Скорость рук
	if state.speedLvl < Config.speed.max then
		local sPrice = Config.getSpeedPrice(state.speedLvl)
		local afford = state.money >= sPrice
		if afford then
			anyAffordable = true
		end
		local title = string.format("⚡ Скорость рук (ур. %d/%d)", state.speedLvl + 1, Config.speed.max)
		createShopCard("speed", 4, title, "+6% к частоте ударов", sPrice, afford, nil)
	end

	-- 5. Инвентарь (скрываем, если уже куплена тележка — не тратим место!)
	if not state.hasCart and state.invLvl < Config.inv.max then
		local iPrice = Config.getInvPrice(state.invLvl)
		local afford = state.money >= iPrice
		if afford then
			anyAffordable = true
		end
		local title = string.format("🎒 Инвентарь (ур. %d/%d)", state.invLvl + 1, Config.inv.max)
		createShopCard("inv", 5, title, "+25 к вместимости дров", iPrice, afford, nil)
	end

	shopDot.Visible = anyAffordable and not shopOpen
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

-- 4. ПУЗЫРЬ РЕПЛИКИ ГНОМА (над головой гнома в 3D + аккуратный дубль внизу экрана, если гном вне кадра)
local gnomeBanner = Instance.new("TextLabel")
gnomeBanner.Name = "GnomeSubtitle"
gnomeBanner.AnchorPoint = Vector2.new(0.5, 1)
gnomeBanner.Position = UDim2.new(0.5, 0, 1, -82)
gnomeBanner.Size = UDim2.new(0.84, 0, 0, 42)
gnomeBanner.BackgroundColor3 = Color3.fromRGB(22, 20, 32)
gnomeBanner.BackgroundTransparency = 0.15
gnomeBanner.TextColor3 = Color3.fromRGB(238, 228, 255)
gnomeBanner.Font = Enum.Font.GothamMedium
gnomeBanner.TextSize = 16
gnomeBanner.TextWrapped = true
gnomeBanner.Visible = false
gnomeBanner.Parent = screenGui
addCorner(gnomeBanner, 12)
addStroke(gnomeBanner, Color3.fromRGB(132, 114, 186), 1.5)

local gnomeMaxConstraint = Instance.new("UISizeConstraint")
gnomeMaxConstraint.MaxSize = Vector2.new(500, 48)
gnomeMaxConstraint.Parent = gnomeBanner

local gnomeHideToken = 0

local function showGnomeSpeech(text: string)
	gnomeHideToken += 1
	local myToken = gnomeHideToken

	-- Показываем аккуратную строку внизу экрана (всегда читаемо на телефоне)
	gnomeBanner.Text = "🧙 «" .. text .. "»"
	gnomeBanner.Visible = true

	-- Плюс 3D-пузырь прямо над головой гнома в мире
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
				local pad = Instance.new("UIPadding")
				pad.PaddingLeft = UDim.new(0, 8)
				pad.PaddingRight = UDim.new(0, 8)
				pad.Parent = bg
			end
			local txt = existing:FindFirstChild("Text") :: TextLabel?
			if txt then
				txt.Text = text
			end
			existing.Enabled = true
			task.delay(4.5, function()
				if gnomeHideToken == myToken and existing and existing.Parent then
					existing.Enabled = false
				end
			end)
		end
	end

	task.delay(4.5, function()
		if gnomeHideToken == myToken then
			gnomeBanner.Visible = false
		end
	end)
end

-- 5. ЭКРАН ФИНАЛА И ТИТРОВ (затемнение + «Дерево срублено!» + кнопка «Начать заново»)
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

-- Обновление верхней панели HUD
local function updateTopHud()
	toolLabel.Text = ToolInfo.getLabel(state.toolIndex)

	if state.hasCart then
		woodLabel.Text = "🛒 Автопродажа"
		woodLabel.TextColor3 = Color3.fromRGB(154, 236, 180)
		fullHint.Visible = false
	else
		woodLabel.Text = string.format("🪵 %s / %s", Format.compact(state.wood), Format.compact(state.invCap))
		local isFull = state.wood >= state.invCap
		fullHint.Visible = isFull and not state.finished
		woodLabel.TextColor3 = if isFull then Color3.fromRGB(255, 226, 90) else Color3.fromRGB(232, 240, 232)
	end
end

-- Плавная прокрутка счётчика монет + лёгкий пульс инвентаря при заполнении
RunService.RenderStepped:Connect(function(dt)
	local diff = state.money - displayedMoney
	if math.abs(diff) > 0.5 then
		displayedMoney += diff * math.min(1, dt * 10)
	else
		displayedMoney = state.money
	end
	moneyLabel.Text = "💰 " .. Format.compact(math.floor(displayedMoney + 0.5))

	-- Пульсация жёлтым, если инвентарь заполнен
	if not state.hasCart and state.wood >= state.invCap and not state.finished then
		local pulse = 0.5 + 0.5 * math.sin(os.clock() * 6.5)
		woodLabel.BackgroundColor3 = Color3.fromRGB(
			math.floor(70 + 60 * pulse),
			math.floor(62 + 44 * pulse),
			24
		)
	else
		woodLabel.BackgroundColor3 = Color3.fromRGB(26, 40, 32)
	end
end)

-- Приём обновлений состояния с сервера
StateUpdate.OnClientEvent:Connect(function(payload: any)
	if type(payload) ~= "table" then
		return
	end
	local oldMoney = state.money
	for k, v in pairs(payload) do
		(state :: any)[k] = v
	end

	-- Короткий «прыжок» цифры при получении монет
	if state.money > oldMoney then
		moneyLabel.TextColor3 = Color3.fromRGB(255, 248, 175)
		Anim.to(moneyLabel, { TextColor3 = Color3.fromRGB(255, 220, 105) }, 0.3):Play()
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

-- Реакции UI на события Feedback (покупка, отказ, реплика гнома, финал)
FeedbackRemote.OnClientEvent:Connect(function(kind: string, data: any)
	if kind == "bought" and type(data) == "table" then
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
		-- Затемнение 40% в момент падения, затем 100% на титрах
		task.delay(2.0, function()
			Anim.to(finaleOverlay, { BackgroundTransparency = 0.55 }, 1.0):Play()
		end)
		task.delay(3.2, function()
			Anim.to(finaleOverlay, { BackgroundTransparency = 0.12 }, 1.2):Play()
			local coinsText = if type(data) == "table" and (data.bonusCoins or 0) > 0
				then string.format("\nПродано дров на +%s 🪙!", Format.compact(data.bonusCoins))
				else ""
			finaleSub.Text = "Вот теперь ты настоящий лесоруб." .. coinsText .. "\nСпасибо, что играл в «Гигантское дерево»!"
			finaleCard.Visible = true
		end)
	elseif kind == "restarted" then
		finaleCard.Visible = false
		finaleOverlay.Visible = false
	end
end)

updateTopHud()
rebuildShopCards()
