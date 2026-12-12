--!nonstrict
-- Tracks each fighter's stat sheet (their "build") across a match and applies
-- it to their character whenever they spawn. A "fighter" is either a Player or
-- the practice bot (a plain table), so keys are untyped.

local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Config = require(ReplicatedStorage.Shared.Config)
local Upgrades = require(ReplicatedStorage.Shared.Upgrades)

local PlayerStats = {}

local stats = {}
local upgradeNames = {}

function PlayerStats.reset(fighter)
	stats[fighter] = Config.freshStats()
	upgradeNames[fighter] = {}
end

function PlayerStats.get(fighter)
	if not stats[fighter] then
		PlayerStats.reset(fighter)
	end
	return stats[fighter]
end

function PlayerStats.getUpgradeNames(fighter)
	return upgradeNames[fighter] or {}
end

function PlayerStats.remove(fighter)
	stats[fighter] = nil
	upgradeNames[fighter] = nil
end

function PlayerStats.applyUpgrade(fighter, upgradeId: string): boolean
	local upgrade = Upgrades.byId[upgradeId]
	if not upgrade then
		return false
	end
	upgrade.apply(PlayerStats.get(fighter))
	table.insert(upgradeNames[fighter], upgrade.name)
	return true
end

-- Pushes the stat sheet onto a freshly spawned character.
function PlayerStats.applyToCharacter(fighter, character: Model)
	local s = PlayerStats.get(fighter)
	local humanoid = character:WaitForChild("Humanoid", 5)
	if not humanoid then
		return
	end

	humanoid.MaxHealth = s.maxHealth
	humanoid.Health = s.maxHealth
	humanoid.WalkSpeed = s.moveSpeed
	humanoid.UseJumpPower = true
	humanoid.JumpPower = s.jumpPower
	humanoid.BreakJointsOnDeath = false
	humanoid.DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None -- we draw our own bar

	-- Body scale from shrink/giant cards (R15 rigs expose scale values).
	local scale = s.flags.scale
	if scale and scale ~= 1 then
		local found = false
		for _, valueName in { "BodyHeightScale", "BodyWidthScale", "BodyDepthScale", "HeadScale" } do
			local v = humanoid:FindFirstChild(valueName)
			if v and v:IsA("NumberValue") then
				v.Value *= scale
				found = true
			end
		end
		if not found then
			pcall(function()
				character:ScaleTo(character:GetScale() * scale)
			end)
		end
	end
end

return PlayerStats
