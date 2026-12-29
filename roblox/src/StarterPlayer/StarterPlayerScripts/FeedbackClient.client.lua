--!strict
--[[
	FeedbackClient.client.lua — 90% удовольствия кликера: сочный отклик на каждый удар!
	По спецификации oschuschenie-igry.md и animacii.md:
	  • Щепки (3–5 шт, живут 0.6 с, жёсткий лимит ≤ 20 частиц одновременно, с гравитацией);
	  • Всплывающие цифры «+N» (уплывают вверх за 0.5 с);
	  • Микротряска камеры (0.06 с, амплитуда 0.05 — и гарантированно возвращается на место!);
	  • Облачко пыли и звук «треск» на смене стадий 4+, скрип на стадии 10;
	  • Громкий «бум» + облако пыли + тряска 0.3 с при ударе упавшего дерева о землю;
	  • Звук «тук» с рандомной высотой тона ±10% и громкостью 0.5 (не раздражает родителей);
	  • Локальные 60 FPS процедурные анимации частей всех бобров (голова/лапы/хвост)
	    и гнома-колдуна (дыхание, поворот головы к игроку, кивок при реплике).
]]

local Debris = game:GetService("Debris")
local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local SoundService = game:GetService("SoundService")
local Workspace = game:GetService("Workspace")

local Config = require(ReplicatedStorage:WaitForChild("Config"))
local Shared = ReplicatedStorage:WaitForChild("Shared")
local Format = require(Shared:WaitForChild("Format"))
local Anim = require(Shared:WaitForChild("Anim"))

local Remotes = ReplicatedStorage:WaitForChild("Remotes")
local FeedbackRemote = Remotes:WaitForChild("Feedback") :: RemoteEvent

local player = Players.LocalPlayer
local rng = Random.new()
local m2s = Config.METERS_TO_STUDS

-- === ЗВУКОВОЙ МЕНЕДЖЕР (вариация тона ±10%, громкость 0.5) ===
local function playSound(soundId: string, volumeScale: number?, pitchJitter: boolean?)
	if type(soundId) ~= "string" or soundId == "" then
		return
	end
	local s = Instance.new("Sound")
	s.SoundId = soundId
	s.Volume = Config.feel.soundVolume * (volumeScale or 1)
	if pitchJitter then
		s.PlaybackSpeed = rng:NextNumber(Config.feel.soundPitchMin, Config.feel.soundPitchMax)
	end
	s.Parent = SoundService
	s:Play()
	Debris:AddItem(s, 4)
end

local function playChopSound()
	local pool = Config.sounds.chop
	local valid: { string } = {}
	for _, id in ipairs(pool) do
		if type(id) == "string" and id ~= "" then
			table.insert(valid, id)
		end
	end
	if #valid == 0 then
		return
	end
	local pick = valid[rng:NextInteger(1, #valid)]
	playSound(pick, 1.0, true)
end

-- === МИКРОТРЯСКА КАМЕРЫ (никогда не зависает!) ===
local shakeEnd = 0
local shakeDur = 0.06
local shakeAmp = 0.05

local function triggerCameraShake(duration: number, amplitude: number)
	shakeDur = math.max(duration, 0.02)
	shakeAmp = amplitude
	shakeEnd = os.clock() + shakeDur
end

RunService:BindToRenderStep("GiantTreeCameraShake", Enum.RenderPriority.Camera.Value + 1, function()
	local now = os.clock()
	if now >= shakeEnd then
		return
	end
	local cam = Workspace.CurrentCamera
	if not cam then
		return
	end
	local k = (shakeEnd - now) / shakeDur -- Плавное затухание от 1 к 0
	local ox = rng:NextNumber(-1, 1) * shakeAmp * k * 2.0
	local oy = rng:NextNumber(-1, 1) * shakeAmp * k * 2.0
	cam.CFrame = cam.CFrame * CFrame.new(ox, oy, 0)
end)

-- === ЩЕПКИ С ГРАВИТАЦИЕЙ (жёсткий лимит <= 20 частиц одновременно) ===
local activeChips = 0
local chipTemplate: BasePart? = nil

local function getChipTemplate(): BasePart?
	if chipTemplate and chipTemplate.Parent then
		return chipTemplate
	end
	local assets = ReplicatedStorage:FindFirstChild("Assets")
	local props = assets and assets:FindFirstChild("Props")
	local trees = assets and assets:FindFirstChild("Trees")
	local found = (trees and trees:FindFirstChild("chip_debris")) or (props and props:FindFirstChild("chip_debris"))
	if found then
		local bp = if found:IsA("BasePart") then found else found:FindFirstChildWhichIsA("BasePart", true)
		if bp then
			chipTemplate = bp
			return bp
		end
	end
	return nil
end

local function spawnWoodChips(origin: Vector3, count: number)
	local tpl = getChipTemplate()
	for _ = 1, count do
		if activeChips >= Config.feel.maxActiveParticles then
			break
		end
		activeChips += 1

		local chip: BasePart
		if tpl then
			chip = tpl:Clone()
		else
			chip = Instance.new("Part")
			chip.Size = Vector3.new(0.45, 0.14, 0.24)
			chip.Color = if rng:NextNumber() > 0.35 then Color3.fromRGB(214, 178, 126) else Color3.fromRGB(142, 98, 56)
			chip.Material = Enum.Material.Wood
		end

		chip.Name = "WoodChipFX"
		chip.Anchored = true
		chip.CanCollide = false
		chip.CastShadow = false
		chip.CFrame = CFrame.new(origin) * CFrame.Angles(rng:NextNumber(0, 6), rng:NextNumber(0, 6), rng:NextNumber(0, 6))
		chip.Parent = Workspace

		-- Разлёт в сторону игрока (+Z) + случайный веер + гравитация
		local vel = Vector3.new(
			rng:NextNumber(-7, 7),
			rng:NextNumber(5, 11),
			rng:NextNumber(3, 10)
		)
		local spin = Vector3.new(rng:NextNumber(-8, 8), rng:NextNumber(-8, 8), rng:NextNumber(-8, 8))
		local life = Config.feel.chipLifetime

		task.spawn(function()
			local t0 = os.clock()
			local pos = origin
			local rot = CFrame.Angles(0, 0, 0)
			while chip.Parent do
				local dt = RunService.Heartbeat:Wait()
				local elapsed = os.clock() - t0
				if elapsed >= life then
					break
				end
				vel += Vector3.new(0, -34 * dt, 0)
				pos += vel * dt
				rot = rot * CFrame.Angles(spin.X * dt, spin.Y * dt, spin.Z * dt)
				chip.CFrame = CFrame.new(pos) * rot
				if elapsed > life * 0.65 then
					chip.Transparency = (elapsed - life * 0.65) / (life * 0.35)
				end
			end
			if chip.Parent then
				chip:Destroy()
			end
			activeChips = math.max(0, activeChips - 1)
		end)
	end
end

-- === ОБЛАЧКО ПЫЛИ (смена стадий 4+ и удар упавшего дерева о землю) ===
local function spawnDustBurst(origin: Vector3, puffCount: number, radius: number)
	for _ = 1, puffCount do
		if activeChips >= Config.feel.maxActiveParticles then
			break
		end
		activeChips += 1

		local puff = Instance.new("Part")
		puff.Name = "DustPuffFX"
		puff.Shape = Enum.PartType.Ball
		puff.Anchored = true
		puff.CanCollide = false
		puff.CastShadow = false
		puff.Material = Enum.Material.SmoothPlastic
		puff.Color = Color3.fromRGB(218, 206, 184)
		puff.Transparency = 0.35
		puff.Size = Vector3.new(0.8, 0.8, 0.8)
		local offset = Vector3.new(rng:NextNumber(-radius, radius), rng:NextNumber(0.5, 2.5), rng:NextNumber(-radius, radius))
		puff.Position = origin + offset
		puff.Parent = Workspace

		local targetSize = Vector3.new(radius * 0.9, radius * 0.9, radius * 0.9)
		local targetPos = puff.Position + Vector3.new(offset.X * 0.6, rng:NextNumber(2.0, 4.5), offset.Z * 0.6)
		local tw = Anim.to(puff, { Size = targetSize, Position = targetPos, Transparency = 1 }, 0.8)
		tw:Play()
		tw.Completed:Once(function()
			if puff.Parent then
				puff:Destroy()
			end
			activeChips = math.max(0, activeChips - 1)
		end)
	end
end

-- === ВСПЛЫВАЮЩАЯ ЦИФРА «+N» (уплывает вверх за 0.5 с) ===
local function spawnFloatingNumber(worldPos: Vector3, amount: number, isBeaver: boolean?)
	local anchor = Instance.new("Part")
	anchor.Name = "FloatTextAnchor"
	anchor.Size = Vector3.new(0.2, 0.2, 0.2)
	anchor.Transparency = 1
	anchor.Anchored = true
	anchor.CanCollide = false
	anchor.Position = worldPos + Vector3.new(rng:NextNumber(-1.4, 1.4), rng:NextNumber(0.2, 1.2), 0)
	anchor.Parent = Workspace

	local bb = Instance.new("BillboardGui")
	bb.Size = UDim2.fromOffset(110, 42)
	bb.AlwaysOnTop = true
	bb.Parent = anchor

	local lbl = Instance.new("TextLabel")
	lbl.Size = UDim2.fromScale(1, 1)
	lbl.BackgroundTransparency = 1
	lbl.Font = Enum.Font.GothamBlack
	lbl.TextScaled = true
	lbl.TextStrokeTransparency = 0.25
	lbl.TextColor3 = if isBeaver then Color3.fromRGB(255, 224, 118) else Color3.fromRGB(255, 255, 255)
	lbl.Text = "+" .. Format.compact(amount)
	lbl.Parent = bb

	Anim.to(anchor, { Position = anchor.Position + Vector3.new(0, 3.6, 0) }, Config.feel.floatTextDur):Play()
	Anim.to(lbl, { TextTransparency = 1, TextStrokeTransparency = 1 }, Config.feel.floatTextDur):Play()
	Debris:AddItem(anchor, Config.feel.floatTextDur + 0.08)
end

-- === КЛИЕНТСКИЕ АНИМАЦИИ БОБРОВ И ГНОМА (60 FPS) ===
local activeBeaverStops: { [Instance]: () -> () } = {}
local wizardController: { nod: () -> (), stop: () -> () }? = nil

local function hookBeaverModel(inst: Instance)
	if not inst:IsA("Model") or activeBeaverStops[inst] then
		return
	end
	local phase = tonumber(inst:GetAttribute("PhaseOffset")) or rng:NextNumber(0, 1.2)
	activeBeaverStops[inst] = Anim.startBeaverRig(inst, phase)
end

local function setupWorldRigs()
	-- Подключаем анимации к каждому бобру в Workspace/Beavers (текущим и будущим)
	task.spawn(function()
		local beavers = Workspace:WaitForChild("Beavers", 15)
		if not beavers then
			return
		end
		for _, ch in ipairs(beavers:GetChildren()) do
			hookBeaverModel(ch)
		end
		beavers.ChildAdded:Connect(function(ch)
			task.defer(hookBeaverModel, ch)
		end)
		beavers.ChildRemoved:Connect(function(ch)
			local stop = activeBeaverStops[ch]
			if stop then
				stop()
				activeBeaverStops[ch] = nil
			end
		end)
	end)

	-- Подключаем гнома-колдуна (поворот головы к игроку + дыхание + кивок при репликах)
	task.spawn(function()
		local hero = Workspace:WaitForChild("Hero", 15)
		if not hero then
			return
		end
		local function tryHookWizard()
			if wizardController then
				return
			end
			local wiz = hero:FindFirstChild("GnomeNPC") or hero:FindFirstChild("wizard_sit") or hero:FindFirstChild("wizard_stand")
			if wiz and wiz:IsA("Model") then
				wizardController = Anim.startWizardRig(wiz, function()
					local char = player.Character
					local head = char and char:FindFirstChild("Head") :: BasePart?
					return if head then head.Position else nil
				end)
			end
		end
		tryHookWizard()
		hero.ChildAdded:Connect(function()
			task.defer(tryHookWizard)
		end)
	end)
end

setupWorldRigs()

-- === ОБРАБОТКА СОБЫТИЙ FEEDBACK ОТ СЕРВЕРА ===
FeedbackRemote.OnClientEvent:Connect(function(kind: string, data: any)
	if type(data) ~= "table" then
		data = {}
	end

	if kind == "hit" then
		if data.source == "player" then
			local pos: Vector3 = if typeof(data.hitPos) == "Vector3"
				then data.hitPos
				else Vector3.new(0, 1.35 * m2s, 2.45 * m2s)
			local chipCount = rng:NextInteger(Config.feel.chipCountMin, Config.feel.chipCountMax)
			spawnWoodChips(pos, chipCount)
			spawnFloatingNumber(pos + Vector3.new(0, 1.2, 0), tonumber(data.damage) or 1, false)
			triggerCameraShake(Config.feel.cameraShakeDur, Config.feel.cameraShakeAmp)
			playChopSound()
		end

	elseif kind == "beaver_tick" then
		local perBeaver = tonumber(data.perBeaver) or 1
		local positions = data.positions
		if type(positions) == "table" then
			for _, pos in ipairs(positions) do
				if typeof(pos) == "Vector3" then
					spawnWoodChips(pos, 2)
					spawnFloatingNumber(pos + Vector3.new(0, 0.8, 0), perBeaver, true)
				end
			end
		end

	elseif kind == "chunk_pop" then
		-- Отлетел целый кусок сектора (как в The Forest) — сочный выброс щепок и хруст!
		local popPos: Vector3 = if typeof(data.pos) == "Vector3"
			then data.pos
			else Vector3.new(0, 1.8 * m2s, 2.2 * m2s)
		spawnWoodChips(popPos, 5)
		spawnDustBurst(popPos, 3, 2.2)
		playSound(Config.sounds.crack, 0.85, true)
		triggerCameraShake(0.09, 0.08)

	elseif kind == "stage" then
		local stage = tonumber(data.stage) or 1
		if stage >= 4 then
			spawnDustBurst(Vector3.new(0, 1.4 * m2s, 2.2 * m2s), 6, 4.0)
			playSound(Config.sounds.crack, 1.2, false)
			triggerCameraShake(0.14, 0.12)
		end
		if stage >= Config.maxStage then
			playSound(Config.sounds.creak, 1.0, false)
		end

	elseif kind == "fell" then
		playSound(Config.sounds.crack, 1.4, false)
		-- Камера начинает дрожать в начале падения гиганта и прекращает сразу после приземления
		triggerCameraShake(Config.treeVisual.fallDurationSec, 0.16)

	elseif kind == "fell_impact" then
		playSound(Config.sounds.fall, 1.4, false)
		triggerCameraShake(0.45, 0.28)
		spawnDustBurst(Vector3.new(0, 1.5, -18), 10, 12.0)

	elseif kind == "sold" or kind == "bought" then
		playSound(Config.sounds.coin, 0.9, true)
		if kind == "bought" and data.item == "beaver" then
			playSound(Config.sounds.sparkle, 1.0, false)
		end

	elseif kind == "gnome" then
		if wizardController then
			wizardController.nod()
		end
	end
end)
