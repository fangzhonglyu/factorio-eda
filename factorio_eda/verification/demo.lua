-- Standalone demonstration scenario. The factory starts with empty belts.
local function start(spec,setup)
    script.on_init(function()
        local s,force=game.surfaces[1],game.forces.player
        s.peaceful_mode=true
        setup()
        force.chart(s,{{-12,-12},{spec.width+12,spec.height+12}})
        storage.elapsed,storage.ring,storage.totals=0,{},{}
        for i=1,#spec.targets do storage.totals[i]=0 end
    end)

    script.on_event(defines.events.on_player_created,function(ev)
        local p=game.get_player(ev.player_index)
        p.set_controller{type=defines.controllers.god}
        p.teleport({spec.width/2,spec.height/2},game.surfaces[1])
        p.zoom=0.3
        local panel=p.gui.top.add{type="frame",name="eda",direction="horizontal"}
        panel.add{type="label",name="delivered",caption="Starting from empty belts"}
        for _,speed in ipairs({1,5,15}) do
            panel.add{type="button",name="eda_speed_"..speed,caption=speed.."×"}
        end
        p.print("Ore to science   •   The counter collects finished packs from the south end of the bus.")
        p.print("This test map provides electricity. Accelerate the cold start with the speed buttons.")
    end)

    script.on_event(defines.events.on_gui_click,function(ev)
        local speed=ev.element.name:match("^eda_speed_(%d+)$")
        if speed=="1" or speed=="5" or speed=="15" then game.speed=tonumber(speed) end
    end)

    script.on_event(defines.events.on_tick,function()
        storage.elapsed=storage.elapsed+1
        for i,belt in ipairs(storage.sinks) do
            if belt.valid then
                local target=spec.targets[i]
                local item={name=target.name,quality=target.quality,count=1000}
                for lane=1,2 do
                    storage.counts[i]=storage.counts[i]+belt.get_transport_line(lane).remove_item(item)
                end
            end
        end
        if storage.elapsed%60~=0 then return end
        local slot=(storage.elapsed/60)%60
        local old=storage.ring[slot] or {}
        local text=string.format("%02d:%02d    Last 60 s", math.floor(storage.elapsed/3600), math.floor(storage.elapsed/60)%60)
        for i,target in ipairs(spec.targets) do
            storage.totals[i]=storage.totals[i]+storage.counts[i]-(old[i] or 0)
            text=text.."    [item="..target.name.."] "..storage.totals[i]
        end
        storage.ring[slot]=storage.counts
        storage.counts={}
        for i=1,#spec.targets do storage.counts[i]=0 end
        for _,p in pairs(game.connected_players) do
            if p.gui.top.eda then p.gui.top.eda.delivered.caption=text end
        end
        if storage.elapsed%3600==0 then
            helpers.write_file("science-counts.jsonl",helpers.table_to_json(storage.totals).."\n",true)
        end
    end)
end

return {start=start}
