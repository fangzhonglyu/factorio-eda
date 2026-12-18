-- The headless fixture and optional demo share this setup. Supply land,
-- rich ore and one external power feed. All production entities come from the string.
local spec = helpers.json_to_table(require("case"))
local function resources()
    local remaining = {}
    for i, p in ipairs(spec.patches) do
        local total = 0
        local area = {{p.x, p.y}, {p.x + p.width, p.y + p.height}}
        for _, e in pairs(game.surfaces[1].find_entities_filtered{area=area, name=p.name, type="resource"}) do
            total = total + e.amount
        end
        remaining[i] = total
    end
    return remaining
end

local function setup()
    local s, force = game.surfaces[1], game.forces.player
    for _, quality in ipairs(spec.qualities) do
        if quality ~= "normal" then force.unlock_quality(quality) end
    end
    for _, recipe in pairs(force.recipes) do recipe.enabled = true end
    local radius = math.max(spec.width, spec.height) + 12
    s.request_to_generate_chunks({0, 0}, math.ceil(radius/32))
    s.force_generate_chunk_requests()
    for _, e in pairs(s.find_entities_filtered{area={{-radius,-radius},{radius,radius}}}) do
        if e.valid and e.type ~= "character" then e.destroy() end
    end
    for x=-radius,radius do
        local tiles = {}
        for y=-radius,radius do tiles[#tiles+1] = {name="grass-1", position={x,y}} end
        s.set_tiles(tiles)
    end
    local inv = game.create_inventory(1)
    local stack = inv[1]
    assert(stack.import_stack(spec.blueprint) == 0, "Blueprint import failed or lost data")
    local imported = stack.get_blueprint_entities()
    assert(#imported == #spec.entities, "Imported count mismatch")
    local function place(x,y)
        return stack.build_blueprint{surface=s, force=force, position={x,y}, skip_fog_of_war=true}
    end
    -- Probe the engine's cursor anchor, which varies with the layout bounds.
    -- Drills may be omitted on bare ground. Tagging the other ghosts preserves identity.
    for i,_ in ipairs(imported) do stack.set_blueprint_entity_tag(i,"eda_index",i) end
    local dx, dy
    for _, ghost in pairs(place(0,0)) do
        local before = imported[ghost.tags.eda_index].position
        dx, dy = before.x - ghost.position.x, before.y - ghost.position.y
        ghost.destroy()
    end
    assert(dx, "No placeable entity to establish blueprint origin")
    for _, p in ipairs(spec.patches) do
        for x=p.x,p.x+p.width-1 do for y=p.y,p.y+p.height-1 do
            assert(s.create_entity{name=p.name,amount=100000,position={x+0.5,y+0.5}},
                   "Cannot seed "..p.name)
        end end
    end
    local ghosts = place(dx,dy)
    assert(#ghosts == #spec.entities, "Placed "..#ghosts.." of "..#spec.entities.." ghosts")
    local poles = {}
    storage.buildings, storage.deaths = {}, 0
    for _, ghost in pairs(ghosts) do
        local original = spec.entities[ghost.tags.eda_index]
        local _, e = ghost.silent_revive()
        assert(e and e.valid, "Could not revive "..original.name)
        assert(e.name == original.name and e.position.x == original.position.x
               and e.position.y == original.position.y, "Misplaced "..original.name)
        if e.type == "transport-belt" or e.type == "underground-belt" or e.type == "splitter" or
           e.type == "mining-drill" or e.type == "inserter" then
            assert(e.direction == original.direction, "Wrong direction for "..original.name)
        end
        if original.type then
            assert(e.belt_to_ground_type == original.type, "Wrong underground belt endpoint")
        end
        if original.use_filters then
            assert(e.use_filters, "Inserter filters disabled")
            for _, expected in ipairs(original.filters) do
                local actual = e.get_filter(expected.index)
                assert(actual and actual.name == expected.name and actual.quality == expected.quality
                       and actual.comparator == "=", "Wrong material or quality filter")
            end
        end
        assert(e.quality.name == (original.quality or "normal"), "Wrong machine quality")
        if original.recipe then
            local recipe, quality = e.get_recipe()
            assert(recipe and recipe.name == original.recipe, "Lost assembling recipe")
            assert(quality.name == (original.recipe_quality or "normal"), "Wrong recipe quality")
        end
        if original.items then
            -- Ghost revival creates item requests. Fulfill the exact imported module requests.
            local request = imported[original.entity_number].items[1]
            local item, count = request.id, #request.items.in_inventory
            local want = original.items[1]
            assert(item.name == want.id.name and (item.quality or "normal") == want.id.quality
                and count == #want.items.in_inventory, "Wrong module request")
            local inventory = e.get_module_inventory()
            assert(inventory.insert{name=item.name,quality=item.quality,count=count} == count,
                   "Could not install modules")
        end
        if e.type == "electric-pole" then poles[#poles+1]=e end
        if e.type == "assembling-machine" or e.type == "furnace" or e.type == "mining-drill" then
            storage.buildings[#storage.buildings+1]=e
        end
    end
    inv.destroy()
    if spec.layout_only then
        helpers.write_file("measurements.json", helpers.table_to_json({built=#ghosts}), false)
        storage.finished = true
        return
    end
    local function connect(pole)
        local pos = s.find_non_colliding_position("electric-energy-interface", pole.position, 3, 0.5)
        if pos then
            local power = s.create_entity{name="electric-energy-interface",position=pos,force=force}
            if power.electric_network_id == pole.electric_network_id then
                power.electric_buffer_size = 1000000000
                power.power_production = 100000000
                power.power_usage = 0
                return true
            end
            power.destroy()
        end
        return false
    end
    local powered = false
    for _,pole in ipairs(poles) do
        if connect(pole) then powered=true break end
    end
    -- Dense cells can leave no room for the fixture's 2x2 power source.
    -- Keep the temporary supply pole's entire coverage outside the cell.
    if not powered and #poles > 0 then
        for _,pole in ipairs(poles) do
            local x,y = pole.position.x,pole.position.y
            for _,pos in ipairs({{x,-3.5},{x,spec.height+3.5},{-3.5,y},{spec.width+3.5,y}}) do
                if (x-pos[1])^2 + (y-pos[2])^2 <= 81 then
                    local external = s.create_entity{name="medium-electric-pole",position=pos,force=force}
                    if external.electric_network_id == pole.electric_network_id and connect(external) then
                        powered=true
                        break
                    end
                    external.destroy()
                end
            end
            if powered then break end
        end
    end
    assert(#poles == 0 or powered, "No space to connect the external power feed")
    storage.lines, storage.inputs, storage.inserted, storage.credit = {}, {}, {}, {}
    for i,t in ipairs(spec.feeds) do
        local belt = s.find_entities_filtered{position={t.x+0.5,t.y+0.5},type="transport-belt"}[1]
        assert(belt, "External input requires a surface belt")
        storage.lines[i] = belt.get_transport_line(t.lane)
        storage.inserted[i],storage.credit[i] = 0,0
    end
    storage.sinks, storage.counts, storage.samples = {}, {}, {}
    for i,t in ipairs(spec.targets) do
        local sink = s.find_entities_filtered{position={t.x+0.5,t.y+0.5},
            type={"transport-belt","container","logistic-container","underground-belt"}}[1]
        assert(sink, "No sink at terminal "..i)
        storage.sinks[i],storage.counts[i] = sink,0
    end
    storage.elapsed, storage.draws = 0, {}
    storage.previous = resources()
end

if spec.demo then
    require("demo").start(spec,setup)
    return
end

script.on_event(defines.events.on_entity_died, function(event)
    if event.entity.force == game.forces.player then storage.deaths=(storage.deaths or 0)+1 end
end)

local function snapshot()
    if not spec.audit then return end
    local totals = {}
    for _, e in ipairs(storage.buildings) do
        if e.valid then
            local key = e.name.."@"..math.floor(e.position.y)
            local stat = totals[key] or {crafts=0,states={}}
            if e.type ~= "mining-drill" then stat.crafts = stat.crafts + e.products_finished end
            local status=tostring(e.status)
            stat.states[status]=(stat.states[status] or 0)+1
            totals[key]=stat
        end
    end
    storage.history=storage.history or {}
    storage.history[#storage.history+1]=totals
end

script.on_event(defines.events.on_tick, function()
    if storage.finished then return end
    if not storage.elapsed then setup() return end
    storage.elapsed = storage.elapsed + 1
    local tick = storage.elapsed - spec.warmup
    if tick > spec.windows * spec.window then return end
    for i,t in ipairs(spec.feeds) do
        -- Meter each port independently. Blocked belts cannot accumulate a burst.
        local credit = storage.credit[i]+t.per_minute
        if credit >= 3600 and storage.lines[i].insert_at_back{name=t.name, quality=t.quality, count=1} then
            credit = credit - 3600
            if tick > 0 then storage.inserted[i] = storage.inserted[i]+1 end
        end
        storage.credit[i] = math.min(credit,3600)
    end
    for i, sink in ipairs(storage.sinks) do
        local item = {name=spec.targets[i].name,quality=spec.targets[i].quality,count=1000000}
        local removed = 0
        if sink.type == "transport-belt" or sink.type == "underground-belt" then
            local wanted = spec.targets[i].lane
            for lane=wanted or 1,wanted or 2 do
                removed = removed + sink.get_transport_line(lane).remove_item(item)
            end
        else
            removed = sink.remove_item(item)
        end
        if tick > 0 then storage.counts[i] = storage.counts[i] + removed end
    end
    if tick == 0 then storage.previous = resources() snapshot() end
    if tick > 0 and tick % spec.window == 0 then
        snapshot()
        local remaining, draws = resources(), {}
        for i, value in ipairs(remaining) do draws[i] = storage.previous[i] - value end
        storage.previous = remaining
        storage.draws[#storage.draws+1] = draws
        storage.samples[#storage.samples+1] = storage.counts
        storage.inputs[#storage.inputs+1] = storage.inserted
        storage.inserted = {}
        for i,_ in ipairs(spec.feeds) do storage.inserted[i]=0 end
        storage.counts = {}
        for i,_ in ipairs(spec.targets) do storage.counts[i]=0 end
        if #storage.samples == spec.windows then
            local result = {built=#spec.entities, samples=storage.samples, draws=storage.draws, inputs=storage.inputs, deaths=storage.deaths, history=storage.history}
            helpers.write_file("measurements.json", helpers.table_to_json(result), false)
        end
    end
end)
