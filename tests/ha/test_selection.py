from test_integration import H, _e, k  # noqa: F401


async def test_only_selected(k, hass):
    k.ent("binary_sensor.leck", "off", "Wassersensor", "moisture")
    k.ent("binary_sensor.akku", "off", "Melder Akku", "battery")
    await k.setup()
    await k.go(seconds=62); k.new()

    async def open_form():
        r = await hass.config_entries.options.async_init(k.e.entry_id)
        for step in ("menu_devices", "selection"):
            r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": step})
        return r

    # The list starts with what is monitored today; the battery contact is removed.
    r = await open_form()
    listed = {str(key): (key.description or {}).get("suggested_value") for key in r["data_schema"].schema}
    assert listed["pick_water"] == ["binary_sensor.leck"] and listed["pick_battery"] == ["binary_sensor.akku"], listed
    assert listed["pick_windows"] == []
    fields = {str(key): value for key, value in r["data_schema"].schema.items()}
    assert fields["pick_water"].config["filter"] == [{"domain": ["binary_sensor"], "device_class": ["moisture", "water"]}]
    await hass.config_entries.options.async_configure(
        r["flow_id"], {"only_selected": True, "pick_water": ["binary_sensor.leck"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    await k.go(seconds=93); k.new()

    k.set("binary_sensor.akku", "on"); await k.go(seconds=62)
    assert k.msgs() == []
    k.set("binary_sensor.leck", "on"); await k.go(seconds=93)
    assert any("Wasser erkannt" in m for _, m in k.msgs())
    k.set("binary_sensor.leck", "off"); await k.go(seconds=93); k.new()

    # A new detector is offered once and only counts after "Hinzufügen".
    k.ent("binary_sensor.neu", "off", "Neuer Sensor", "moisture")
    await k.go(seconds=62)
    n = k.new()
    offers = [x for x in n if "Neuer Melder" in x[1]]
    assert len(offers) == 1, n
    await k.go(hours=3)
    assert not any("Neuer Melder" in m for _, m in k.msgs())
    add = next(a for a in offers[0][2]["actions"] if a["title"] == "Hinzufügen")
    hass.bus.async_fire("mobile_app_notification_action", {"action": add["action"]})
    await hass.async_block_till_done(wait_background_tasks=True)
    k.new()
    k.set("binary_sensor.neu", "on"); await k.go(seconds=93)
    assert any("Wasser erkannt" in m for _, m in k.msgs())
    r = await open_form()
    water = next(key for key in r["data_schema"].schema if str(key) == "pick_water")
    assert "binary_sensor.neu" in water.description["suggested_value"]
