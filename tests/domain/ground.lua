-- Test table for one card (ground.py): records which functions of its script run, what its conditions
-- look for without finding it, and makes things happen to the card at the start of each Main Phase.
Ground={reached={},missing={},turn=0}
local G=Ground

function GroundReach(n)
	G.reached[n]=true
end

-- Finds a card that a failed search would have accepted, wherever it is
local function look(f,s,o,n,...)
	if type(f)~="function" or G.searches>60 then return end
	G.searches=G.searches+1
	local found=0
	for c in Duel.GetFieldGroup(0,0xff,0xff):Iter() do
		local ok,res=pcall(f,c,...)
		if ok and res then
			G.missing[#G.missing+1]=("%d,%d,%d"):format(s or 0,o or 0,c:GetOriginalCode())
			found=found+1
			if found>=3 then return end
		end
	end
end
G.searches=0
function G.IsExistingMatchingCard(f,tp,s,o,n,ex,...)
	local res=Duel.IsExistingMatchingCard(f,tp,s,o,n,ex,...)
	if not res then look(f,s,o,n,...) end
	return res
end
function G.IsExistingTarget(f,tp,s,o,n,ex,...)
	local res=Duel.IsExistingTarget(f,tp,s,o,n,ex,...)
	if not res then look(f,s,o,n,...) end
	return res
end
function G.GetMatchingGroup(f,tp,s,o,ex,...)
	local res=Duel.GetMatchingGroup(f,tp,s,o,ex,...)
	if #res==0 then look(f,s,o,1,...) end
	return res
end
function G.GetMatchingGroupCount(f,tp,s,o,ex,...)
	local res=Duel.GetMatchingGroupCount(f,tp,s,o,ex,...)
	if res==0 then look(f,s,o,1,...) end
	return res
end

-- Last resort (loose duels): the conditions of the card count as met, and the events its effects
-- wait for are announced
G.effects={}
function Effect.GroundCondition(e,f)
	if not G.loose or type(f)~="function" then return e:SetCondition(f) end
	return e:SetCondition(function(e,...)
		local res=f(e,...)
		if res then return res end
		return e:IsHasType(EFFECT_TYPE_ACTIONS) and not e:IsHasType(EFFECT_TYPE_CONTINUOUS) and select("#",...)>=8
	end)
end
local made=setmetatable({},{__mode="k"})
local function remember(e)
	G.effects[#G.effects+1]=e
	local chain=Duel.GetCurrentChain()
	made[e]=chain>0 and Duel.GetChainInfo(0,CHAININFO_CHAIN_ID) or 0
	if made[e] and made[e]>0 then
		local te=Duel.GetChainInfo(0,CHAININFO_TRIGGERING_EFFECT)
		if not te or te:GetHandler():GetOriginalCode()~=G.code then made[e]=-1 end
	end
	return e
end
function Effect.GroundCode(e,code)
	remember(e)
	return e:SetCode(code)
end
function Group.GroundClone(g) return g:Clone() end
function Effect.GroundClone(e)
	local c=e:Clone()
	return remember(c)
end
local BATTLE={[EVENT_ATTACK_ANNOUNCE]=true,[EVENT_BE_BATTLE_TARGET]=true,[EVENT_BATTLE_START]=true,[EVENT_BATTLE_CONFIRM]=true,
	[EVENT_PRE_DAMAGE_CALCULATE]=true,[EVENT_PRE_BATTLE_DAMAGE]=true,[EVENT_BATTLED]=true,[EVENT_BATTLE_DESTROYING]=true,
	[EVENT_BATTLE_DESTROYED]=true,[EVENT_DAMAGE_STEP_END]=true,[EVENT_BATTLE_DAMAGE]=true,[EVENT_ATTACK_DISABLED]=true,
	[EVENT_FREE_CHAIN]=true,[EVENT_ADJUST]=true,[EVENT_BREAK_EFFECT]=true,[EVENT_TURN_END]=true,
	[EVENT_CHAINING]=true,[EVENT_CHAIN_SOLVING]=true,[EVENT_CHAIN_SOLVED]=true,[EVENT_CHAIN_ACTIVATING]=true,[EVENT_CHAIN_END]=true,
	[EVENT_CHAIN_NEGATED]=true,[EVENT_CHAIN_DISABLED]=true}
local function announce(e,tp)
	local others=Duel.GetMatchingGroup(Card.IsMonster,tp,LOCATION_MZONE|LOCATION_GRAVE,LOCATION_MZONE|LOCATION_GRAVE,nil)
	for _,te in ipairs(G.effects) do
		if not te:IsDeleted() and te:IsHasType(EFFECT_TYPE_ACTIONS) and not te:IsHasType(EFFECT_TYPE_CONTINUOUS) then
			local code,c=te:GetCode(),te:GetHandler()
			if code and code>=1000 and code<0x20000000 and not BATTLE[code] and code&0xf000==0 and c and c:GetOriginalCode()==G.code then
				local rp=(G.turn//4)%2==0 and tp or 1-tp
				if te:IsHasType(EFFECT_TYPE_SINGLE) then
					Duel.RaiseSingleEvent(c,code,e,REASON_EFFECT,rp,tp,100)
				elseif #others>0 then
					Duel.RaiseEvent(others:RandomSelect(tp,math.min(2,#others)),code,e,REASON_EFFECT,rp,(G.turn//4)%3==0 and tp or 1-tp,100)
				end
			end
		end
	end
end

local SUMMON={{TYPE_FUSION,SUMMON_TYPE_FUSION,REASON_FUSION},{TYPE_SYNCHRO,SUMMON_TYPE_SYNCHRO,REASON_SYNCHRO},
	{TYPE_XYZ,SUMMON_TYPE_XYZ,REASON_XYZ},{TYPE_LINK,SUMMON_TYPE_LINK,REASON_LINK},{TYPE_RITUAL,SUMMON_TYPE_RITUAL,REASON_RITUAL}}
local function kind(c)
	for _,k in ipairs(SUMMON) do
		if c:IsOriginalType(k[1]) then return k[2],k[3] end
	end
	return 0,REASON_SYNCHRO
end
local function mine(locations,f)
	return Duel.GetMatchingGroup(function(c) return c:GetOriginalCode()==G.code and (not f or f(c)) end,0,locations,0,nil):GetFirst()
end
local function monster(c) return c:IsMonster() end
local MATERIAL={REASON_FUSION,REASON_SYNCHRO,REASON_XYZ,REASON_LINK,REASON_RITUAL}

G.events={
	function(e,tp) -- Summoned the way its type is
		local c=mine(LOCATION_HAND|LOCATION_DECK|LOCATION_EXTRA|LOCATION_GRAVE|LOCATION_REMOVED,function(c) return c:IsOriginalType(TYPE_MONSTER) end)
		if c and Duel.GetLocationCount(tp,LOCATION_MZONE)>0 then
			c:SetStatus(STATUS_PROC_COMPLETE,true)
			Duel.SpecialSummon(c,(kind(c)),tp,tp,true,true,POS_FACEUP_ATTACK)
			if c:IsType(TYPE_XYZ) then
				local g=Duel.GetMatchingGroup(function(m) return m:IsMonster() and not m:IsType(TYPE_TOKEN) end,tp,LOCATION_GRAVE,0,nil):Sub(Group.FromCards(c))
				if g then Duel.Overlay(c,g:RandomSelect(tp,math.min(3,#g))) end
			end
		end
	end,
	function(e,tp) -- destroyed by an opponent's effect
		local c=mine(LOCATION_ONFIELD) or mine(LOCATION_HAND)
		if c then Duel.Destroy(c,REASON_EFFECT,LOCATION_GRAVE,1-tp) end
	end,
	function(e,tp) -- used as material
		local c=mine(LOCATION_MZONE) or mine(LOCATION_HAND)
		if c then
			local r=MATERIAL[(G.turn+G.variant)%#MATERIAL+1]
			local user=Duel.GetMatchingGroup(Card.IsFaceup,tp,LOCATION_MZONE,0,c):GetFirst() or c
			c:SetReasonCard(user)
			Duel.SendtoGrave(c,REASON_MATERIAL|r)
			Duel.RaiseSingleEvent(c,EVENT_BE_MATERIAL,e,r,tp,tp,0)
			Duel.RaiseEvent(c,EVENT_BE_MATERIAL,e,r,tp,tp,0)
		end
	end,
	function(e,tp) -- discarded
		local c=mine(LOCATION_HAND) or mine(LOCATION_DECK)
		if c then Duel.SendtoGrave(c,c:IsLocation(LOCATION_HAND) and REASON_EFFECT|REASON_DISCARD or REASON_EFFECT) end
	end,
	function(e,tp) -- banished
		local c=mine(LOCATION_ONFIELD) or mine(LOCATION_GRAVE|LOCATION_HAND)
		if c then Duel.Remove(c,POS_FACEUP,REASON_EFFECT) end
	end,
	function(e,tp) -- added to the hand
		local c=mine(LOCATION_GRAVE|LOCATION_REMOVED|LOCATION_DECK)
		if c then Duel.SendtoHand(c,nil,REASON_EFFECT) end
	end,
	function(e,tp) -- Tributed
		local c=mine(LOCATION_MZONE) or mine(LOCATION_HAND,monster)
		if c then Duel.Release(c,REASON_EFFECT) end
	end,
	function(e,tp) -- set, or turned over
		local c=mine(LOCATION_MZONE)
		if c and c:IsCanTurnSet() then Duel.ChangePosition(c,POS_FACEDOWN_DEFENSE)
		elseif c then Duel.ChangePosition(c,POS_FACEUP_DEFENSE,0,POS_FACEUP_ATTACK,POS_FACEUP_ATTACK)
		else
			c=mine(LOCATION_HAND|LOCATION_GRAVE|LOCATION_DECK)
			if c and c:IsSSetable() then
				Duel.SSet(tp,c)
				c:SetStatus(STATUS_SET_TURN,false)
			end
		end
	end,
	function(e,tp) -- flipped face-up
		local c=mine(LOCATION_MZONE)
		if c and c:IsFacedown() then Duel.ChangePosition(c,POS_FACEUP_DEFENSE) end
	end,
	function(e,tp) -- damage and recovery on both sides
		Duel.Damage(tp,300,REASON_EFFECT)
		Duel.Damage(1-tp,300,REASON_EFFECT)
		Duel.Recover(tp,200,REASON_EFFECT)
	end,
	function(e,tp) -- draws outside the Draw Phase
		Duel.Draw(tp,1,REASON_EFFECT)
		Duel.Draw(1-tp,1,REASON_EFFECT)
	end,
	function(e,tp) -- counters
		local c=mine(LOCATION_ONFIELD)
		if c and c:IsFaceup() then
			for _,ct in ipairs(G.counters) do
				if c:IsCanAddCounter(ct,3) then c:AddCounter(ct,3) end
			end
		end
	end,
	function(e,tp) -- returned to the Deck
		local c=mine(LOCATION_ONFIELD) or mine(LOCATION_GRAVE)
		if c then Duel.SendtoDeck(c,nil,SEQ_DECKSHUFFLE,REASON_EFFECT) end
	end,
	function(e,tp) -- an opponent takes control
		local c=mine(LOCATION_MZONE)
		if c and c:IsControlerCanBeChanged() then Duel.GetControl(c,1-tp,PHASE_END,1) end
	end,
	function(e,tp) -- equipped
		local c=mine(LOCATION_MZONE)
		local g=Duel.GetMatchingGroup(function(m) return m:IsType(TYPE_EQUIP) and m:IsSpell() end,tp,LOCATION_DECK|LOCATION_GRAVE|LOCATION_HAND,0,nil)
		if c and c:IsFaceup() and #g>0 and Duel.GetLocationCount(tp,LOCATION_SZONE)>0 then Duel.Equip(tp,g:GetFirst(),c) end
	end,
}

function G.Start(code,variant,order,counters)
	G.code,G.variant,G.counters=code,variant,counters
	local e=Effect.GlobalEffect()
	e:SetType(EFFECT_TYPE_FIELD+EFFECT_TYPE_CONTINUOUS)
	e:SetCode(EVENT_PHASE+PHASE_STANDBY)
	e:SetCountLimit(1)
	e:SetOperation(function(e,tp)
		G.turn=G.turn+1
		local n=order[G.turn]
		if n and n>0 then G.events[n](e,tp) end
		if G.loose then announce(e,tp) end
	end)
	Duel.RegisterEffect(e,0)
end

-- Which seats' cards or players each lasting effect of the card reaches now:
-- SCAN number code (F field, P player, S on one card) (0 continuous, else the chain it was made in) seats
local said={}
function G.Scan(seats)
	for n,e in ipairs(G.effects) do
		if not e:IsDeleted() and not e:IsHasType(EFFECT_TYPE_ACTIONS) and made[e]>=0 then
			local code,kind,reach=e:GetCode(),nil,{}
			if code and code>0 and code<1000 then
				if e:IsHasType(EFFECT_TYPE_SINGLE) then
					local c=e:GetHandler()
					if made[e]>0 and c and c:IsOnField() then kind="S" reach[1]=c:GetControler() end
				elseif e:IsHasType(EFFECT_TYPE_FIELD) then
					if e:IsHasProperty(EFFECT_FLAG_PLAYER_TARGET) then
						kind="P"
						for _,p in ipairs(seats) do
							for _,pe in ipairs({Duel.GetPlayerEffect(p,code)}) do
								if pe==e then reach[#reach+1]=p break end
							end
						end
					else
						kind="F"
						for _,p in ipairs(seats) do
							for c in Duel.GetFieldGroup(p,LOCATION_MZONE,0):Iter() do
								local hit=false
								for _,ce in ipairs({c:GetCardEffect(code)}) do
									if ce==e then hit=true break end
								end
								if hit then reach[#reach+1]=p break end
							end
						end
					end
				end
			end
			if kind and #reach>0 then
				local line=("SCAN %d %d %s %d %s"):format(n,code,kind,made[e],table.concat(reach," "))
				if not said[line] then said[line]=true Debug.Message(line) end
			end
		end
	end
end

function G.Report()
	local out={}
	for n in pairs(G.reached) do out[#out+1]=n end
	Debug.Message("REACHED "..table.concat(out," "))
	for i=1,#G.missing,20 do Debug.Message("MISSING "..table.concat(G.missing," ",i,math.min(i+19,#G.missing))) end
end
