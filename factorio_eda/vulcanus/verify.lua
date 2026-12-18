-- Disposable benchmark. Use the real planet, including its atmosphere and gravity.
local spec=helpers.json_to_table(require("case"))

local function prepare(entities)
    local surface=game.surfaces.vulcanus or game.planets.vulcanus.create_surface()
    surface.peaceful_mode=true
    if not spec.site then surface.generate_with_lab_tiles=true end
    local radius=0
    for _,e in ipairs(entities) do
        radius=math.max(radius,math.abs(e.position.x),math.abs(e.position.y))
    end
    assert(radius<2048,"Blueprint exceeds the Vulcanus test area")
    local center=spec.site and spec.site.center or {0,0}
    local extent=0
    for _,e in ipairs(entities) do
        extent=math.max(extent,math.abs(e.position.x-center[1]),math.abs(e.position.y-center[2]))
    end
    local chunks=math.ceil(extent/32)+2
    surface.request_to_generate_chunks(center,chunks)
    surface.force_generate_chunk_requests()
    if spec.site then
        assert(not spec.site.surfaceSeed or surface.map_gen_settings.seed==spec.site.surfaceSeed,
            "The Vulcanus terrain does not match the selected map")
        local r=extent+6
        local area={{center[1]-r,center[2]-r},{center[1]+r,center[2]+r}}
        -- Clear removable obstructions only. Preserve cliffs and lava, including
        -- the tiles between a pair of underground belt or pipe endpoints.
        for _,e in pairs(surface.find_entities_filtered{area=area,type={"tree","simple-entity"}}) do
            e.destroy()
        end
    end
    -- Exclude production by the player's existing factory from our measurements.
    local force=spec.imported and game.create_force("factorio-eda-test") or game.forces.player
    storage.test_force=force
    -- Unlock recipes without adding infinite productivity research.
    for _,recipe in pairs(force.recipes) do recipe.enabled=true end
    force.technologies["bulk-inserter"].researched=true
    if spec.robots then
        force.technologies["logistic-robotics"].researched=true
        force.technologies["logistic-system"].researched=true
        for i=1,6 do force.technologies["worker-robots-speed-"..i].researched=true end
        for i=1,3 do force.technologies["worker-robots-storage-"..i].researched=true end
    end
    for i=1,7 do force.technologies["inserter-capacity-bonus-"..i].researched=true end
    return surface,force
end

local function supply_power(surface,force,entities)
    local power
    storage.batteries={}
    for _,e in ipairs(entities) do
        if e.type=="solar-panel" then power=e end
        if e.type=="accumulator" then table.insert(storage.batteries,e) end
    end
    if power then
        -- Start uncharged at noon on the test copy. Let the planet's real
        -- day and night cycle run, including through the warm-up period.
        surface.always_day=false
        surface.freeze_daytime=false
        surface.daytime=0
        for _,e in ipairs(storage.batteries) do e.energy=0 end
        storage.power={mode="solar",start="noon",initialMJ=0,dayTicks=surface.ticks_per_day}
        assert(power.electric_network_id,"No connected solar supply")
    else
        -- Feed one pole and exercise the actual wire network in the blueprint.
        for _,e in ipairs(entities) do
            if e.type=="electric-pole" then
                local pos=surface.find_non_colliding_position("electric-energy-interface",e.position,6,0.5)
                if pos then
                    power=surface.create_entity{name="electric-energy-interface",position=pos,force=force}
                    if power and power.electric_network_id then break end
                    if power then power.destroy() power=nil end
                end
            end
        end
        assert(power,"No location for an external power connection")
        power.electric_buffer_size=1000000000
        power.power_production=100000000
        power.power_usage=0
        storage.power={mode="external"}
    end
    for _,e in ipairs(entities) do
        if e.electric_buffer_size or e.type=="electric-pole" or e.type=="solar-panel" then
            assert(power.electric_network_id==e.electric_network_id,
                "Disconnected "..e.name.." at "..e.position.x..", "..e.position.y)
        end
    end
end

local function setup()
    local inv=game.create_inventory(1)
    local stack=inv[1]
    assert(stack.import_stack(spec.blueprint)==0,"Blueprint import failed or lost data")
    local entities=stack.get_blueprint_entities()
    assert(entities and #entities>0,"Blueprint contains no entities")
    local surface,force=prepare(entities)
    for i in ipairs(entities) do stack.set_blueprint_entity_tag(i,"eda_index",i) end
    local function place(x,y)
        return stack.build_blueprint{surface=surface,force=force,position={x,y},skip_fog_of_war=true}
    end
    local center=spec.site and spec.site.center or {0,0}
    local ghosts=place(center[1],center[2])
    if spec.site and #ghosts>0 then
        -- The game centers blueprints on their placement box, which can
        -- differ by a tile from the core center for even-sized buildings.
        local wanted=entities[ghosts[1].tags.eda_index].position
        local shiftX,shiftY=ghosts[1].position.x-wanted.x,ghosts[1].position.y-wanted.y
        if shiftX~=0 or shiftY~=0 then
            for _,ghost in ipairs(ghosts) do ghost.destroy() end
            ghosts=place(center[1]-shiftX,center[2]-shiftY)
        end
    end
    assert(#ghosts==#entities,"Placed "..#ghosts.." of "..#entities.." Vulcanus entities")
    local dx,dy,pad
    local built={}
    storage.robots=0
    storage.machines={}
    for _,ghost in pairs(ghosts) do
        local wanted=entities[ghost.tags.eda_index]
        local _,e,proxy=ghost.silent_revive()
        assert(e and e.valid and e.name==wanted.name,"Failed to build "..wanted.name)
        table.insert(built,e)
        if not dx then
            dx,dy=e.position.x-wanted.position.x,e.position.y-wanted.position.y
            assert(not spec.site or (dx==0 and dy==0),"Factorio shifted the requested Vulcanus site")
        end
        assert(e.position.x==wanted.position.x+dx and e.position.y==wanted.position.y+dy,
            "Misplaced "..wanted.name)
        if e.type=="transport-belt" or e.type=="underground-belt" or e.type=="inserter"
            or e.type=="splitter" then
            assert(e.direction==(wanted.direction or 0),"Wrong direction for "..wanted.name)
        end
        if e.type=="underground-belt" then
            assert(e.belt_to_ground_type==wanted.type,"Wrong underground belt endpoint")
        end
        if e.type=="inserter" and wanted.use_filters then
            assert(e.use_filters,"Inserter filters disabled")
            for _,expected in ipairs(wanted.filters) do
                local actual=e.get_filter(expected.index)
                assert(actual and actual.name==expected.name,"Wrong inserter filter")
            end
        end
        if wanted.recipe then
            local recipe=e.get_recipe()
            assert(recipe and recipe.name==wanted.recipe,"Lost recipe "..wanted.recipe)
            table.insert(storage.machines,e)
        end
        for _,entry in ipairs(wanted.items or {}) do
            local modules=assert(e.get_module_inventory(),"Missing module inventory")
            for _,slot in ipairs(entry.items.in_inventory) do
                local count=slot.count or 1
                assert(modules.insert{name=entry.id.name,quality=entry.id.quality,count=count}==count,
                    "Could not install "..entry.id.name)
            end
        end
        if proxy and proxy.valid then proxy.destroy() end
        if e.type=="cargo-landing-pad" then pad=e end
        if not spec.robots then
            assert(e.type~="roboport" and e.type~="logistic-container",
                "Unexpected robot logistics in a belt factory")
        end
        if e.type=="roboport" then
            storage.robots=storage.robots+e.insert{name="logistic-robot",count=100}
        end
    end
    inv.destroy()
    -- The engine may snap a landing pad onto its grid during import, before
    -- the ghost positions above are read. Check the original pad and its arms.
    if spec.pad then
        assert(pad and pad.position.x==spec.pad.x+dx and pad.position.y==spec.pad.y+dy,
            "Factorio moved the cargo landing pad on import")
        if not spec.robots then
            local unloads={}
            for _,e in ipairs(built) do
                if e.type=="inserter" and e.use_filters
                    and surface.find_entity("cargo-landing-pad",e.pickup_position)==pad then
                    local filter=e.get_filter(1)
                    if filter and surface.find_entities_filtered{
                        position=e.drop_position,type="transport-belt"
                    }[1] then
                        unloads[filter.name]=true
                    end
                end
            end
            for name in pairs(spec.imports) do
                assert(unloads[name],"Missing filtered belt unloader for "..name)
            end
        end
    end
    supply_power(surface,force,built)
    storage.built=#ghosts
    storage.surface=surface
    storage.sources={}
    storage.sinks={}
    storage.belts={}
    local function bind(port,entity,kind,fluid,rate)
        assert(entity,"No "..port.name.." "..kind.." boundary entity")
        local endpoints=kind=="input" and storage.sources or storage.sinks
        local row=endpoints[port.name] or {points={},rate=rate,credit=0,fluid=fluid}
        table.insert(row.points,entity)
        endpoints[port.name]=row
    end
    for _,port in ipairs(spec.ports) do
        local e=surface.find_entity("pipe",{port.x+dx,port.y+dy})
        bind(port,e,port.kind,true,spec.feeds[port.name] or spec.imports[port.name])
    end
    local function item_endpoint(p)
        local pos={p.x+dx,p.y+dy}
        if spec.robots then return surface.find_entity("passive-provider-chest",pos) end
        return assert(surface.find_entities_filtered{position=pos,type="transport-belt"}[1],
            "Missing boundary belt for "..p.name.." at "..p.x..", "..p.y)
    end
    for _,p in ipairs(spec.supplies) do
        local e=item_endpoint(p)
        if spec.robots then
            bind(p,e,"input",false,spec.feeds[p.name])
        else
            local reserve=math.max(math.ceil(p.rate),2*prototypes.item[p.name].stack_size)
            table.insert(storage.belts,{name=p.name,rate=p.rate,belt=e,side=1,credit=0,reserve=reserve})
            storage.initial[p.name]=0
        end
    end
    for name,rate in pairs(spec.imports) do
        if not prototypes.fluid[name] then
            assert(pad,"Missing cargo landing pad for "..name)
            bind({name=name},pad,"input",false,rate)
        end
    end
    for _,p in ipairs(spec.outputs) do
        bind(p,item_endpoint(p),"output",false)
    end
    for name in pairs(spec.feeds) do
        assert(storage.sources[name] or storage.initial[name],"Missing input for "..name)
    end
    for name in pairs(spec.targets) do assert(storage.sinks[name],"Missing output for "..name) end
    storage.counts={}
    storage.samples={}
    storage.elapsed=0
end

local function feed_belts()
    for _,p in ipairs(storage.belts) do
        -- As with chest feeds, preload a startup reserve through the inlet.
        -- It expires after one minute. Never bank a backlog on a blocked belt.
        local credit=p.credit+p.rate
        if credit>=3600 or p.reserve>0 then
            for attempt=1,2 do
                local line=p.belt.get_transport_line(p.side)
                p.side=3-p.side
                if line.insert_at_back{name=p.name,count=1} then
                    if credit>=3600 then
                        credit=credit-3600
                    else
                        p.reserve=p.reserve-1
                        storage.initial[p.name]=storage.initial[p.name]+1
                    end
                    break
                end
            end
        end
        if storage.elapsed==3600 then p.reserve=0 end
        p.credit=math.min(3600,credit)
    end
end

local function flows()
    local force=storage.test_force
    local items=force.get_item_production_statistics(storage.surface)
    local fluids=force.get_fluid_production_statistics(storage.surface)
    -- Factorio records crafted material as input to the economy and recipe
    -- consumption as output. Removing deliveries at the boundary is separate.
    local made,used=items.input_counts,items.output_counts
    for name,count in pairs(fluids.input_counts) do made[name]=count end
    for name,count in pairs(fluids.output_counts) do used[name]=count end
    return {production=made,consumption=used}
end

local function feed(initial)
    for name,row in pairs(storage.sources) do
        if initial then
            row.credit=row.fluid and 1000000 or math.max(math.ceil(row.rate),2*prototypes.item[name].stack_size)
        else
            row.credit=row.credit+row.rate/60
        end
        local budget=row.credit
        for _,e in ipairs(row.points) do
            if row.fluid then
                if row.credit>0 then
                    row.credit=row.credit-e.insert_fluid{name=name,amount=row.credit}
                end
            else
                local count=math.floor(row.credit+1e-8)
                if count>0 then
                    local inventory=e.type=="cargo-landing-pad" and defines.inventory.cargo_landing_pad_main
                        or defines.inventory.chest
                    row.credit=row.credit-e.get_inventory(inventory).insert{name=name,count=count}
                end
            end
        end
        if initial then
            storage.initial[name]=budget-row.credit
            row.credit=0
        else
            row.credit=math.min(1,row.credit)
        end
    end
end

local function drain()
    for name,row in pairs(storage.sinks) do
        local count=0
        -- Do not empty an intermediate's shared line ahead of its consumers.
        -- Share one draw budget across all providers, allowing batches to catch up
        -- inside the current minute without banking previous minutes' shortfalls.
        local limit=math.huge
        local rate=spec.shared[name]
        if rate then
            local current=rate*storage.elapsed/3600
            local previous=rate*math.floor((storage.elapsed-1)/3600)
            if not row.fluid then
                current=math.floor(current+1e-8)
                previous=math.floor(previous+1e-8)
            end
            limit=current-previous-(storage.counts[name] or 0)
        end
        for _,e in ipairs(row.points) do
            local remaining=math.min(1000000,limit-count)
            if remaining<=0 then break end
            if row.fluid then
                local flow={name=name,amount=remaining}
                if script.active_mods.base:match("^2%.0%.") then
                    count=count+e.remove_fluid(flow)
                else
                    count=count+e.extract_fluid(flow)
                end
            elseif e.type=="transport-belt" then
                for side=1,2 do
                    local item={name=name,count=math.min(100,limit-count)}
                    if item.count>0 then count=count+e.get_transport_line(side).remove_item(item) end
                end
            else
                count=count+e.remove_item{name=name,count=remaining}
            end
        end
        storage.counts[name]=(storage.counts[name] or 0)+count
    end
end

local function progress()
    -- Keep the last twelve cumulative readings. Subtract the one from
    -- exactly a minute ago so the chart matches the delivery measurements.
    local slot=storage.elapsed%3600
    local old=storage.history[slot] or {}
    local prior=storage.flowHistory[slot] or storage.flowBase
    local current=flows()
    local totals,rates,produced,consumed={},{},{},{}
    for name in pairs(spec.targets) do
        totals[name]=(storage.previous[name] or 0)+(storage.counts[name] or 0)
        rates[name]=totals[name]-(old[name] or 0)
        produced[name]=(current.production[name] or 0)-(prior.production[name] or 0)
        consumed[name]=(current.consumption[name] or 0)-(prior.consumption[name] or 0)
    end
    storage.history[slot]=totals
    storage.flowHistory[slot]=current
    if slot==0 then storage.previous=totals end
    local row={second=storage.elapsed/60,rates=rates,produced=produced,consumed=consumed}
    helpers.write_file("progress.jsonl",helpers.table_to_json(row).."\n",true)
end

script.on_event(defines.events.on_tick,function()
    if not storage.elapsed then
        storage.initial={}
        setup()
        feed(true)
        if spec.start==0 then storage.baseline=flows() end
        if spec.live then
            storage.history={}
            storage.previous={}
            storage.flowBase=storage.baseline or flows()
            storage.flowHistory={}
        end
        return
    end
    storage.elapsed=storage.elapsed+1
    feed_belts()
    drain()
    if storage.elapsed%60~=0 then return end
    feed()
    if storage.power.mode=="solar" and storage.elapsed>spec.start*3600 then
        local mj=0
        for _,e in ipairs(storage.batteries) do mj=mj+e.energy/1000000 end
        storage.power.minimumMJ=math.min(mj,storage.power.minimumMJ or mj)
        storage.power.maximumMJ=math.max(mj,storage.power.maximumMJ or mj)
    end
    if spec.live and storage.elapsed%300==0 then progress() end
    if storage.elapsed%3600~=0 then return end
    local minute=storage.elapsed/3600
    if minute==spec.start then storage.baseline=flows() end
    if minute>spec.start then table.insert(storage.samples,storage.counts) end
    storage.counts={}
    if minute~=spec.finish then return end
    local rates=flows()
    for kind,values in pairs(rates) do
        for name,total in pairs(values) do
            values[name]=(total-(storage.baseline[kind][name] or 0))/(spec.finish-spec.start)
        end
    end
    local states={}
    for label,id in pairs(defines.entity_status) do states[id]=label end
    local machines={}
    for _,e in ipairs(storage.machines) do
        local key=e.get_recipe().name
        local row=machines[key] or {}
        local status=states[e.status] or "unknown"
        row[status]=(row[status] or 0)+1
        machines[key]=row
    end
    helpers.write_file("measurements.json",helpers.table_to_json{
        surface=storage.surface.name,built=storage.built,robots=storage.robots,power=storage.power,
        center=spec.site and spec.site.center,seed=spec.map_seed,
        samples=storage.samples,production=rates.production,consumption=rates.consumption,
        machines=machines,initial=storage.initial
    })
end)
