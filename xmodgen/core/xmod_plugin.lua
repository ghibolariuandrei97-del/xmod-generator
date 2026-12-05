local spr_index, model_ok = {}, false

xmod.on("precache", function()
  model_ok = xmod.precache.model(MODEL) > 0
  for i, s in ipairs(SPRITES) do spr_index[i] = xmod.precache.model(s) end
end)

local function holding(id)
  return xmod.player.connected(id) and xmod.player.alive(id) and xmod.ent.get(id, "viewmodel") == MODEL
end

-- model-space point -> world point (view models: relative to the eye and the view angles)
local function world_point(id, p)
  local ox, oy, oz = xmod.player.origin(id)
  local pitch, yaw = 0, 0
  if IS_VIEW then
    local _, _, vz = xmod.ent.get(id, "view_ofs")
    oz = oz + vz
    pitch, yaw = xmod.player.view_angles(id)
  else
    local _, ay = xmod.ent.get(id, "angles")
    yaw = ay
  end
  local cp, sp = math.cos(math.rad(pitch)), math.sin(math.rad(pitch))
  local cy, sy = math.cos(math.rad(yaw)), math.sin(math.rad(yaw))
  local fx, fy, fz = cp * cy, cp * sy, -sp          -- forward
  local lx, ly = -sy, cy                            -- left
  local ux, uy, uz = sp * cy, sp * sy, cp           -- up
  return ox + fx * p[1] + lx * p[2] + ux * p[3],
         oy + fy * p[1] + ly * p[2] + uy * p[3],
         oz + fz * p[1] + uz * p[3]
end

local function show(id, f)
  local si = spr_index[f.spr]
  if not si or si == 0 then return end
  local x, y, z = world_point(id, f.pos)
  if IS_VIEW then   -- only the holder sees his own view model, so only he gets its effects
    if xmod.player.is_bot(id) then return end
    xmod.msg.begin(xmod.msg.ONE_UNRELIABLE, xmod.msg.TEMPENTITY, nil, nil, nil, id)
  else
    xmod.msg.begin(xmod.msg.PVS, xmod.msg.TEMPENTITY, x, y, z)
  end
  xmod.msg.byte(17)                                 -- TE_SPRITE
  xmod.msg.coord(x); xmod.msg.coord(y); xmod.msg.coord(z)
  xmod.msg.short(si); xmod.msg.byte(f.scale); xmod.msg.byte(f.bright)
  xmod.msg.finish()
end

local function fire(id, when)
  for _, f in ipairs(FX) do if f.on == when then show(id, f) end end
end

if WEAPON then
  xmod.on("ham:item_deploy:" .. WEAPON .. ":post", function(wpn)
    local id = xmod.ent.get(wpn, "owner")
    if not model_ok or id < 1 or id > xmod.maxplayers() or not xmod.player.connected(id) then return end
    xmod.ent.set(id, "viewmodel", MODEL)
    fire(id, "draw")
  end)
  local function on_attack(wpn)
    local id = xmod.ent.get(wpn, "owner")
    if id >= 1 and id <= xmod.maxplayers() and holding(id) then fire(id, "attack") end
  end
  xmod.on("ham:weapon_primaryattack:" .. WEAPON .. ":post", on_attack)
  xmod.on("ham:weapon_secondaryattack:" .. WEAPON .. ":post", on_attack)
end

local has_loop = false
for _, f in ipairs(FX) do if f.on == "loop" then has_loop = true end end
if has_loop then
  xmod.timer.every(LOOP_EVERY, function()
    for _, id in ipairs(xmod.player.all()) do if holding(id) then fire(id, "loop") end end
  end)
end

-- other plugins can play the effects:  xmod.call("NAME.fx", id, "attack"|"draw"|"loop"|"manual")
xmod.export("NAME.fx", function(id, when) if holding(id) then fire(id, when or "manual") end end)
