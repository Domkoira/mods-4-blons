--!nonstrict
-- Client controller: locks the game to a 2D plane, runs the side-view camera,
-- handles aim/shoot/block/double-jump input, and draws the HUD + upgrade cards.

local Players = game:GetService("Players")
local ReplicatedStorage = game:GetService("ReplicatedStorage")
local RunService = game:GetService("RunService")
local UserInputService = game:GetService("UserInputService")
local ContextActionService = game:GetService("ContextActionService")
local CollectionService = game:GetService("CollectionService")
local TweenService = game:GetService("TweenService")

local player = Players.LocalPlayer
local remotes = ReplicatedStorage:WaitForChild("Remotes")
local gameEvent = remotes:WaitForChild("GameEvent")
local playerAction = remotes:WaitForChild("PlayerAction")

local camera = workspace.CurrentCamera

-- Stats the server syncs down so input can behave correctly.
local myStats = { jumps = 1, fireRate = 1.6, blockCooldown = 4 }

local function getRoot()
	local char = player.Character
	return char and char:FindFirstChild("HumanoidRootPart")
end

local function getHumanoid()
	local char = player.Character
	return char and char:FindFirstChildOfClass("Humanoid")
end

-- ============================================================ Aiming (mouse or touch)

local aimPoint = Vector3.new(10, 5, 0)
local touchPos = nil -- screen position of the finger that is aiming, if any

local function updateAim()
	local ray
	if touchPos then
		ray = camera:ScreenPointToRay(touchPos.X, touchPos.Y)
	elseif UserInputService.MouseEnabled then
		local m = UserInputService:GetMouseLocation()
		ray = camera:ViewportPointToRay(m.X, m.Y)
	else
		return
	end
	if math.abs(ray.Direction.Z) > 1e-4 then
		local t = -ray.Origin.Z / ray.Direction.Z
		if t > 0 then
			aimPoint = ray.Origin + ray.Direction * t
		end
	end
end

-- ============================================================ 2D plane lock + facing

-- Pin the character to the Z=0 plane.
RunService.Heartbeat:Connect(function()
	local root = getRoot()
	if not root then
		return
	end
	local p = root.Position
	if math.abs(p.Z) > 0.01 then
		root.CFrame -= Vector3.new(0, 0, p.Z)
	end
	local v = root.AssemblyLinearVelocity
	if v.Z ~= 0 then
		root.AssemblyLinearVelocity = Vector3.new(v.X, v.Y, 0)
	end
end)

-- Face toward the aim point (left/right only). Rotating -90 deg about Y makes the
-- character's front (-Z) point along +X.
RunService.RenderStepped:Connect(function()
	local root = getRoot()
	local humanoid = getHumanoid()
	if not root or not humanoid or humanoid.Health <= 0 then
		return
	end
	humanoid.AutoRotate = false
	local facing = (aimPoint.X >= root.Position.X) and 1 or -1
	root.CFrame = CFrame.new(root.Position) * CFrame.Angles(0, -math.rad(90) * facing, 0)
end)

-- ============================================================ Camera

camera.CameraType = Enum.CameraType.Scriptable

local camTarget = Vector3.new(0, 10, 0)
local camDist = 70

RunService.RenderStepped:Connect(function(dt)
	camera = workspace.CurrentCamera or camera
	camera.CameraType = Enum.CameraType.Scriptable
	updateAim()

	-- Frame every live fighter (players and the practice bot); fall back to the map center.
	local points = {}
	for _, char in CollectionService:GetTagged("Fighter") do
		local root = char:FindFirstChild("HumanoidRootPart")
		local hum = char:FindFirstChildOfClass("Humanoid")
		if root and hum and hum.Health > 0 and root.Position.Y > -30 then
			table.insert(points, root.Position)
		end
	end

	local target, dist
	if #points == 0 then
		target, dist = Vector3.new(0, 12, 0), 75
	elseif #points == 1 then
		target, dist = points[1] + Vector3.new(0, 3, 0), 55
	else
		local mid = (points[1] + points[2]) / 2 + Vector3.new(0, 3, 0)
		local sep = (points[1] - points[2]).Magnitude
		target, dist = mid, math.clamp(35 + sep * 0.65, 45, 95)
	end

	local alpha = 1 - math.exp(-6 * dt)
	camTarget = camTarget:Lerp(target, alpha)
	camDist += (dist - camDist) * alpha
	camera.CFrame = CFrame.lookAt(Vector3.new(camTarget.X, camTarget.Y, camDist), camTarget)
end)

-- ============================================================ HUD

local gui = Instance.new("ScreenGui")
gui.Name = "RoundsHUD"
gui.ResetOnSpawn = false
gui.IgnoreGuiInset = true
gui.Parent = player:WaitForChild("PlayerGui")

local function mkLabel(parent, props)
	local l = Instance.new("TextLabel")
	l.BackgroundTransparency = 1
	l.Font = Enum.Font.GothamBold
	l.TextColor3 = Color3.new(1, 1, 1)
	l.TextStrokeTransparency = 0.5
	for k, v in props do
		l[k] = v
	end
	l.Parent = parent
	return l
end

-- Scoreboard (top center).
local scoreLabel = mkLabel(gui, {
	Name = "Score",
	Position = UDim2.new(0.5, 0, 0, 12),
	AnchorPoint = Vector2.new(0.5, 0),
	Size = UDim2.new(0.8, 0, 0, 34),
	TextSize = 26,
	Text = "",
})

-- Each fighter's picked upgrades, listed down their side of the screen.
local leftPicks = mkLabel(gui, {
	Name = "LeftPicks",
	Position = UDim2.new(0, 16, 0, 60),
	Size = UDim2.new(0.28, 0, 0.5, 0),
	TextSize = 14,
	Font = Enum.Font.Gotham,
	TextXAlignment = Enum.TextXAlignment.Left,
	TextYAlignment = Enum.TextYAlignment.Top,
	Text = "",
})
local rightPicks = mkLabel(gui, {
	Name = "RightPicks",
	AnchorPoint = Vector2.new(1, 0),
	Position = UDim2.new(1, -16, 0, 60),
	Size = UDim2.new(0.28, 0, 0.5, 0),
	TextSize = 14,
	Font = Enum.Font.Gotham,
	TextXAlignment = Enum.TextXAlignment.Right,
	TextYAlignment = Enum.TextYAlignment.Top,
	Text = "",
})

-- Big center message.
local messageLabel = mkLabel(gui, {
	Name = "Message",
	Position = UDim2.new(0.5, 0, 0.22, 0),
	AnchorPoint = Vector2.new(0.5, 0.5),
	Size = UDim2.new(0.9, 0, 0, 60),
	TextSize = 42,
	Text = "",
})

-- Ammo pips (bottom center).
local ammoFrame = Instance.new("Frame")
ammoFrame.BackgroundTransparency = 1
ammoFrame.AnchorPoint = Vector2.new(0.5, 1)
ammoFrame.Position = UDim2.new(0.5, 0, 1, -22)
ammoFrame.Size = UDim2.new(0, 300, 0, 16)
ammoFrame.Parent = gui
local ammoLayout = Instance.new("UIListLayout")
ammoLayout.FillDirection = Enum.FillDirection.Horizontal
ammoLayout.HorizontalAlignment = Enum.HorizontalAlignment.Center
ammoLayout.Padding = UDim.new(0, 6)
ammoLayout.Parent = ammoFrame

local reloadLabel = mkLabel(gui, {
	AnchorPoint = Vector2.new(0.5, 1),
	Position = UDim2.new(0.5, 0, 1, -42),
	Size = UDim2.new(0, 300, 0, 20),
	TextSize = 16,
	TextColor3 = Color3.fromRGB(255, 200, 90),
	Text = "",
})

local function drawAmmo(current, max, reloading)
	for _, c in ammoFrame:GetChildren() do
		if c:IsA("Frame") then
			c:Destroy()
		end
	end
	for i = 1, math.min(max, 20) do
		local pip = Instance.new("Frame")
		pip.Size = UDim2.new(0, 10, 0, 14)
		pip.BorderSizePixel = 0
		pip.BackgroundColor3 = (i <= current) and Color3.fromRGB(255, 196, 64) or Color3.fromRGB(70, 70, 70)
		pip.Parent = ammoFrame
	end
	reloadLabel.Text = reloading and "RELOADING..." or ""
end

-- Block cooldown bar (above ammo).
local blockBack = Instance.new("Frame")
blockBack.AnchorPoint = Vector2.new(0.5, 1)
blockBack.Position = UDim2.new(0.5, 0, 1, -66)
blockBack.Size = UDim2.new(0, 160, 0, 6)
blockBack.BorderSizePixel = 0
blockBack.BackgroundColor3 = Color3.fromRGB(40, 40, 40)
blockBack.Parent = gui
local blockBar = Instance.new("Frame")
blockBar.Size = UDim2.fromScale(1, 1)
blockBar.BorderSizePixel = 0
blockBar.BackgroundColor3 = Color3.fromRGB(120, 200, 255)
blockBar.Parent = blockBack

local blockReadyAt = 0
local blockTotal = 4.45
RunService.RenderStepped:Connect(function()
	local remaining = blockReadyAt - os.clock()
	if remaining <= 0 then
		blockBar.Size = UDim2.fromScale(1, 1)
	else
		blockBar.Size = UDim2.fromScale(1 - math.clamp(remaining / blockTotal, 0, 1), 1)
	end
end)

-- My health bar (bottom left).
local hpBack = Instance.new("Frame")
hpBack.Position = UDim2.new(0, 24, 1, -40)
hpBack.AnchorPoint = Vector2.new(0, 1)
hpBack.Size = UDim2.new(0, 220, 0, 18)
hpBack.BorderSizePixel = 0
hpBack.BackgroundColor3 = Color3.fromRGB(40, 40, 40)
hpBack.Parent = gui
local hpBar = Instance.new("Frame")
hpBar.Size = UDim2.fromScale(1, 1)
hpBar.BorderSizePixel = 0
hpBar.BackgroundColor3 = Color3.fromRGB(90, 220, 90)
hpBar.Parent = hpBack
local hpText = mkLabel(hpBack, {
	Size = UDim2.fromScale(1, 1),
	TextSize = 13,
	Text = "",
})

local function watchHealth(char)
	local humanoid = char:WaitForChild("Humanoid")
	local function update()
		local frac = math.clamp(humanoid.Health / math.max(humanoid.MaxHealth, 1), 0, 1)
		hpBar.Size = UDim2.fromScale(frac, 1)
		hpText.Text = math.ceil(humanoid.Health) .. " / " .. math.floor(humanoid.MaxHealth)
	end
	humanoid.HealthChanged:Connect(update)
	update()
end
if player.Character then
	task.spawn(watchHealth, player.Character)
end
player.CharacterAdded:Connect(watchHealth)

-- Controls hint.
local touch = UserInputService.TouchEnabled and not UserInputService.KeyboardEnabled
mkLabel(gui, {
	Position = UDim2.new(1, -12, 1, -12),
	AnchorPoint = Vector2.new(1, 1),
	Size = UDim2.new(0, 460, 0, 16),
	TextSize = 13,
	TextXAlignment = Enum.TextXAlignment.Right,
	TextTransparency = 0.35,
	Text = touch and "Stick move · Jump button · Touch to aim & shoot · BLOCK button"
		or "A/D move · W/Space jump · Click shoot · F / Right-click block",
})

-- Message helper with auto-clear.
local messageToken = 0
local function showMessage(text, duration)
	messageToken += 1
	local token = messageToken
	messageLabel.Text = text
	messageLabel.TextTransparency = 0
	messageLabel.TextStrokeTransparency = 0.5
	task.delay(duration or 2, function()
		if messageToken == token then
			TweenService:Create(messageLabel, TweenInfo.new(0.4), { TextTransparency = 1, TextStrokeTransparency = 1 }):Play()
		end
	end)
end

-- ============================================================ Upgrade card picker

local overlay = nil

local function clearOverlay()
	if overlay then
		overlay:Destroy()
		overlay = nil
	end
end

local function showUpgradeCards(cards, pickTime)
	clearOverlay()
	local frame = Instance.new("Frame")
	frame.Size = UDim2.fromScale(1, 1)
	frame.BackgroundColor3 = Color3.new(0, 0, 0)
	frame.BackgroundTransparency = 0.45
	frame.Parent = gui
	overlay = frame

	mkLabel(frame, {
		Position = UDim2.new(0.5, 0, 0.16, 0),
		AnchorPoint = Vector2.new(0.5, 0.5),
		Size = UDim2.new(0.9, 0, 0, 50),
		TextSize = 36,
		Text = "You lost the round — pick an upgrade!",
	})

	local row = Instance.new("Frame")
	row.BackgroundTransparency = 1
	row.AnchorPoint = Vector2.new(0.5, 0.5)
	row.Position = UDim2.fromScale(0.5, 0.52)
	row.Size = UDim2.new(0.95, 0, 0.5, 0)
	row.Parent = frame
	local layout = Instance.new("UIListLayout")
	layout.FillDirection = Enum.FillDirection.Horizontal
	layout.HorizontalAlignment = Enum.HorizontalAlignment.Center
	layout.VerticalAlignment = Enum.VerticalAlignment.Center
	layout.Padding = UDim.new(0, 24)
	layout.Parent = row

	for _, card in cards do
		local btn = Instance.new("TextButton")
		btn.Size = UDim2.new(0, 220, 0, 300)
		btn.BackgroundColor3 = Color3.fromRGB(35, 38, 52)
		btn.BorderSizePixel = 0
		btn.Text = ""
		btn.AutoButtonColor = true
		btn.Parent = row
		local constraint = Instance.new("UISizeConstraint") -- shrink on phones
		constraint.MaxSize = Vector2.new(220, 300)
		constraint.MinSize = Vector2.new(110, 150)
		constraint.Parent = btn
		local corner = Instance.new("UICorner")
		corner.CornerRadius = UDim.new(0, 14)
		corner.Parent = btn
		local stroke = Instance.new("UIStroke")
		stroke.Color = Color3.fromRGB(255, 196, 64)
		stroke.Thickness = 2
		stroke.Parent = btn

		mkLabel(btn, {
			Position = UDim2.new(0.5, 0, 0, 14),
			AnchorPoint = Vector2.new(0.5, 0),
			Size = UDim2.new(0.9, 0, 0.25, 0),
			TextScaled = true,
			TextWrapped = true,
			Text = card.name,
			TextColor3 = Color3.fromRGB(255, 196, 64),
		})
		mkLabel(btn, {
			Position = UDim2.new(0.5, 0, 0.32, 0),
			AnchorPoint = Vector2.new(0.5, 0),
			Size = UDim2.new(0.85, 0, 0.62, 0),
			TextSize = 17,
			TextWrapped = true,
			Font = Enum.Font.Gotham,
			TextYAlignment = Enum.TextYAlignment.Top,
			Text = card.desc,
		})

		btn.MouseButton1Click:Connect(function()
			playerAction:FireServer("pick", card.id)
			clearOverlay()
		end)
	end

	local timer = mkLabel(frame, {
		Position = UDim2.new(0.5, 0, 0.85, 0),
		AnchorPoint = Vector2.new(0.5, 0.5),
		Size = UDim2.new(0.5, 0, 0, 30),
		TextSize = 20,
		Text = "",
	})
	task.spawn(function()
		local deadline = os.clock() + pickTime
		while overlay == frame do
			local left = math.max(0, deadline - os.clock())
			timer.Text = string.format("Auto-pick in %ds", math.ceil(left))
			if left <= 0 then
				break
			end
			task.wait(0.25)
		end
	end)
end

-- ============================================================ Server events

gameEvent.OnClientEvent:Connect(function(kind, ...)
	if kind == "message" then
		local text, duration = ...
		showMessage(text, duration)
	elseif kind == "scores" then
		local list, target = ...
		if #list >= 2 then
			local function side(entry)
				local pips = ""
				for i = 1, target do
					pips ..= (i <= entry.wins) and "●" or "○"
				end
				return entry.name .. "  " .. pips
			end
			scoreLabel.Text = side(list[1]) .. "   ⚔   " .. side(list[2])
			leftPicks.Text = #list[1].upgrades > 0 and table.concat(list[1].upgrades, "\n") or ""
			rightPicks.Text = #list[2].upgrades > 0 and table.concat(list[2].upgrades, "\n") or ""
		else
			scoreLabel.Text = ""
			leftPicks.Text = ""
			rightPicks.Text = ""
		end
	elseif kind == "ammo" then
		drawAmmo(...)
	elseif kind == "stats" then
		myStats = ...
	elseif kind == "blockCD" then
		local cd = ...
		blockReadyAt = os.clock() + cd
		blockTotal = cd
	elseif kind == "knock" then
		-- The server can't move a character this client owns, so it asks us to.
		local v = ...
		local root = getRoot()
		local humanoid = getHumanoid()
		if root and humanoid and humanoid.Health > 0 then
			root.AssemblyLinearVelocity += Vector3.new(v.X, v.Y, 0)
			if v.Y > 0 then
				humanoid:ChangeState(Enum.HumanoidStateType.Freefall)
			end
		end
	elseif kind == "offer" then
		showUpgradeCards(...)
	elseif kind == "offerClear" then
		clearOverlay()
	end
end)

-- ============================================================ Input: shoot, block

local firing = false

task.spawn(function()
	while true do
		if firing then
			playerAction:FireServer("fire", aimPoint)
			task.wait(math.max(1 / myStats.fireRate * 0.5, 0.06))
		else
			task.wait(0.03)
		end
	end
end)

local activeTouch = nil

UserInputService.InputBegan:Connect(function(input, processed)
	if processed then
		return
	end
	if input.UserInputType == Enum.UserInputType.MouseButton1 then
		firing = true
	elseif input.UserInputType == Enum.UserInputType.MouseButton2 or input.KeyCode == Enum.KeyCode.F then
		playerAction:FireServer("block")
	elseif input.UserInputType == Enum.UserInputType.Touch and not activeTouch then
		activeTouch = input
		touchPos = Vector2.new(input.Position.X, input.Position.Y)
		updateAim()
		firing = true
	end
end)

UserInputService.InputChanged:Connect(function(input)
	if input == activeTouch then
		touchPos = Vector2.new(input.Position.X, input.Position.Y)
	end
end)

UserInputService.InputEnded:Connect(function(input)
	if input.UserInputType == Enum.UserInputType.MouseButton1 then
		firing = false
	elseif input == activeTouch then
		activeTouch = nil
		touchPos = nil
		firing = false
	end
end)

-- On-screen block button for touch devices.
if UserInputService.TouchEnabled then
	local btn = Instance.new("TextButton")
	btn.Name = "BlockButton"
	btn.AnchorPoint = Vector2.new(1, 1)
	btn.Position = UDim2.new(1, -24, 1, -110)
	btn.Size = UDim2.fromOffset(84, 84)
	btn.BackgroundColor3 = Color3.fromRGB(60, 120, 190)
	btn.BackgroundTransparency = 0.25
	btn.Text = "BLOCK"
	btn.TextColor3 = Color3.new(1, 1, 1)
	btn.Font = Enum.Font.GothamBold
	btn.TextSize = 16
	btn.Parent = gui
	local corner = Instance.new("UICorner")
	corner.CornerRadius = UDim.new(1, 0)
	corner.Parent = btn
	btn.Activated:Connect(function()
		playerAction:FireServer("block")
	end)
end

-- ============================================================ Input: jumping

local airJumpsUsed = 0
local lastJumpAt = 0

local function isGrounded(humanoid)
	return humanoid.FloorMaterial ~= Enum.Material.Air
end

local function tryJump()
	local humanoid = getHumanoid()
	if not humanoid or humanoid.Health <= 0 then
		return
	end
	if isGrounded(humanoid) then
		humanoid.Jump = true
	elseif airJumpsUsed < myStats.jumps - 1 and os.clock() - lastJumpAt > 0.25 then
		airJumpsUsed += 1
		lastJumpAt = os.clock()
		humanoid:ChangeState(Enum.HumanoidStateType.Jumping)
	end
end

-- Reset air jumps on landing; remember when we last left the ground.
RunService.Heartbeat:Connect(function()
	local humanoid = getHumanoid()
	if humanoid and isGrounded(humanoid) then
		airJumpsUsed = 0
	end
end)

local function hookJumpTiming(char)
	local humanoid = char:WaitForChild("Humanoid")
	airJumpsUsed = 0
	humanoid.StateChanged:Connect(function(_, new)
		if new == Enum.HumanoidStateType.Jumping then
			lastJumpAt = os.clock()
		end
	end)
end
if player.Character then
	task.spawn(hookJumpTiming, player.Character)
end
player.CharacterAdded:Connect(hookJumpTiming)

-- Space / the mobile jump button (the Humanoid handles the ground jump itself).
UserInputService.JumpRequest:Connect(function()
	local humanoid = getHumanoid()
	if humanoid and not isGrounded(humanoid) then
		tryJump()
	end
end)

-- W / Up would push the character out of the 2D plane, so they jump instead; S / Down do nothing.
ContextActionService:BindActionAtPriority("Rounds2DKeys", function(_, state, input)
	if state == Enum.UserInputState.Begin and (input.KeyCode == Enum.KeyCode.W or input.KeyCode == Enum.KeyCode.Up) then
		tryJump()
	end
	return Enum.ContextActionResult.Sink
end, false, Enum.ContextActionPriority.High.Value, Enum.KeyCode.W, Enum.KeyCode.S, Enum.KeyCode.Up, Enum.KeyCode.Down)
