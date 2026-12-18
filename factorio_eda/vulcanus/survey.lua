-- Record the normal planet generated for this map seed, before any construction.
local radius = 224

local function mark(rows, x, y, w, h)
    for j = math.max(y, -radius), math.min(y+h, radius)-1 do
        local line = rows[j] or {}
        for i = math.max(x, -radius), math.min(x+w, radius)-1 do line[i] = true end
        rows[j] = line
    end
end

local function runs(rows)
    local segments = {}
    for y = -radius, radius-1 do
        local line = rows[y]
        if line then
            local start
            for x = -radius, radius do
                if line[x] then
                    start = start or x
                elseif start then
                    segments[#segments+1] = {start, y, x-start}
                    start = nil
                end
            end
        end
    end
    return segments
end

script.on_init(function()
    local surface = game.planets.vulcanus.create_surface()
    local chunks = radius / 32
    surface.request_to_generate_chunks({0, 0}, chunks)
    surface.force_generate_chunk_requests()
    local area = {{-radius, -radius}, {radius, radius}}
    local lava, cliffs, territory, resources = {}, {}, {}, {}
    for _,tile in pairs(surface.find_tiles_filtered{area=area, name={"lava", "lava-hot"}}) do
        mark(lava, tile.position.x, tile.position.y, 1, 1)
    end
    for _,cliff in pairs(surface.find_entities_filtered{area=area, type="cliff"}) do
        local box = cliff.bounding_box
        local x, y = math.floor(box.left_top.x), math.floor(box.left_top.y)
        mark(cliffs, x, y, math.ceil(box.right_bottom.x)-x, math.ceil(box.right_bottom.y)-y)
    end
    for y = -chunks, chunks-1 do
        for x = -chunks, chunks-1 do
            if surface.get_territory_for_chunk({x, y}) then
                mark(territory, 32*x, 32*y, 32, 32)
            end
        end
    end
    for _,entity in pairs(surface.find_entities_filtered{area=area, type="resource"}) do
        local x, y = math.floor(entity.position.x), math.floor(entity.position.y)
        if x >= -radius and x < radius and y >= -radius and y < radius then
            local group = resources[entity.name] or {}
            group[#group+1] = {x, y, entity.amount}
            resources[entity.name] = group
        end
    end
    -- Keep artwork data separate from the lightweight map and progress stream.
    local ground = {}
    for y = -radius, radius-1 do
        local line = {}
        for x = -radius, radius-1 do line[#line+1] = surface.get_tile(x, y).name end
        ground[#ground+1] = line
    end
    helpers.write_file("ground.json", helpers.table_to_json(ground))
    local report = {
        surface="vulcanus", seed=game.surfaces.nauvis.map_gen_settings.seed,
        surfaceSeed=surface.map_gen_settings.seed, radius=radius, resources=resources,
        obstacles={lava=runs(lava), cliffs=runs(cliffs), territory=runs(territory)}
    }
    helpers.write_file("survey.json", helpers.table_to_json(report))
end)
