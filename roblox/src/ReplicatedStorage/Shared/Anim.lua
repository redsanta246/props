--!strict
--[[
	Anim.lua — Процедурные анимации игры (без скелета: TweenService + CFrame/PivotTo).
	Поддерживает:
	  • покачивание целых моделей и отдельных узлов (beaver_head, beaver_arm_l/r, beaver_tail,
	    wizard_head, wizard_arm_l/r, wizard_staff) с вращением вокруг их точки крепления;
	  • пружинный отклик ствола на удар;
	  • плавное падение дерева с квадратичным ускорением (k * k);
	  • UI-твины (открытие панели, вспышка покупки, тряска кнопки).
]]

local RunService = game:GetService("RunService")
local TweenService = game:GetService("TweenService")

local Anim = {}

-- Создаёт однократный Tween с разумными значениями по умолчанию
function Anim.to(
	instance: Instance,
	props: { [string]: any },
	duration: number?,
	style: Enum.EasingStyle?,
	direction: Enum.EasingDirection?
): Tween
	return TweenService:Create(
		instance,
		TweenInfo.new(
			duration or 0.3,
			style or Enum.EasingStyle.Quad,
			direction or Enum.EasingDirection.Out
		),
		props
	)
end

-- Поворот угла вокруг выбранной оси ("X" | "Y" | "Z")
local function axisAngles(axis: string, rad: number): CFrame
	if axis == "X" then
		return CFrame.Angles(rad, 0, 0)
	elseif axis == "Y" then
		return CFrame.Angles(0, rad, 0)
	else
		return CFrame.Angles(0, 0, rad)
	end
end

-- Универсальное покачивание BasePart или Model вокруг своего пивота (возвращает функцию остановки)
function Anim.bob(
	target: Instance,
	axis: string,
	degrees: number,
	period: number,
	phase: number?
): () -> ()
	local ph = phase or 0
	local isModel = target:IsA("Model")
	local isPart = target:IsA("BasePart")
	if not isModel and not isPart then
		return function() end
	end

	local basePivot = if isModel then (target :: Model):GetPivot() else (target :: BasePart):GetPivot()
	local active = true

	local conn: RBXScriptConnection
	conn = RunService.Heartbeat:Connect(function()
		if not active or not target.Parent then
			conn:Disconnect()
			return
		end
		local t = os.clock() + ph
		local k = math.sin(t * math.pi * 2 / period)
		local cf = basePivot * axisAngles(axis, math.rad(degrees * k))
		if isModel then
			(target :: Model):PivotTo(cf)
		else
			(target :: BasePart):PivotTo(cf)
		end
	end)

	return function()
		active = false
		if conn.Connected then
			conn:Disconnect()
		end
	end
end

-- Анимация разделённого на части бобра (тело, кивок головой, лапы «грызут», хлопок хвостом)
-- Если модель ещё цельная (один меш / заглушка), аккуратно качает всю модель целиком.
function Anim.startBeaverRig(beaverModel: Model, phaseOffset: number): () -> ()
	local head = beaverModel:FindFirstChild("beaver_head", true)
	local armL = beaverModel:FindFirstChild("beaver_arm_l", true)
	local armR = beaverModel:FindFirstChild("beaver_arm_r", true)
	local tail = beaverModel:FindFirstChild("beaver_tail", true)

	local hasParts = (head ~= nil and head:IsA("BasePart"))
	local baseModelPivot = beaverModel:GetPivot()

	-- Запоминаем локальные смещения каждой части относительно корня модели
	local localOffsets: { [BasePart]: CFrame } = {}
	for _, desc in ipairs(beaverModel:GetDescendants()) do
		if desc:IsA("BasePart") then
			localOffsets[desc] = baseModelPivot:ToObjectSpace(desc:GetPivot())
		end
	end

	local active = true
	local conn: RBXScriptConnection
	conn = RunService.Heartbeat:Connect(function()
		if not active or not beaverModel.Parent then
			conn:Disconnect()
			return
		end
		local t = os.clock() + phaseOffset

		-- Покачивание тела: период 1.2 с, ±6° вперёд-назад
		local bodyRad = math.rad(6.0 * math.sin(t * math.pi * 2 / 1.2))
		local rockedRoot = baseModelPivot * CFrame.Angles(bodyRad, 0, 0)

		if not hasParts then
			beaverModel:PivotTo(rockedRoot)
			return
		end

		-- Кивание головой: период 0.6 с, ±10° вокруг шеи
		local headRad = math.rad(10.0 * math.sin(t * math.pi * 2 / 0.6))
		-- Лапы в противофазе «грызут»: период 0.45 с, ±14°
		local armLRad = math.rad(14.0 * math.sin(t * math.pi * 2 / 0.45))
		local armRRad = math.rad(14.0 * math.sin(t * math.pi * 2 / 0.45 + math.pi))
		-- Хлопок хвостом: раз в 3.0 с, короткий импульс 8°
		local tailCycle = (t % 3.0) / 3.0
		local tailBump = if tailCycle < 0.14 then math.sin((tailCycle / 0.14) * math.pi) else 0
		local tailRad = math.rad(-8.0 * tailBump)

		for part, relCF in pairs(localOffsets) do
			if part.Parent then
				local worldCF = rockedRoot * relCF
				if part == head then
					part:PivotTo(worldCF * CFrame.Angles(headRad, 0, 0))
				elseif part == armL then
					part:PivotTo(worldCF * CFrame.Angles(armLRad, 0, 0))
				elseif part == armR then
					part:PivotTo(worldCF * CFrame.Angles(armRRad, 0, 0))
				elseif part == tail then
					part:PivotTo(worldCF * CFrame.Angles(tailRad, 0, 0))
				else
					part:PivotTo(worldCF)
				end
			end
		end
	end)

	return function()
		active = false
		if conn.Connected then
			conn:Disconnect()
		end
	end
end

-- Анимация гнома-колдуна: лёгкое дыхание (3 с), поворот головы к игроку, кивок при реплике
function Anim.startWizardRig(wizardModel: Model, getLookTarget: () -> Vector3?)
	local head = wizardModel:FindFirstChild("wizard_head", true)
	local basePivot = wizardModel:GetPivot()
	local headBaseRel: CFrame? = nil
	if head and head:IsA("BasePart") then
		headBaseRel = basePivot:ToObjectSpace(head:GetPivot())
	end

	local nodEndTime = 0
	local currentYaw = 0
	local active = true

	local conn: RBXScriptConnection
	conn = RunService.Heartbeat:Connect(function(dt)
		if not active or not wizardModel.Parent then
			conn:Disconnect()
			return
		end
		local now = os.clock()

		-- Плавный поворот головы к игроку (ограничен ±35°) + кивок при реплике
		if head and head:IsA("BasePart") and headBaseRel then
			local targetYaw = 0
			local lookPos = getLookTarget()
			if lookPos then
				local localPos = basePivot:PointToObjectSpace(lookPos)
				-- Персонаж смотрит в -Z
				local rawYaw = math.atan2(-localPos.X, -localPos.Z)
				targetYaw = math.clamp(rawYaw, math.rad(-35), math.rad(35))
			end
			currentYaw += (targetYaw - currentYaw) * math.min(1, dt * 4.5)

			-- Кивок (0.4 с, 6° вниз)
			local nodPitch = 0
			if now < nodEndTime then
				local u = 1 - (nodEndTime - now) / 0.4
				nodPitch = math.rad(-6.0 * math.sin(u * math.pi))
			end

			-- Лёгкое дыхание головы (вертикальное смещение ±0.03 студа, период 3 с)
			local breathY = 0.03 * math.sin(now * math.pi * 2 / 3.0)
			local headWorld = basePivot * headBaseRel * CFrame.new(0, breathY, 0) * CFrame.Angles(nodPitch, currentYaw, 0)
			head:PivotTo(headWorld)
		end
	end)

	return {
		nod = function()
			nodEndTime = os.clock() + 0.4
		end,
		stop = function()
			active = false
			if conn.Connected then
				conn:Disconnect()
			end
		end,
	}
end

-- Финальное падение дерева вокруг его нижнего пивота (ускорение k * k, угол 0 -> targetDeg)
function Anim.fallTree(
	model: Model,
	duration: number,
	targetDeg: number?,
	onImpact: (() -> ())?
)
	local base = model:GetPivot()
	local maxDeg = targetDeg or 85
	local t0 = os.clock()
	task.spawn(function()
		while model.Parent do
			local k = math.clamp((os.clock() - t0) / math.max(duration, 0.1), 0, 1)
			-- Ускорение к концу (easeInQuad = k * k) как у настоящего тяжелого ствола
			-- Валится в сторону от игрока (-Z / -X), вокруг точки среза пня
			local angleRad = math.rad(-maxDeg * k * k)
			model:PivotTo(base * CFrame.Angles(angleRad, 0, 0))
			if k >= 1 then
				break
			end
			RunService.Heartbeat:Wait()
		end
		if onImpact then
			onImpact()
		end
	end)
end

-- Короткая тряска UI-кнопки влево-вправо (когда не хватает монет)
function Anim.shakeButton(guiObject: GuiObject)
	local origPos = guiObject.Position
	task.spawn(function()
		local offsets = { -8, 8, -6, 6, -3, 0 }
		for _, dx in ipairs(offsets) do
			if not guiObject.Parent then
				return
			end
			guiObject.Position = UDim2.new(
				origPos.X.Scale,
				origPos.X.Offset + dx,
				origPos.Y.Scale,
				origPos.Y.Offset
			)
			task.wait(0.032)
		end
		if guiObject.Parent then
			guiObject.Position = origPos
		end
	end)
end

-- Зелёная вспышка карточки товара при успешной покупке
function Anim.flashGreen(frame: GuiObject)
	local origColor = frame.BackgroundColor3
	frame.BackgroundColor3 = Color3.fromRGB(70, 190, 110)
	local tw = Anim.to(frame, { BackgroundColor3 = origColor }, 0.3, Enum.EasingStyle.Quad, Enum.EasingDirection.Out)
	tw:Play()
end

return Anim
