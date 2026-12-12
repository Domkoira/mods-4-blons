--!nonstrict
-- Practice bot: a stand-in opponent used when only one real player is in the
-- server. It is a plain table shaped like a Player (DisplayName, Character,
-- LoadCharacter) so the match code can treat it as just another fighter.

local RunService = game:GetService("RunService")

local Bot = {}

local BODY_COLOR = Color3.fromRGB(214, 72, 72)
local TRIM_COLOR = Color3.fromRGB(60, 60, 70)

local function part(model: Model, name: string, size: Vector3, color: Color3, shape: Enum.PartType?): Part
	local p = Instance.new("Part")
	p.Name = name
	p.Size = size
	p.Color = color
	p.Material = Enum.Material.SmoothPlastic
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	if shape then
		p.Shape = shape
	end
	p.Parent = model
	return p
end

local function weld(root: BasePart, other: BasePart, offset: CFrame)
	other.CFrame = root.CFrame * offset
	other.CanCollide = false
	other.Massless = true
	local w = Instance.new("WeldConstraint")
	w.Part0 = root
	w.Part1 = other
	w.Parent = other
end

-- A simple blocky robot with a Humanoid (no animations needed).
local function buildRobot(): Model
	local model = Instance.new("Model")
	model.Name = "Practice Bot"

	local root = part(model, "HumanoidRootPart", Vector3.new(2, 2, 1), BODY_COLOR)
	root.CFrame = CFrame.new(0, 50, 0)

	local head = part(model, "Head", Vector3.new(1.6, 1.6, 1.6), BODY_COLOR, Enum.PartType.Ball)
	weld(root, head, CFrame.new(0, 1.8, 0))

	local visor = part(model, "Visor", Vector3.new(1.2, 0.3, 0.3), Color3.fromRGB(255, 240, 120))
	visor.Material = Enum.Material.Neon
	weld(root, visor, CFrame.new(0, 1.9, -0.7))

	for i, x in { -0.5, 0.5 } do
		local leg = part(model, "Leg" .. i, Vector3.new(0.8, 1.5, 0.8), TRIM_COLOR)
		weld(root, leg, CFrame.new(x, -1.75, 0))
	end

	local humanoid = Instance.new("Humanoid")
	humanoid.RigType = Enum.HumanoidRigType.R15
	humanoid.RequiresNeck = false
	humanoid.HipHeight = 1.5
	humanoid.Parent = model

	model.PrimaryPart = root
	return model
end

local function groundBelow(from: Vector3, depth: number, ignore: { Instance }): boolean
	local params = RaycastParams.new()
	params.FilterType = Enum.RaycastFilterType.Exclude
	params.FilterDescendantsInstances = ignore
	return workspace:Raycast(from, Vector3.new(0, -depth, 0), params) ~= nil
end

function Bot.new()
	local bot = {
		IsBot = true,
		Name = "PracticeBot",
		DisplayName = "Practice Bot",
		UserId = 0,
		Parent = workspace, -- so "still in the game" checks pass
		Character = nil,
		Stopped = false,
		Facing = 1,
	}

	function bot:LoadCharacter()
		if self.Character then
			self.Character:Destroy()
		end
		local model = buildRobot()
		model.Parent = workspace
		pcall(function()
			model.HumanoidRootPart:SetNetworkOwner(nil) -- keep physics on the server
		end)
		self.Character = model
	end

	return bot
end

function Bot.destroy(bot)
	bot.Stopped = true
	if bot.Character then
		bot.Character:Destroy()
		bot.Character = nil
	end
end

-- deps: isActive(bot), getEnemyRoot(bot), getStats(bot), fire(bot, aimPoint),
--       block(bot), incoming(pos, radius, owner)
function Bot.start(bot, deps)
	local acc = 0
	local strafeDir = 1
	local strafeUntil = 0
	local nextJump = 0
	local lastBlockTry = 0
	local conn
	conn = RunService.Heartbeat:Connect(function(dt)
		if bot.Stopped then
			conn:Disconnect()
			return
		end
		local char = bot.Character
		local root = char and char:FindFirstChild("HumanoidRootPart")
		local hum = char and char:FindFirstChildOfClass("Humanoid")
		if not root or not hum or hum.Health <= 0 then
			return
		end

		-- Stay on the 2D plane and face the enemy, every frame.
		local enemyRoot = deps.getEnemyRoot(bot)
		if enemyRoot then
			bot.Facing = (enemyRoot.Position.X >= root.Position.X) and 1 or -1
		end
		local p = root.Position
		root.CFrame = CFrame.new(p.X, p.Y, 0) * CFrame.Angles(0, -math.rad(90) * bot.Facing, 0)
		local v = root.AssemblyLinearVelocity
		if v.Z ~= 0 then
			root.AssemblyLinearVelocity = Vector3.new(v.X, v.Y, 0)
		end

		-- Decisions at 10 Hz.
		acc += dt
		if acc < 0.1 then
			return
		end
		acc = 0

		if not enemyRoot or not deps.isActive(bot) then
			hum:Move(Vector3.zero, false)
			return
		end

		local stats = deps.getStats(bot)
		local now = os.clock()
		local toEnemy = enemyRoot.Position - root.Position
		local dist = math.abs(toEnemy.X)
		local ignore = { char, enemyRoot.Parent, workspace:FindFirstChild("Projectiles") }
		local grounded = hum.FloorMaterial ~= Enum.Material.Air

		-- Movement: hold a mid-range distance and strafe around it.
		local moveDir = 0
		if dist > 44 then
			moveDir = bot.Facing
		elseif dist < 22 then
			moveDir = -bot.Facing
		else
			if now > strafeUntil then
				strafeDir = ({ -1, 0, 1 })[math.random(3)]
				strafeUntil = now + 0.6 + math.random() * 1.4
			end
			moveDir = strafeDir
		end

		-- Don't walk off ledges into the void; hop short gaps instead.
		if moveDir ~= 0 and grounded then
			local ahead = root.Position + Vector3.new(moveDir * 4, 0, 0)
			if not groundBelow(ahead, 12, ignore) then
				local farther = root.Position + Vector3.new(moveDir * 16, 0, 0)
				if groundBelow(farther, 40, ignore) then
					hum.Jump = true
				else
					moveDir = 0
				end
			end
		end
		hum:Move(Vector3.new(moveDir, 0, 0), false)

		-- Jump to reach a higher enemy, or just to be annoying.
		if grounded and now > nextJump and (toEnemy.Y > 7 or math.random() < 0.05) then
			hum.Jump = true
			nextJump = now + 1.2
		end

		-- Aim with lead and bullet-drop compensation, plus some human-ish error.
		local origin = root.Position
		local d3 = (enemyRoot.Position - origin).Magnitude
		local flight = d3 / stats.bulletSpeed
		local evel = enemyRoot.AssemblyLinearVelocity
		local lead = Vector3.new(evel.X, 0, 0) * flight * 0.7
		local drop = 0.5 * stats.bulletGravity * flight * flight
		local err = 1 + d3 * 0.05
		local aim = enemyRoot.Position
			+ lead
			+ Vector3.new((math.random() - 0.5) * 2 * err, (math.random() - 0.5) * 2 * err + drop, 0)

		-- Only shoot when there's a clear line (or rarely anyway, for ricochets).
		local params = RaycastParams.new()
		params.FilterType = Enum.RaycastFilterType.Exclude
		params.FilterDescendantsInstances = ignore
		local blocked = workspace:Raycast(origin, enemyRoot.Position - origin, params) ~= nil
		if d3 < 90 and (not blocked or math.random() < 0.12) and math.random() < 0.7 then
			deps.fire(bot, aim)
		end

		-- Block bullets that are about to hit.
		if now - lastBlockTry > 0.25 then
			lastBlockTry = now
			if deps.incoming(root.Position, 20, bot) and math.random() < 0.6 then
				deps.block(bot)
			end
		end
	end)
end

return Bot
