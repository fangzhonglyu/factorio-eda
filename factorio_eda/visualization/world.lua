-- Survey the private copy on its first tick, including saves predating this mod.
local request = helpers.json_to_table(require("case"))
local floor, ceil = math.floor, math.ceil

local function bounds(e)
    local b = e.bounding_box
    return floor(b.left_top.x), floor(b.left_top.y), ceil(b.right_bottom.x), ceil(b.right_bottom.y)
end

local function survey()
    local s = game.surfaces[request.surface] or game.planets[request.surface].create_surface()
    local volcanic = request.surface == "vulcanus"
    local result = {
        surface=s.name, seed=game.surfaces.nauvis.map_gen_settings.seed,
        surfaceSeed=s.map_gen_settings.seed, worldPeaceful=s.peaceful_mode,
        resources={}, cliffs={}, nests={}, buildings={}, drills={}, territory={}, groundChunks={}, palette={}
    }
    local r = request.radius
    if r > 0 then
        -- Match the original survey's generation margin on each planet.
        s.request_to_generate_chunks({0,0}, ceil(r/32) + (volcanic and 0 or 1))
    end
    for _,chunk in ipairs(request.chunks) do
        if chunk[3] then
            -- A neighboring chunk can own part of a cliff on the selected
            -- chunk's edge. Generate that border but only return selected tiles.
            s.request_to_generate_chunks({32*chunk[1]+16,32*chunk[2]+16}, 1)
        end
    end
    s.force_generate_chunk_requests()

    local palette = {}
    for _,chunk in ipairs(request.chunks) do
        local cx, cy, explicit = chunk[1], chunk[2], chunk[3]
        local x, y = cx*32, cy*32
        local l, t, right, bottom = x, y, x+32, y+32
        if not explicit then
            l, t = math.max(x,-r), math.max(y,-r)
            right, bottom = math.min(x+32,r), math.min(y+32,r)
        end
        if volcanic and s.get_territory_for_chunk({cx,cy}) then
            table.insert(result.territory, {l,t,right,bottom})
        end
        local rows = {}
        for j=y,y+31 do
            local row = {}
            for i=x,x+31 do
                local name = s.get_tile(i,j).name
                if not palette[name] then
                    table.insert(result.palette,name)
                    palette[name] = #result.palette
                end
                row[#row+1] = palette[name]
            end
            rows[#rows+1] = row
        end
        table.insert(result.groundChunks, {cx,cy,rows})
        local area = {{l,t},{right,bottom}}
        if request.reach then
            -- A miner outside a selected chunk can still work ore inside it.
            local d = request.reach
            local nearby = {{l-d,t-d},{right+d,bottom+d}}
            for _,e in pairs(s.find_entities_filtered{area=nearby,type={"mining-drill","entity-ghost"}}) do
                if e.type=="mining-drill" or e.ghost_type=="mining-drill" then
                    local name = e.type=="entity-ghost" and e.ghost_name or e.name
                    table.insert(result.drills,{name,e.position.x,e.position.y})
                end
            end
        end
        if volcanic and explicit then
            -- A sloped cliff's rounded tile box can cross a chunk boundary
            -- even when the cliff's exact collision shape does not.
            area = {{l-2,t-2},{right+2,bottom+2}}
        end
        for _,e in pairs(s.find_entities(area)) do
            local kind = e.type
            if kind=="resource" then
                local px, py = floor(e.position.x), floor(e.position.y)
                if l<=px and px<right and t<=py and py<bottom and e.amount>0 then
                    local group = result.resources[e.name] or {}
                    table.insert(group, {px,py,e.amount})
                    result.resources[e.name] = group
                end
            elseif kind=="cliff" then
                local a,b,c,d = bounds(e)
                if volcanic and explicit then
                    a,b,c,d = math.max(l,a),math.max(t,b),math.min(right,c),math.min(bottom,d)
                elseif volcanic then
                    -- Keep the entire in-bounds cliff across adjacent initial chunks.
                    a,b,c,d = math.max(-r,a),math.max(-r,b),math.min(r,c),math.min(r,d)
                end
                if a<c and b<d then table.insert(result.cliffs, {a,b,c,d}) end
            elseif e.force.name=="enemy" then
                if not volcanic then
                    table.insert(result.nests, {floor(e.position.x),floor(e.position.y)})
                end
            elseif e.force.name~="neutral" and
                (kind=="entity-ghost" or kind=="container" or (e.prototype.has_flag("player-creation")
                and not e.prototype.has_flag("placeable-off-grid"))) then
                local a,b,c,d = bounds(e)
                if a<c and b<d and a<right and b<bottom and c>l and d>t then
                    table.insert(result.buildings, {a,b,c-a,d-b,kind=="entity-ghost" and e.ghost_name or e.name})
                end
            end
        end
    end
    helpers.write_file("world.json", helpers.table_to_json(result))
    script.on_event(defines.events.on_tick,nil)
end

script.on_event(defines.events.on_tick,survey)
