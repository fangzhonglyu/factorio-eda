-- Replicate the imported assembler configuration under saturation to sample
-- enough independent rolls. This measures item proportions, not factory throughput.
local case = helpers.json_to_table(require("case"))
local function prepare()
    local surface, force = game.surfaces[1], game.forces.player
    for _, recipe in pairs(force.recipes) do recipe.enabled = true end
    for _, tier in ipairs(case.tiers) do
        if tier ~= "normal" then force.unlock_quality(tier) end
    end
    local inv = game.create_inventory(1)
    assert(inv[1].import_stack(case.blueprint) == 0)
    local original = inv[1].get_blueprint_entities()[1]
    assert(original.recipe == "copper-cable")
    local request = original.items[1]
    surface.request_to_generate_chunks({0,0},3)
    surface.force_generate_chunk_requests()
    local tiles = {}
    for x=-4,65 do for y=-4,70 do
        tiles[#tiles+1] = {position={x,y},name="grass-1"}
    end end
    surface.set_tiles(tiles)
    storage.machines, storage.counts, storage.tick = {}, {}, 0
    for i=1,100 do
        local x,y = (i%10)*6, math.floor(i/10)*6
        local e = surface.create_entity{name=original.name,quality=original.quality,
            force=force,position={x=x+0.5,y=y+0.5}}
        surface.create_entity{name="medium-electric-pole",force=force,position={x=x+2.5,y=y+0.5}}
        local power = surface.create_entity{name="electric-energy-interface",force=force,position={x=x+4,y=y+2}}
        power.electric_buffer_size, power.power_production, power.power_usage = 100000000, 1000000, 0
        e.set_recipe(original.recipe,original.recipe_quality or "normal")
        local count = #request.items.in_inventory
        assert(e.get_module_inventory().insert{name=request.id.name,
            quality=request.id.quality,count=count} == count)
        storage.machines[i] = e
    end
    inv.destroy()
end

script.on_event(defines.events.on_tick,function()
    if not storage.counts then prepare() end
    storage.tick = storage.tick+1
    if storage.tick % 10 ~= 1 then return end
    for _,e in pairs(storage.machines) do
        e.get_inventory(defines.inventory.assembling_machine_input).insert{name="copper-plate",count=10}
        local inv = e.get_output_inventory()
        for _,item in pairs(inv.get_contents()) do
            assert(item.name == "copper-cable")
            storage.counts[item.quality] = (storage.counts[item.quality] or 0)+item.count
        end
        inv.clear()
    end
    if storage.tick == 3601 then
        helpers.write_file("measurements.json",helpers.table_to_json(storage.counts),false)
    end
end)
