local t=require("terrain")
local spec=helpers.json_to_table(require("plan"))
local function export(s,force)
    local inv=game.create_inventory(1)
    local bp=inv[1]
    bp.set_stack{name="blueprint",count=1}
    local r=spec.radius+4
    local entities=bp.create_blueprint{surface=s,force=force,area={{-r,-r},{r,r}},always_include_tiles=false}
    assert(#entities==#spec.entities, "Blueprint captured "..#entities.." of "..#spec.entities)
    bp.label=spec.targets and ("Nauvis · "..spec.sinks[1].name..(#spec.sinks>1 and " +"..(#spec.sinks-1) or "")) or "Nauvis · six sciences"
    helpers.write_file("blueprint.txt",bp.export_stack(),false)
    inv.destroy()
end

script.on_init(function()
    local s=t.generate(spec.radius)
    assert(s.map_gen_settings.seed==spec.seed)
    local f=game.forces.player
    f.research_all_technologies()
    local objects={}
    local ports={}
    storage.bins={}
    storage.sinks={}
    storage.machines={}
    for i,p in ipairs(spec.entities) do
        local proto=prototypes.entity[p.name]
        local x,y=p.x,p.y
        local position={x,y}
        -- Clear the tile footprint including the build margin for rotated pieces.
        local box=proto.collision_box
        local w=math.ceil(box.right_bottom.x-box.left_top.x)/2
        local h=math.ceil(box.right_bottom.y-box.left_top.y)/2
        if p.direction%8~=0 then w,h=h,w end
        local area={{x-w,y-h},{x+w,y+h}}
        for _,e in pairs(s.find_entities_filtered{area=area,type={"tree","simple-entity"}}) do e.destroy() end
        local info={name=p.name,position=position,direction=p.direction,force=f,raise_built=false}
        if p.underground then info.type=p.underground end
        if spec.belt_only then
            assert(proto.type~="logistic-container" and proto.type~="roboport" and proto.type~="logistic-robot","Logistics in belt-only factory")
        end
        if not s.can_place_entity(info) then
            local blocked={}
            for _,other in pairs(s.find_entities_filtered{position=position,radius=3}) do
                blocked[#blocked+1]=other.name.." ("..other.type.." "..other.position.x..","..other.position.y..")"
            end
            error("Blocked "..p.name.." at "..x..","..y.." by "..table.concat(blocked,", ").." on "..s.get_tile(position).name)
        end
        local e=s.create_entity(info)
        assert(e and e.position.x==x and e.position.y==y and e.direction==p.direction,"Build error "..p.name.." at "..x..","..y)
        if p.underground then assert(e.belt_to_ground_type==p.underground,"Tunnel end reversed") end
        objects[i]=e
        if p.recipe and e.type=="assembling-machine" then
            e.set_recipe(p.recipe)
            local r=e.get_recipe()
            assert(r and r.name==p.recipe,"Recipe "..p.recipe)
        end
        if p.recipe or e.type=="mining-drill" then
            local k=p.recipe or p.group
            storage.machines[k]=storage.machines[k] or {}
            table.insert(storage.machines[k],e)
        end
        if p.speeds then
            for _,name in ipairs({"speed-module","speed-module-2","speed-module-3"}) do
                local count=p.speeds[name]
                if count then
                    local n=e.get_module_inventory().insert{name=name,count=count}
                    assert(n==count,"mixed module capacity")
                end
            end
        elseif p.modules and p.modules>0 then
            local n=e.get_module_inventory().insert{name=p.module or "speed-module-3",count=p.modules}
            assert(n==p.modules,"module capacity")
        end
        if p.productivity then
            local n=e.get_module_inventory().insert{name=p.productivity_module or "productivity-module-3",count=p.productivity}
            assert(n==p.productivity,"productivity capacity")
        end
        if p.requests then
            local point=e.get_logistic_point(defines.logistic_member_index.logistic_container)
            local sec=point.get_section(1) or point.add_section()
            local slot=0
            for name,amount in pairs(p.requests) do
                slot=slot+1
                sec.set_slot(slot,{value={name=name,quality="normal",comparator="="},min=amount})
            end
        end
        if p.name=="passive-provider-chest" then
            e.get_inventory(defines.inventory.chest).set_bar(2)
            if p.regulator then
                local arm=objects[p.regulator.arm]
                local wire=defines.wire_connector_id.circuit_red
                assert(arm.get_wire_connector(wire,true).connect_to(e.get_wire_connector(wire,true)))
                local ctrl=arm.get_or_create_control_behavior()
                ctrl.circuit_enable_disable=true
                ctrl.circuit_condition={first_signal={type="item",name=p.regulator.item},comparator="<",constant=p.regulator.limit}
            end
        end
        if e.type=="roboport" then ports[#ports+1]=e end
        if e.type=="logistic-container" then storage.bins[#storage.bins+1]=e end
    end
    for i,p in ipairs(spec.entities) do
        if p.counter then
            local belt=objects[i]
            local x,y=p.counter[1],p.counter[2]
            local mul=s.find_entity("arithmetic-combinator",{x+.5,y})
            local sum=s.find_entity("arithmetic-combinator",{x+1.5,y})
            local clamp=s.find_entity("decider-combinator",{x+2.5,y})
            local conn=defines.wire_connector_id
            local function join(a,ap,b,bp)
                assert(a.get_wire_connector(ap,true).connect_to(b.get_wire_connector(bp,true)),"Meter wire too long")
            end
            join(belt,conn.circuit_red,mul,conn.combinator_input_red)
            join(mul,conn.combinator_output_red,sum,conn.combinator_input_red)
            join(sum,conn.combinator_output_green,sum,conn.combinator_input_green)
            join(sum,conn.combinator_output_green,belt,conn.circuit_green)
            local signal={type="virtual",name="signal-Q"}
            mul.get_or_create_control_behavior().parameters={first_signal={type="item",name=p.item},second_constant=3600,operation="*",output_signal=signal}
            sum.get_or_create_control_behavior().parameters={first_signal=signal,second_constant=p.quota,operation="-",output_signal=signal}
            -- Limit startup credit. A lane that has been idle for minutes
            -- must not monopolize the trunk when material arrives again.
            join(sum,conn.combinator_output_red,clamp,conn.combinator_input_red)
            join(clamp,conn.combinator_output_red,mul,conn.combinator_input_red)
            clamp.get_or_create_control_behavior().parameters={
                conditions={{first_signal=signal,comparator="<",constant=-p.quota*240-10800}},
                outputs={{signal={type="item",name=p.item},copy_count_from_input=false}}}
            local ctrl=belt.get_or_create_control_behavior()
            ctrl.read_contents=true
            ctrl.read_contents_mode=defines.control_behavior.transport_belt.content_read_mode.pulse
            ctrl.circuit_enable_disable=true
            ctrl.circuit_condition={first_signal=signal,comparator="<",constant=1}
        end
    end
    local function wire(i) return objects[i].get_wire_connector(defines.wire_connector_id.pole_copper,true) end
    for _,ab in ipairs(spec.wires) do wire(ab[1]).connect_to(wire(ab[2])) end
    for _,p in ipairs(spec.sinks) do
        local name=p.kind=="fluid" and "pipe" or (spec.belt_only and "turbo-transport-belt" or "transport-belt")
        local belt=s.find_entity(name,{p.x+.5,p.y+.5})
        assert(belt,"Missing output")
        table.insert(storage.sinks,belt)
    end
    export(s,f)
    if spec.test_pole then
        local p=spec.test_pole
        local relay=s.create_entity{name="medium-electric-pole",position={p[1]+0.5,p[2]+0.5},force=f}
        local connector=relay.get_wire_connector(defines.wire_connector_id.pole_copper,true)
        connector.connect_to(wire(p[3]))
    end
    local p=spec.power
    local power=s.create_entity{name="electric-energy-interface",position=p,force=f}
    power.electric_buffer_size=1000000000
    power.power_production=100000000
    power.power_usage=0
    local missing={}
    for i,e in ipairs(objects) do
        if e.electric_network_id and e.electric_network_id~=power.electric_network_id then
            missing[#missing+1]={e.name,e.position}
        end
    end
    for _,e in pairs(ports) do e.insert{name="logistic-robot",count=spec.robots} end
    helpers.write_file("missing.json",helpers.table_to_json(missing),false)
    assert(#missing==0,"Disconnected power grid")
    helpers.write_file("map-exchange.txt",game.get_map_exchange_string(),false)
    local ground={}
    for y=spec.belt_only and -320 or -196,172,2 do
        local row={}
        for x=-260,112,2 do
            row[#row+1]=s.get_tile(x,y).name
        end
        ground[#ground+1]=row
    end
    helpers.write_file("ground.json",helpers.table_to_json(ground),false)
    storage.rows={}
    for _,row in ipairs(spec.probes or {}) do
        local stations={}
        for index,i in ipairs(row.ids) do
            local machine=objects[i]
            local x=machine.position.x
            local feed=assert(s.find_entity("turbo-transport-belt",{row.pickup and row.pickup[index] or x,row.y+.5}))
            stations[#stations+1]={machine=machine,feed=feed}
        end
        storage.rows[row.bank]={stations=stations}
    end
    storage.port=ports[1]
    storage.counts={}
    storage.totals={}
    for i=1,#spec.sinks do storage.counts[i]=0 storage.totals[i]=0 end
    storage.ring={}
    storage.elapsed=0
    f.chart(s,{{-spec.radius,-spec.radius},{spec.radius,spec.radius}})
end)

script.on_event(defines.events.on_player_created,function(ev)
    local p=game.get_player(ev.player_index)
    p.set_controller{type=defines.controllers.god}
    p.teleport({-45,spec.belt_only and -59 or -10},game.surfaces[1])
    p.zoom=0.3
    local ui=p.gui.top.add{type="frame",name="science_works",direction="horizontal"}
    ui.add{type="label",name="counts",caption="Cold start · waiting for the first items"}
    for _,v in ipairs({1,4,12}) do ui.add{type="button",name="science_speed_"..v,caption=v.."×"} end
    p.print("Nauvis · seed "..spec.seed.." · peaceful. Counters collect items at the output belts.")
    p.print("Use the speed buttons during startup. External power is provided.")
end)

script.on_event(defines.events.on_gui_click,function(ev)
    local v=ev.element.name:match("^science_speed_(%d+)$")
    if v=="1" or v=="4" or v=="12" then game.speed=tonumber(v) end
end)

local function audit()
    local stats={totals=storage.totals,second=storage.elapsed/60,operations={}}
    local labels={}
    for name,id in pairs(defines.entity_status) do labels[id]=name end
    for key,machines in pairs(storage.machines) do
        local info={crafts=0,states={}}
        for _,e in ipairs(machines) do
            if e.type~="mining-drill" then info.crafts=info.crafts+e.products_finished end
            local state=labels[e.status] or tostring(e.status)
            info.states[state]=(info.states[state] or 0)+1
        end
        stats.operations[key]=info
    end
    stats.robots=0
    stats.cells=0
    stats.available=0
    stats.uncovered=0
    local n=storage.port and storage.port.logistic_network
    if n then
        stats.robots=n.all_logistic_robots
        stats.available=n.available_logistic_robots
        stats.cells=#n.cells
        stats.uncovered=0
        for _,chest in ipairs(storage.bins) do
            if chest.valid and chest.logistic_network~=n then stats.uncovered=stats.uncovered+1 end
        end
    end
    stats.banks={}
    for name,row in pairs(storage.rows) do
        local data={}
        for j,t in ipairs(row.stations) do
            data[j]={crafts=t.machine.products_finished,bonus=t.machine.speed_bonus,empty=t.empty,
                     blocked=t.blocked,short=t.short,left=t.left,right=t.right,observations=t.samples}
        end
        stats.banks[name]=data
    end
    helpers.write_file("audit.jsonl",helpers.table_to_json(stats).."\n",true)
end

script.on_event(defines.events.on_tick,function()
    storage.elapsed=storage.elapsed+1
    for i,b in ipairs(storage.sinks) do
        if b.valid then
            local sink=spec.sinks[i]
            if sink.kind=="fluid" then
                storage.counts[i]=storage.counts[i]+b.remove_fluid{name=sink.name,amount=sink.rate/3600}
            else
                for side=1,2 do
                    storage.counts[i]=storage.counts[i]+b.get_transport_line(side).remove_item{name=sink.name,count=100}
                end
            end
        end
    end
    -- Read-only samples at the actual pickup and drop tiles. An odd
    -- stride avoids phase locking to fully compressed belt motion.
    if storage.elapsed%17==0 then
        for _,row in pairs(storage.rows) do
            for _,t in ipairs(row.stations) do
                t.samples=(t.samples or 0)+1
                local l=#t.feed.get_transport_line(1)
                local r=#t.feed.get_transport_line(2)
                t.left=(t.left or 0)+l
                t.right=(t.right or 0)+r
                t.empty=(t.empty or 0)+(l+r==0 and 1 or 0)
                local st=t.machine.status
                t.blocked=(t.blocked or 0)+(st==defines.entity_status.full_output and 1 or 0)
                t.short=(t.short or 0)+((st==defines.entity_status.no_ingredients or st==defines.entity_status.item_ingredient_shortage) and 1 or 0)
            end
        end
    end
    if storage.elapsed%60~=0 then return end
    local slot=(storage.elapsed/60)%60
    local old=storage.ring[slot] or {}
    for i=1,#spec.sinks do storage.totals[i]=storage.totals[i]+storage.counts[i]-(old[i] or 0) end
    storage.ring[slot]=storage.counts
    storage.counts={}
    for i=1,#spec.sinks do storage.counts[i]=0 end
    local text=string.format("%02d:%02d    Last 60 s",math.floor(storage.elapsed/3600),math.floor(storage.elapsed/60)%60)
    for i,p in ipairs(spec.sinks) do text=text.."   ["..(p.kind or "item").."="..p.name.."] "..math.floor(storage.totals[i]+0.5) end
    for _,p in pairs(game.connected_players) do
        if p.gui.top.science_works then p.gui.top.science_works.counts.caption=text end
    end
    if storage.elapsed%1800==0 then audit() end
end)
