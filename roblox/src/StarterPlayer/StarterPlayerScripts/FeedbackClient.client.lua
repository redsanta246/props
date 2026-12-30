--!strict
--[[
	FeedbackClient.client.lua — Сочный отклик v2 БЕЗ цифр урона и HP!
	  • Щепки с гравитацией (жёсткий лимит <= 20 частиц для 30+ FPS на телефоне).
	  • НИКАКИХ всплывающих цифр урона! Всплывают только:
	      - «+N 🌰» (жёлуди при пробитии выемки или спиле кольца 360°),
	      - «+N 🪵» при сдаче рюкзака опилок у Торговца.
	  • Облако пара при перегреве бензопилы + золотая вспышка при эволюции инструмента!
	  • 60 FPS процедурные анимации бобров (0..2) и гнома-колдуна.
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

local function playChopSound(tool: string?)
	if tool == "chainsaw" and Config.sounds.sawTick ~= "" then
		playSound(Config.sounds.sawTick, 0.75, true)
		return
	end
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
	playSound(valid[rng:NextInteger(1, #valid)], 1.0, true)
end

-- === МИКРОТРЯСКА КАМЕРЫ ===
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
	local k = (shakeEnd - now) / shakeDur
	local ox = rng:NextNumber(-1, 1) * shakeAmp * k * 2.0
	local oy = rng:NextNumber(-1, 1) * shakeAmp * k * 2.0
	cam.CFrame = cam.CFrame * CFrame.new(ox, oy, 0)
end)

-- === ЩЕПКИ С ГРАВИТАЦИЕЙ (жёсткий лимит <= 20) ===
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

		local vel = Vector3.new(rng:NextNumber(-7, 7), rng:NextNumber(5, 11), rng:NextNumber(3, 10))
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

-- === ОБЛАЧКО ПЫЛИ / ПАРА / ИСКР ЭВОЛЮЦИИ ===
local function spawnDustBurst(origin: Vector3, puffCount: number, radius: number, color: Color3?)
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
		puff.Color = color or Color3.fromRGB(218, 206, 184)
		puff.Transparency = 0.3
		puff.Size = Vector3.new(0.8, 0.8, 0.8)
		local offset = Vector3.new(rng:NextNumber(-radius, radius), rng:NextNumber(0.4, 2.2), rng:NextNumber(-radius, radius))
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

-- === ВСПЛЫВАЮЩИЙ БЕЙДЖ (ТОЛЬКО для Жёлудей и Эволюций — НИКАКИХ цифр урона!) ===
local function spawnFloatingBadge(worldPos: Vector3, text: string, color: Color3)
	local anchor = Instance.new("Part")
	anchor.Name = "FloatBadgeAnchor"
	anchor.Size = Vector3.new(0.2, 0.2, 0.2)
	anchor.Transparency = 1
	anchor.Anchored = true
	anchor.CanCollide = false
	anchor.Position = worldPos + Vector3.new(rng:NextNumber(-1.2, 1.2), rng:NextNumber(0.3, 1.3), 0)
	anchor.Parent = Workspace

	local bb = Instance.new("BillboardGui")
	bb.Size = UDim2.fromOffset(150, 46)
	bb.AlwaysOnTop = true
	bb.Parent = anchor

	local lbl = Instance.new("TextLabel")
	lbl.Size = UDim2.fromScale(1, 1)
	lbl.BackgroundTransparency = 1
	lbl.Font = Enum.Font.GothamBlack
	lbl.TextScaled = true
	lbl.TextStrokeTransparency = 0.2
	lbl.TextColor3 = color
	lbl.Text = text
	lbl.Parent = bb

	Anim.to(anchor, { Position = anchor.Position + Vector3.new(0, 4.2, 0) }, Config.feel.floatTextDur):Play()
	Anim.to(lbl, { TextTransparency = 1, TextStrokeTransparency = 1 }, Config.feel.floatTextDur):Play()
	Debris:AddItem(anchor, Config.feel.floatTextDur + 0.08)
end

-- === 60 FPS АНИМАЦИИ БОБРОВ И ГНОМА ===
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

-- === ОБРАБОТКА СОБЫТИЙ FEEDBACK v2 ===
FeedbackRemote.OnClientEvent:Connect(function(kind: string, data: any)
	if type(data) ~= "table" then
		data = {}
	end

	if kind == "hit" then
		if data.source == "player" then
			local pos: Vector3 = if typeof(data.hitPos) == "Vector3"
				then data.hitPos
				else Vector3.new(0, 1.75 * m2s, 2.45 * m2s)
			local isSaw = data.tool == "chainsaw"
			local chipCount = if isSaw then 3 else rng:NextInteger(Config.feel.chipCountMin + 1, Config.feel.chipCountMax + 1)
			spawnWoodChips(pos, chipCount)
			triggerCameraShake(
				if isSaw then 0.045 else 0.075,
				if isSaw then 0.045 else 0.085
			)
			playChopSound(tostring(data.tool or "hands"))
		end

	elseif kind == "micro_crack" then
		-- Видимый надломчик каждые 3–5 ударов: резкий хруст, веер щепок и импульс камеры!
		local pos: Vector3 = if typeof(data.pos) == "Vector3"
			then data.pos
			else Vector3.new(0, 1.8 * m2s, 2.2 * m2s)
		spawnWoodChips(pos, 6)
		spawnDustBurst(pos, 2, 1.6, nil)
		playSound(Config.sounds.crack, 0.55, true)
		triggerCameraShake(0.09, 0.12)

	elseif kind == "beaver_tick" then
		local positions = data.positions
		if type(positions) == "table" then
			for _, pos in ipairs(positions) do
				if typeof(pos) == "Vector3" then
					spawnWoodChips(pos, 2)
				end
			end
		end

	elseif kind == "chunk_pop" then
		local popPos: Vector3 = if typeof(data.pos) == "Vector3"
			then data.pos
			else Vector3.new(0, 1.8 * m2s, 2.2 * m2s)
		spawnWoodChips(popPos, 8)
		spawnDustBurst(popPos, 4, 2.6, nil)
		-- Вылетающий вращающийся кусок коры/древесины (физический откол!)
		local chunkFx = Instance.new("Part")
		chunkFx.Name = "PoppedChunkFX"
		chunkFx.Size = Vector3.new(1.1, 1.6, 0.65)
		chunkFx.Color = if (tonumber(data.layer) or 1) <= 1 then Color3.fromRGB(98, 68, 44) else Color3.fromRGB(206, 168, 114)
		chunkFx.Material = Enum.Material.Wood
		chunkFx.Anchored = true
		chunkFx.CanCollide = false
		chunkFx.CastShadow = false
		chunkFx.CFrame = CFrame.new(popPos)
		chunkFx.Parent = Workspace
		local flatOut = Vector3.new(popPos.X, 0, popPos.Z)
		local outDir = if flatOut.Magnitude > 0.1 then flatOut.Unit else Vector3.new(0, 0, 1)
		local cVel = outDir * rng:NextNumber(12, 17) + Vector3.new(rng:NextNumber(-4, 4), rng:NextNumber(7, 11), rng:NextNumber(-4, 4))
		local cSpin = Vector3.new(rng:NextNumber(-7, 7), rng:NextNumber(-7, 7), rng:NextNumber(-7, 7))
		task.spawn(function()
			local t0 = os.clock()
			local p = popPos
			local r = CFrame.Angles(0, 0, 0)
			while chunkFx.Parent do
				local dt = RunService.Heartbeat:Wait()
				local el = os.clock() - t0
				if el >= 0.85 then break end
				cVel += Vector3.new(0, -38 * dt, 0)
				p += cVel * dt
				if p.Y < 0.6 then
					p = Vector3.new(p.X, 0.6, p.Z)
					cVel = Vector3.new(cVel.X * 0.55, math.abs(cVel.Y) * 0.3, cVel.Z * 0.55)
				end
				r = r * CFrame.Angles(cSpin.X * dt, cSpin.Y * dt, cSpin.Z * dt)
				chunkFx.CFrame = CFrame.new(p) * r
				if el > 0.55 then
					chunkFx.Transparency = (el - 0.55) / 0.30
				end
			end
			if chunkFx.Parent then chunkFx:Destroy() end
		end)
		local acorns = tonumber(data.acorns) or 0
		if acorns > 0 then
			spawnFloatingBadge(popPos + Vector3.new(0, 1.8, 0), "+" .. Format.compact(acorns) .. " 🌰", Color3.fromRGB(255, 206, 98))
			playSound(Config.sounds.acorn, 0.9, true)
		end
		playSound(Config.sounds.crack, 0.95, true)
		triggerCameraShake(0.12, 0.16)

	elseif kind == "ring_clear" then
		local ring = tonumber(data.ring) or 1
		local acorns = tonumber(data.acorns) or 0
		local origin = Vector3.new(0, 1.8 * m2s, 2.4 * m2s)
		spawnDustBurst(origin, 6, 4.2, nil)
		if acorns > 0 then
			spawnFloatingBadge(origin + Vector3.new(0, 3.2, 0), string.format("360° +%s 🌰", Format.compact(acorns)), Color3.fromRGB(255, 228, 120))
		end
		playSound(Config.sounds.crack, 1.2, false)
		if ring >= 5 then
			playSound(Config.sounds.creak, 1.0, false)
		end
		triggerCameraShake(0.14, 0.12)

	elseif kind == "saw_overheat" then
		local pos: Vector3 = if typeof(data.hitPos) == "Vector3"
			then data.hitPos
			else Vector3.new(0, 1.8 * m2s, 2.4 * m2s)
		spawnDustBurst(pos, 5, 2.2, Color3.fromRGB(235, 238, 244))
		spawnFloatingBadge(pos + Vector3.new(0, 2.0, 0), "🔥 ПЕРЕГРЕВ!", Color3.fromRGB(255, 108, 84))
		playSound(Config.sounds.overheat, 1.0, false)
		triggerCameraShake(0.12, 0.10)

	elseif kind == "evolution" then
		local char = player.Character
		local root = char and char:FindFirstChild("HumanoidRootPart") :: BasePart?
		local origin = if root then root.Position + Vector3.new(0, 2.0, 0) else Vector3.new(0, 2.5 * m2s, 4 * m2s)
		local isAxe = data.tool == "axe"
		local col = if isAxe then Color3.fromRGB(112, 232, 255) else Color3.fromRGB(255, 206, 78)
		spawnDustBurst(origin, 7, 3.2, col)
		spawnFloatingBadge(origin + Vector3.new(0, 2.4, 0), "✨ " .. tostring(data.name or "Эволюция!"), col)
		playSound(Config.sounds.sparkle, 1.2, false)

	elseif kind == "fell" then
		playSound(Config.sounds.crack, 1.4, false)
		triggerCameraShake(Config.treeVisual.fallDurationSec, 0.16)

	elseif kind == "fell_impact" then
		playSound(Config.sounds.fall, 1.4, false)
		triggerCameraShake(0.45, 0.28)
		spawnDustBurst(Vector3.new(0, 1.5, -18), 10, 12.0, nil)

	elseif kind == "sold" or kind == "bought" then
		playSound(Config.sounds.coin, 0.9, true)
		if kind == "bought" and (data.item == "beaver_1" or data.item == "beaver_2") then
			playSound(Config.sounds.sparkle, 1.0, false)
		end

	elseif kind == "gnome" then
		if wizardController then
			wizardController.nod()
		end
	end
end)
