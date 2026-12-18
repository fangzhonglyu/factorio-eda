local function generate(radius)
    local s = game.surfaces[1]
    assert(s.name=="nauvis" and s.peaceful_mode)
    s.request_to_generate_chunks({0,0},math.ceil(radius/32)+1)
    s.force_generate_chunk_requests()
    return s
end

local function survey(s,r)
    local area={{-r,-r},{r,r}}
    local t={seed=s.map_gen_settings.seed,peaceful=s.peaceful_mode,resources={},water={},cliffs={},nests={}}
    for _,e in pairs(s.find_entities_filtered{area=area,type="resource"}) do
        local a=t.resources[e.name] or {}
        a[#a+1]={math.floor(e.position.x),math.floor(e.position.y), e.amount}
        t.resources[e.name]=a
    end
    for _,tile in pairs(s.find_tiles_filtered{area=area,name={"water","deepwater","water-shallow","water-mud"}}) do
        t.water[#t.water+1]={tile.position.x,tile.position.y}
    end
    for _,e in pairs(s.find_entities_filtered{area=area,type="cliff"}) do
        local b=e.bounding_box
        t.cliffs[#t.cliffs+1]={math.floor(b.left_top.x),math.floor(b.left_top.y),math.ceil(b.right_bottom.x),math.ceil(b.right_bottom.y)}
    end
    for _,e in pairs(s.find_entities_filtered{area=area,force="enemy"}) do
        t.nests[#t.nests+1]={math.floor(e.position.x),math.floor(e.position.y)}
    end
    return t
end
return {generate=generate,survey=survey}
